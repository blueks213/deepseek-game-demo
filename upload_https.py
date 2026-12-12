"""Optional uploader for an operator-provided HTTPS multipart gateway."""
import http.client
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
import uuid


def upload(ticket, endpoint, token):
    url = urlsplit(endpoint)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment or not token or ticket["destination"] != url.hostname):
        raise ValueError("destination mismatch")
    boundary = uuid.uuid4().hex
    item = ticket["item"]
    metadata = {k: item[k] for k in ("title", "description", "tags", "start", "end")}
    parts = []
    for key, mime in (("metadata", "application/json"), ("video", "video/mp4"), ("cover", "image/jpeg")):
        header = f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"'
        if key == "metadata":
            content = json.dumps(metadata, ensure_ascii=False).encode()
        else:
            content = Path(item[key])
            header += f'; filename="{key}{content.suffix}"'
        parts.extend([(header+f"\r\nContent-Type: {mime}\r\n\r\n").encode(), content, b"\r\n"])
    parts.append(f"--{boundary}--\r\n".encode())
    length = sum(len(x) if isinstance(x, bytes) else x.stat().st_size for x in parts)
    client = http.client.HTTPSConnection(url.hostname, url.port, timeout=120)
    try:
        client.putrequest("POST", url.path or "/")
        client.putheader("Authorization", "Bearer "+token)
        client.putheader("Idempotency-Key", ticket["idempotency_key"])
        client.putheader("Content-Type", "multipart/form-data; boundary="+boundary)
        client.putheader("Content-Length", str(length))
        client.endheaders()
        for part in parts:
            if isinstance(part, bytes):
                client.send(part)
            else:
                with part.open("rb") as stream:
                    while chunk := stream.read(1024*1024):
                        client.send(chunk)
        response = client.getresponse()
        if response.status not in (200, 201):
            raise ValueError("check gateway")
        result = json.loads(response.read(65536))
        if result.get("ok") is not True or not result.get("remote_id"):
            raise ValueError("missing receipt")
        return dict(ok=True, remote_id=result["remote_id"])
    finally:
        client.close()


if __name__ == "__main__":
    try:
        print(json.dumps(upload(json.load(sys.stdin), os.environ["STUDIO_UPLOAD_URL"],
                                os.environ["STUDIO_UPLOAD_TOKEN"])))
    except Exception:
        sys.exit("Upload uncertain. Check destination before retrying.")
