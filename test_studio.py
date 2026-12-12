import hashlib
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import Mock

from PIL import Image
from studio import BASE, OBS, Studio, detect, publish, read, save


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="studio demo ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = read(BASE/"config.example.json")
        self.cfg.update(recordings=str(self.root/"inbox"), work=str(self.root/"out"),
                        lead_seconds=0, tail_seconds=2, min_seconds=3, step_seconds=1)
        self.cmd = [sys.executable, "-c", "import json,sys; d=json.load(sys.stdin); "
                    "print(json.dumps(dict(ok=True,remote_id=d['idempotency_key'])))"]

    def test_capture(self):
        client = Mock()
        stream = client.get_stream_status.return_value
        rec = client.get_record_status.return_value
        stream.output_active, rec.output_active = True, False
        obs = OBS()
        obs.tick(client, 0)
        client.start_record.assert_called_once()
        stream.output_active, rec.output_active = False, True
        for t in range(1, 4):
            rec.output_duration = t*1000
            obs.tick(client, t)
        client.stop_record.assert_called_once()
        for t in range(4, 8):
            OBS().tick(client, t)
        client.stop_record.assert_called_once()

    def test_missing_end(self):
        colors = {k: Image.new("RGB", (64, 36), v) for k, v in
                  (("start", "red"), ("end", "blue"))}
        result = detect([colors["start"]]*5, 5, self.cfg, colors)
        self.assertEqual(result, ([], [{"missing_end": 0}]))

    def test_uncertain_upload(self):
        folder = self.root/"job"/"revision"
        folder.mkdir(parents=True)
        for k in ("a.mp4", "a.jpg"):
            (folder/k).touch()
        path = folder/"manifest.json"
        save(path, dict(approved=True, items=[dict(video=str(folder/"a.mp4"), cover=str(folder/"a.jpg"))]))
        self.assertEqual(publish(path, self.cfg), "queued")
        self.cfg.update(platform="test", approved_destination="test",
                        upload_command=[sys.executable, "-c", "exit(1)"])
        with self.assertRaises(sp.CalledProcessError):
            publish(path, self.cfg)
        self.cfg["upload_command"] = self.cmd
        self.assertEqual(publish(path, self.cfg), "check_remote")

    def test_video_pipeline(self):
        bin_path = os.getenv("TEST_FFMPEG_BIN", "")
        if not bin_path and not shutil.which("ffmpeg"):
            self.skipTest("set TEST_FFMPEG_BIN to enable real video tests")
        self.cfg.update(ffmpeg_bin=bin_path, stable_seconds=0)
        app = Studio(self.cfg)
        src = app.inbox/"two games.mkv"
        filters = "color=red:s=320x180:r=10:d=3[r];color=green:s=320x180:r=10:d=5[g];" \
                  "color=blue:s=320x180:r=10:d=3[b];[r][g][b]concat=n=3:v=1:a=0,loop=1:110"
        sp.run([app.ff, "-v", "error", "-f", "lavfi", "-i", filters, "-f", "lavfi",
                "-i", "sine=frequency=440", "-t", "22", "-c:v", "libx264", "-g", "10",
                "-c:a", "aac", src], check=True, timeout=30)
        original = hashlib.sha256(src.read_bytes()).digest()
        for key, color in [("start", "red"), ("end", "blue")]:
            Image.new("RGB", (320, 180), color).save(app.root/"templates"/(key+".png"))
        app.scan()
        app.scan()
        path = next(app.root.glob("*/*/manifest.json"))
        data = read(path)
        self.assertEqual(len(data["items"]), 2)
        for item in data["items"]:
            duration, tracks = app.info(item["video"])
            self.assertAlmostEqual(duration, 10, delta=1.5)
            self.assertIn("audio", tracks)
            with Image.open(item["cover"]) as img:
                img.verify()
            sp.run([app.ff, "-v", "error", "-xerror", "-i", item["video"], "-f", "null", "-"],
                   check=True, timeout=20)
        self.cfg.update(platform="test", approved_destination="test", upload_command=self.cmd)
        self.assertEqual(app.process(src), "queued")
        self.cfg["auto_upload"] = True
        self.assertEqual(app.process(src), "sent")
        self.cfg["upload_command"] = ["never-run-again"]
        self.assertEqual(app.process(src), "sent")
        self.assertEqual(len(list(app.root.glob("*/*.receipt"))), 2)
        self.assertEqual(hashlib.sha256(src.read_bytes()).digest(), original)



    def test_gateway(self):
        from unittest.mock import patch
        from upload_https import upload
        media = self.root/"clip.mp4"
        media.write_bytes(b"example_video")
        cover = self.root/"sample.jpg"
        cover.write_bytes(b"example_cover")
        ticket = dict(destination="studio.invalid", idempotency_key="once",
                      item=dict(title="test", description="test", tags=[], start=0, end=10,
                                video=str(media), cover=str(cover)))
        with patch("http.client.HTTPSConnection") as connection:
            with self.assertRaises(ValueError):
                upload(ticket, "https://another.invalid/upload", "mock")
            connection.assert_not_called()
            client = connection.return_value
            client.getresponse.return_value.status = 201
            client.getresponse.return_value.read.return_value = b'{"ok":true,"remote_id":"abc"}'
            result = upload(ticket, "https://studio.invalid/upload", "mock")
            self.assertEqual(result["remote_id"], "abc")
            body = b"".join(c.args[0] for c in client.send.call_args_list)
            self.assertIn(b"example_video", body)
            self.assertIn(b"example_cover", body)
            self.assertNotIn(str(self.root).encode(), body)
            client.putheader.assert_any_call("Content-Length", str(len(body)))
