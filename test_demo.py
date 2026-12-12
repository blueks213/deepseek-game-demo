import base64
from io import BytesIO
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import demo


class Tests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    @patch("demo.request")
    def test_missing_key(self, send):
        with self.assertRaises(SystemExit):
            demo.run(demo.payload("test"), "", self.db)
        send.assert_not_called()

    def test_crop(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sample.png"
            Image.new("RGB", (1500, 900)).save(path)
            encoded = demo.picture(path, [100, 100, 1124, 612])
            with Image.open(BytesIO(base64.b64decode(encoded.split(",")[1]))) as img:
                self.assertEqual(img.size, (512, 256))
            with self.assertRaises(ValueError):
                demo.picture(path, [-1, 0, 100, 100])

    @patch("demo.request")
    def test_result(self, send):
        body = demo.payload(image="mock")
        self.assertEqual(body["thinking"]["type"], "disabled")
        send.return_value = {"usage": {"prompt_tokens": 100, "completion_tokens": 10},
                             "choices": [{"finish_reason": "stop", "message": {"content": '{"state":"结算","rank":1}'}}]}
        self.assertIn("结算", demo.run(body, "mock", self.db))
        self.assertEqual(self.db.execute("select cost from usage").fetchone()[0], 280)
        send.return_value["choices"][0]["message"]["content"] = '{"state":"大厅","rank":1}'
        with self.assertRaises(ValueError):
            demo.run(body, "mock", self.db)

    @patch("demo.request", side_effect=TimeoutError)
    def test_no_retry(self, send):
        with self.assertRaises(TimeoutError):
            demo.run(demo.payload("test"), "mock", self.db)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.db.execute("select cost from usage").fetchone()[0], 5120)

    def test_budget(self):
        for _ in range(29):
            demo.reserve(self.db)
        with self.assertRaises(SystemExit):
            demo.reserve(self.db)
        self.db.execute("update usage set cost=1")
        self.db.commit()
        demo.reserve(self.db)
        with self.assertRaises(SystemExit):
            demo.reserve(self.db)
