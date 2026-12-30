"""Run with: python -m unittest discover tests   (sends nothing)"""
import json
import pathlib
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import weekly_report as report


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(setattr, report, "STATE", report.STATE)
        report.STATE = pathlib.Path(self.dir.name)
        self.end = date(2027, 1, 14)
        for i in range(14):
            day = self.end - timedelta(days=i)
            if i == 2:
                continue  # A missed day
            likes = 3 if i < 7 else 1
            self.write("haiku_log", day, [{"theme": "Sock & Shoe Day", "tag": "Sock", "haiku": "one\ntwo\nthree\nHappy"}])
            self.write("post_ids", day, {"Sock": {"bluesky": {}, "telegram": {}}, "_wp_daily": {"wordpress": {}}})
            self.write("engagement", day, {
                "Sock": {"platforms": {"bluesky": {"likes": likes, "reposts": 0, "replies": 0}}},
                "_wp_daily": {"platforms": {"wordpress": {"likes": 1, "comments": 0, "views": 5}}}})
        self.write("run_log", self.end, [{"timestamp": "2027-01-14T17:00:00+00:00", "writers_block": [],
                                          "adapters_failed": [["telegram", "429 Client Error: Too Many Requests for url: x"]]}])

    def write(self, folder, day, data):
        path = report.STATE / folder / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def build(self):
        history = [report.load_day(self.end - timedelta(days=i)) for i in range(13, -1, -1)]
        return report.build(history[7:], history[:7], history, "Weekly report")

    def test_numbers_and_problems(self):
        page, subject = self.build()
        self.assertEqual(subject, "6 haikus, 24 reactions, 2 problems")  # 6 x 3 Bluesky + 6 WordPress
        self.assertIn("up 10 from 14", page)                              # 7 x 1 + 7
        self.assertIn("No haikus on 1 day:</b> Tue, Jan 12", page)
        self.assertIn("Telegram failed on Thu, Jan 14:</b> Too Many Requests (429)", page)
        self.assertIn("Sock &amp; Shoe Day", page)
        self.assertNotIn("_wp_daily", page)

    def test_follower_change(self):
        (report.STATE / "engagement" / "audience.json").write_text(json.dumps(
            {"2027-01-07": {"bluesky": 10}, "2027-01-14": {"bluesky": 12, "tumblr": 4}}))
        people = report.audience(self.end)
        self.assertEqual(people["bluesky"], (12, 2))
        self.assertEqual(people["tumblr"], (4, None))


if __name__ == "__main__":
    unittest.main()
