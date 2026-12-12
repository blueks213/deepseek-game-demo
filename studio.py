"""Local recording assistant. Run from the repository or any working directory."""
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import time
import uuid

from PIL import Image, ImageChops, ImageStat

BASE = Path(__file__).resolve().parent
SIZE = (480, 270)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    os.replace(tmp, path)


def region(img, roi):
    x, y, r, b = roi
    if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
        raise ValueError("invalid ROI")
    return img.crop((round(x*img.width), round(y*img.height),
                     round(r*img.width), round(b*img.height)))


def feature(img, cfg):
    return region(img.convert("RGB"), cfg["roi"]).resize((64, 36))


def detect(frames, duration, cfg, templates, ask=None):
    """Two consecutive observations confirm transitions. Fail closed on ambiguity."""
    start = last = None
    count = 0
    matches, flags = [], []
    step = cfg["step_seconds"]
    cooldown = -100
    for i, frame in enumerate(frames):
        t = i * step
        sample = feature(frame, cfg)
        scores = {k: 1 - sum(ImageStat.Stat(ImageChops.difference(sample, v)).mean)/765
                  for k, v in templates.items()}
        label = max(scores, key=scores.get)
        best = scores[label]
        gap = abs(scores["start"] - scores["end"])
        if best < cfg["threshold"] or gap < .04:
            label = None
            if ask and best >= cfg["threshold"] - .06 and t - cooldown >= 60:
                cooldown = t
                advice = ask(frame)
                if advice:
                    flags.append({"second": t, "ai_suggestion": advice})
        count = count + 1 if label == last else 1
        last = label
        if count != 2 or label is None:
            continue
        onset = max(0, t - step)
        if label == "start":
            if start is not None:
                flags.append({"duplicate_start": onset})
            start = max(0, onset - cfg["lead_seconds"])
        elif start is None or onset - start < cfg["min_seconds"]:
            flags.append({"unpaired_or_short_end": onset})
            start = None
        else:
            matches.append([start, min(duration, onset + cfg["tail_seconds"])])
            start = None
    if start is not None:
        flags.append({"missing_end": start})
    if not matches and not flags:
        flags.append("no_complete_matches")
    return matches, flags


class Studio:
    def __init__(self, cfg):
        self.cfg = cfg
        self.inbox = (BASE / cfg["recordings"]).resolve()
        self.root = (BASE / cfg["work"]).resolve()
        if self.root == self.inbox or self.root.is_relative_to(self.inbox):
            raise ValueError("work must be outside inbox")
        for p in (self.root, self.inbox, self.root/"templates"):
            p.mkdir(parents=True, exist_ok=True)
        def binary(name):
            return str(BASE/cfg["ffmpeg_bin"]/(name+".exe")) if cfg["ffmpeg_bin"] else shutil.which(name)
        self.ff, self.fp = binary("ffmpeg"), binary("ffprobe")
        if not all(p and Path(p).is_file() for p in (self.ff, self.fp)):
            raise FileNotFoundError("FFmpeg/FFprobe")
        self.seen = {}
        self.failures = {}

    def info(self, src):
        out = sp.check_output([self.fp, "-v", "error", "-show_entries",
                               "format=duration:stream=codec_type", "-of", "json", src],
                              stderr=sp.DEVNULL, timeout=30)
        data = json.loads(out)
        tracks = {s["codec_type"] for s in data["streams"]}
        duration = float(data["format"]["duration"])
        if "video" not in tracks or not 0 < duration < 604800:
            raise ValueError("invalid recording")
        return duration, tracks

    def frames(self, src):
        cmd = [self.ff, "-v", "error", "-threads", "2", "-i", src, "-an",
               "-vf", f"fps=1/{self.cfg['step_seconds']},scale=480:270",
               "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
        with sp.Popen(cmd, stdout=sp.PIPE, stderr=sp.DEVNULL, stdin=sp.DEVNULL) as proc:
            try:
                while chunk := proc.stdout.read(480*270*3):
                    yield Image.frombytes("RGB", SIZE, chunk)
                if proc.wait():
                    raise ValueError("decode failed")
            finally:
                if proc.poll() is None:
                    proc.kill()

    def advice(self, frame):
        if self.cfg["allow_ai"] is not True or not self.cfg["ai_roi"] or not os.getenv("DEEPSEEK_API_KEY"):
            return None
        import demo
        import sqlite3
        import base64
        from io import BytesIO
        roi = self.cfg["ai_roi"]
        if roi == [0, 0, 1, 1]:
            return None
        buffer = BytesIO()
        region(frame, roi).save(buffer, format="JPEG")
        image = "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()
        db = sqlite3.connect(demo.DB)
        try:
            return json.loads(demo.run(demo.payload(image=image), os.environ["DEEPSEEK_API_KEY"], db))
        except (Exception, SystemExit):
            logging.warning("AI unavailable; local review")
        finally:
            db.close()

    def analyze(self, src, duration):
        templates = {}
        for k in ("start", "end"):
            path = self.root/"templates"/(k+".png")
            if not path.exists():
                return [], ["missing_templates"]
            with Image.open(path) as img:
                templates[k] = feature(img.resize(SIZE), self.cfg)
        return detect(self.frames(src), duration, self.cfg, templates, self.advice)

    def render(self, src, folder, i, begin, end, tracks):
        name = f"game-{i:03d}"
        target = folder/(name+".mp4")
        temp = folder/(uuid.uuid4().hex+".mp4")
        if not target.exists():
            sp.run([self.ff, "-nostdin", "-v", "error", "-n", "-ss", str(begin),
                    "-i", src, "-t", str(end-begin), "-map", "0:v:0", "-map", "0:a?",
                    "-c", "copy", "-avoid_negative_ts", "make_zero", temp],
                   check=True, stderr=sp.DEVNULL, timeout=3600)
            actual, found = self.info(temp)
            if abs(actual-(end-begin)) > 5 or "audio" in tracks and "audio" not in found:
                raise ValueError("export needs review")
            temp.rename(target)
        cover = folder/(name+".jpg")
        if not cover.exists():
            tmp = folder/(uuid.uuid4().hex+".jpg")
            sp.run([self.ff, "-nostdin", "-v", "error", "-n", "-ss", str((end-begin)/2),
                    "-i", target, "-frames:v", "1", "-q:v", "3", tmp],
                   check=True, stderr=sp.DEVNULL, timeout=60)
            tmp.rename(cover)
        return dict(video=str(target), cover=str(cover), title=f"王者万象棋 第{i}局",
                    description=f"完整对局 · 录像时间 {begin:g} 至 {end:g} 秒",
                    tags=["王者万象棋"], start=begin, end=end)

    def process(self, src):
        src = src.resolve()
        stat = src.stat()
        identity = [str(src), stat.st_size, stat.st_mtime_ns]
        key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
        job = self.root/key
        job.mkdir(exist_ok=True)
        plan = job/"review.json"
        if not plan.exists():
            duration, _ = self.info(src)
            matches, flags = self.analyze(src, duration)
            save(plan, dict(source=str(src), duration=duration, matches=matches, flags=flags,
                            confirmed=False))
        data = read(plan)
        if not data["matches"] or data["flags"] and data["confirmed"] is not True:
            return "review"
        digest = hashlib.sha256(json.dumps(data["matches"]).encode()).hexdigest()[:16]
        folder = job/digest
        folder.mkdir(exist_ok=True)
        manifest = folder/"manifest.json"
        if not manifest.exists():
            duration, tracks = self.info(src)
            last = 0
            items = []
            for i, (a, b) in enumerate(data["matches"], 1):
                if not last <= a < b <= duration:
                    return "review"
                last = b
                items.append(self.render(src, folder, i, a, b, tracks))
            if src.stat().st_size != stat.st_size or src.stat().st_mtime_ns != stat.st_mtime_ns:
                raise ValueError("source changed")
            save(manifest, dict(job=key, revision=digest, items=items, approved=False))
        return publish(manifest, self.cfg)

    def scan(self):
        for src in self.inbox.iterdir():
            if src.suffix.lower() not in (".mkv", ".mp4", ".mov", ".flv", ".ts") or not src.is_file():
                continue
            sig = old = None
            try:
                st = src.stat()
                sig = (st.st_size, st.st_mtime_ns)
                old, since = self.seen.get(src, (None, 0))
                if old != sig:
                    self.seen[src] = (sig, time.monotonic())
                    self.failures[src] = 0
                elif (self.failures.get(src, 0) < 3 and time.monotonic() - since >= self.cfg["stable_seconds"]
                      and closed(src)):
                    logging.info("job %s", self.process(src))
            except Exception as exc:
                self.failures[src] = self.failures.get(src, 0) + 1
                logging.error("job failed: %s attempt=%d", type(exc).__name__, self.failures[src])
                self.seen[src] = (sig, time.monotonic()+300) if old == sig else (None, 0)


def closed(src):
    if os.name != "nt":
        return True
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(src), 0x80000000, 0, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        return False
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return True


def publish(path, cfg):
    data = read(path)
    destination = cfg["platform"]
    cmd = cfg["upload_command"]
    if not cmd or not destination or destination != cfg["approved_destination"]:
        return "queued"
    if cfg["auto_upload"] is not True and data.get("approved") is not True:
        return "queued"
    # One durable ticket per original recording, item and destination.
    for i, item in enumerate(data["items"], 1):
        key = hashlib.sha256(f"{path.parent.parent.name}:{destination}:{i}".encode()).hexdigest()
        receipt = path.parent.parent/(key+".receipt")
        if receipt.exists():
            try:
                old = read(receipt)
            except ValueError:
                return "check_remote"
            if old.get("state") != "sent" or old.get("revision") != path.parent.name:
                return "check_remote"
            continue
        for field in ("video", "cover"):
            file = Path(item[field]).resolve()
            if file.parent != path.parent.resolve() or not file.is_file():
                raise ValueError("unsafe media path")
        with receipt.open("x") as out:
            json.dump({"state": "pending"}, out)
        request = dict(item=item, destination=destination, idempotency_key=key)
        result = sp.run(cmd, cwd=BASE, input=json.dumps(request).encode(), stdout=sp.PIPE,
                        stderr=sp.DEVNULL, timeout=3600, check=True,
                        env={k: v for k, v in os.environ.items() if k.upper() not in
                             ("DEEPSEEK_API_KEY", "OBS_PASSWORD")})
        reply = json.loads(result.stdout)
        if reply.get("ok") is not True or not reply.get("remote_id"):
            return "check_remote"
        save(receipt, dict(state="sent", revision=path.parent.name, remote_id=reply["remote_id"]))
    return "sent"


class OBS:
    def __init__(self):
        self.started = None
        self.off = 0

    def tick(self, client, now):
        streaming = client.get_stream_status().output_active
        record = client.get_record_status()
        if not record.output_active:
            self.started = None
            if streaming:
                client.start_record()
                self.started = now
                logging.info("OBS recording started")
        elif self.started is not None:
            # Never stop a recording already running before the agent connected.
            if abs(record.output_duration/1000 - (now-self.started)) > 4:
                self.started = None
            elif not streaming:
                self.off += 1
                if self.off >= 3:
                    client.stop_record()
                    self.started = None
                    logging.info("OBS recording stopped")
        if streaming or not record.output_active:
            self.off = 0
        return streaming or record.output_active


def monitor(app):
    from concurrent.futures import ThreadPoolExecutor
    cfg = app.cfg
    control = OBS()
    worker = None
    with ThreadPoolExecutor(max_workers=1) as pool:
        while True:
            busy = False
            if cfg["capture"] == "obs":
                import obsws_python as obs
                try:
                    client = obs.ReqClient(host="127.0.0.1", port=cfg["obs_port"],
                                           password=os.environ["OBS_PASSWORD"], timeout=3)
                    try:
                        busy = control.tick(client, time.monotonic())
                    finally:
                        client.disconnect()
                except Exception:
                    control.off = 0
                    logging.warning("OBS unavailable")
            if not busy and (worker is None or worker.done()):
                if worker and worker.exception():
                    logging.error("scan failed")
                worker = pool.submit(app.scan)
            time.sleep(cfg["poll_seconds"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["doctor", "watch", "process", "status"])
    parser.add_argument("file", nargs="?", type=Path)
    opts = parser.parse_args()
    cfg = read(BASE/"config.example.json")
    if (BASE/"config.local.json").exists():
        cfg.update(read(BASE/"config.local.json"))
    if cfg["capture"] not in ("obs", "folder") or min(cfg["step_seconds"], cfg["poll_seconds"]) <= 0:
        raise ValueError("invalid configuration")
    app = Studio(cfg)
    if opts.mode == "doctor":
        for exe in (app.ff, app.fp):
            print(sp.check_output([exe, "-version"]).splitlines()[0].decode())
        print("Capture:", cfg["capture"], "Inbox:", app.inbox, "Work:", app.root)
        print("Templates:", all((app.root/"templates"/f"{k}.png").exists() for k in ("start", "end")))
        print("OBS installed:", bool(shutil.which("obs64") or Path("C:/Program Files/obs-studio/bin/64bit/obs64.exe").exists()))
        print("Upload adapter configured:", bool(cfg["upload_command"]))
        return
    if opts.mode == "status":
        for plan in app.root.glob("*/review.json"):
            print(plan, "matches:", len(read(plan)["matches"]), "receipts:", len(list(plan.parent.glob("*.receipt"))))
        return
    import msvcrt
    from logging.handlers import RotatingFileHandler
    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler(),
        RotatingFileHandler(app.root/"studio.log", maxBytes=1000000, backupCount=3)],
        format="%(asctime)s %(levelname)s %(message)s")
    with (app.root/"studio.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if opts.mode == "process":
            if not opts.file or not closed(opts.file):
                sys.exit("Select a closed recording")
            print(app.process(opts.file))
        else:
            monitor(app)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped. Active OBS recording is left running.")
    except Exception as err:
        sys.exit("Studio error: " + type(err).__name__)
