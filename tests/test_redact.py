"""Run with: python -m unittest discover tests   (never posts anything)"""
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from framework import run_log
from framework.redact import redact, redact_all

# Made up, in the same shape as real ones
FAKE_BOT = "1234567890:" + "FAKE" * 8 + "abc"


class RedactTest(unittest.TestCase):
    def test_telegram_address(self):
        text = f"429 Client Error for url: https://api.telegram.org/bot{FAKE_BOT}/sendMessage"
        out = redact(text)
        self.assertNotIn(FAKE_BOT, out)
        self.assertNotIn("FAKE", out)
        self.assertIn("429 Client Error", out)
        self.assertIn("/sendMessage", out)

    def test_value_from_environment(self):
        with mock.patch.dict(os.environ, {"SOME_PASSWORD": "plain words here"}):
            self.assertEqual(redact("x plain words here y"), "x [removed] y")
            self.assertEqual(redact("x plain%20words%20here y"), "x [removed] y")

    def test_email(self):
        self.assertEqual(redact("Failed for reader@example.com"), "Failed for [removed]")

    def test_ordinary_text_is_untouched(self):
        record = {"theme": "National Pepper Pot Day", "counts": [5, 7, 5], "ok": True,
                  "timestamp": "2026-12-29T17:12:06.594295+00:00",
                  "text": "Happy #TickTockDay from @ClamBakeSanta"}
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(redact_all(record), record)

    def test_run_log_file(self):
        with tempfile.TemporaryDirectory() as d:
            run_log.append({"state_dir": d}, {
                "date": "2999-01-01",
                "adapters_failed": [("telegram", f"https://api.telegram.org/bot{FAKE_BOT}/x")],
            })
            saved = (pathlib.Path(d) / "run_log" / "2999-01-01.json").read_text()
            self.assertNotIn("FAKE", saved)
            self.assertEqual(json.loads(saved)[0]["adapters_failed"][0][0], "telegram")


if __name__ == "__main__":
    unittest.main()
