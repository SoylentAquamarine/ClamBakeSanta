"""Run with: python -m unittest discover tests   (never sends anything)"""
import contextlib
import io
import os
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import check_subscriptions as cs
from plugins.adapters import email_list

ENV = {"GMAIL_ADDRESS": "bot@example.com", "GMAIL_APP_PASSWORD": "not-a-real-one",
       "REPORT_EMAIL": "Owner@example.com"}
RESULT = SimpleNamespace(
    metadata={"haikus": [{"theme": "Test Day", "haiku": "a\nb\nc\nHappy #TestDay"}]},
    event=SimpleNamespace(date_str="2999-01-01"))


class EmailPrivacyTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.file = pathlib.Path(self.dir.name) / "subscribers.json"
        self.file.write_text('{"subscribers": []}')
        for p in (mock.patch.dict(os.environ, ENV),
                  mock.patch.object(email_list, "SUBSCRIBERS_FILE", self.file),
                  mock.patch.object(cs, "SUBSCRIBERS_FILE", self.file)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)

    def publish(self, error=None):
        out = io.StringIO()
        with mock.patch.object(email_list.smtplib, "SMTP") as smtp, contextlib.redirect_stdout(out):
            server = smtp.return_value.__enter__.return_value
            server.sendmail.side_effect = error
            with contextlib.suppress(RuntimeError):  # Raised when nobody could be reached
                email_list.EmailListAdapter({}).publish(RESULT)
        return [c.args[1] for c in server.sendmail.call_args_list], out.getvalue()

    def test_owner_gets_the_digest_with_an_empty_list(self):
        self.assertEqual(self.publish()[0], ["owner@example.com"])

    def test_nobody_gets_it_twice(self):
        self.file.write_text('{"subscribers": ["owner@example.com", "reader@example.com"]}')
        self.assertEqual(self.publish()[0], ["owner@example.com", "reader@example.com"])

    def test_failure_does_not_print_the_address(self):
        _, printed = self.publish(OSError("refused: owner@example.com"))
        self.assertIn("Failed to send", printed)
        self.assertNotIn("owner@", printed)

    def test_owner_is_never_written_to_the_public_file(self):
        commands = [cs.SubscriptionCommand(b"1", "owner@example.com", "subscribe"),
                    cs.SubscriptionCommand(b"2", "reader@example.com", "subscribe")]
        with mock.patch.object(cs, "_fetch_commands", return_value=commands), \
             mock.patch.object(cs, "_send_reply"):
            cs.main()
        self.assertNotIn("owner@", self.file.read_text())
        self.assertIn("reader@example.com", self.file.read_text())


if __name__ == "__main__":
    unittest.main()
