"""Run with: python -m unittest discover tests   (nothing is posted: the network is replaced)"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import requests

import check_day
from framework import http, registry, runner
from framework.adapters.base import BaseAdapter
from framework.models import Event, Result

DAY = "2027-01-01"
TAGS = ["One", "Two", "Three"]
SENT = []          # Everything the pretend outlets sent
BREAK = {}         # outlet -> the haiku it breaks on
WRITTEN = []       # One entry each time the AI was asked
GOOD = [True]


def haiku(tag, ok=True):
    return {"theme": tag, "tag": tag, "haiku": f"a\nb\nc\nHappy #{tag}", "valid_syllables": ok, "syllable_counts": [5, 7, 5]}


class Source:
    def __init__(self, config): pass
    def produce(self):
        return Event(source_id="t", timestamp=datetime(2027, 1, 1, 9), date_str=DAY, mm_dd="01-01", payload={"themes": TAGS})


class Engine:
    def __init__(self, config): pass
    def process(self, event):
        WRITTEN.append(1)
        records = [haiku(t, GOOD[0]) for t in TAGS]
        return Result(event=event, engine_id="t_engine", content="x",
                      metadata={"haikus": records, "themes": TAGS, "writers_block": [], "date": DAY})


class Each(BaseAdapter):
    per_haiku = True
    def publish(self, result):
        for rec in result.metadata["haikus"]:
            if BREAK.get(self.name) == rec["tag"]:
                raise RuntimeError("broke")
            SENT.append((self.name, rec["tag"]))
            self.sent(rec)
        return True


class Whole(BaseAdapter):
    def publish(self, result):
        if self.name in BREAK:
            raise RuntimeError("broke")
        SENT.append((self.name, len(result.metadata["haikus"])))
        return True


class Off(BaseAdapter):
    def publish(self, result): return False


class DayTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        SENT.clear(); BREAK.clear(); WRITTEN.clear(); GOOD[0] = True
        self.config = {"state_dir": self.dir.name, "source": "t_source", "engine": "t_engine", "plugin_modules": [],
                       "adapters": ["t_a", "t_b", "t_mail", "t_off"]}
        for kind, name, cls in (("sources", "t_source", Source), ("engines", "t_engine", Engine), ("adapters", "t_a", Each),
                                ("adapters", "t_b", Each), ("adapters", "t_mail", Whole), ("adapters", "t_off", Off)):
            try:
                registry.register(kind, name)(cls)
            except Exception:
                pass  # Registered by an earlier test

    def run_bot(self, **kw):
        return runner.run(self.config, **kw)

    def assertOnce(self):
        self.assertEqual(len(SENT), len(set(SENT)), f"sent twice: {SENT}")

    def everything(self):
        return {(o, t) for o in ("t_a", "t_b") for t in TAGS} | {("t_mail", 3)}

    def test_a_normal_day_and_three_more_runs(self):
        self.run_bot()
        self.assertEqual(set(SENT), self.everything())
        for _ in range(3):
            self.assertTrue(self.run_bot()["skipped"])
        self.assertOnce()
        self.assertEqual(len(WRITTEN), 1)
        self.assertEqual(check_day.missing(self.config, DAY), [])

    def test_an_outlet_that_breaks_half_way_is_finished_later(self):
        BREAK["t_a"] = "Two"
        self.assertEqual([n for n, _ in self.run_bot()["adapters_failed"]], ["t_a"])
        self.assertIn(("t_b", "Three"), SENT)  # The others carried on
        self.assertEqual(check_day.missing(self.config, DAY), ["T A: only 1 of 3 haikus went out, after 1 failed run(s)."])
        BREAK.clear()
        self.run_bot()
        self.assertEqual(set(SENT), self.everything())
        self.assertOnce()

    def test_the_machine_dies_in_the_middle(self):
        with mock.patch.object(Each, "publish", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_bot()
        self.run_bot()
        self.assertEqual(set(SENT), self.everything())
        self.assertOnce()
        self.assertEqual(len(WRITTEN), 1)  # The same poems, not new ones

    def test_no_posting_when_it_cannot_save(self):
        with mock.patch.dict(os.environ, {"CBS_SAVE": "1"}), \
             mock.patch.object(runner.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "save")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_bot()
        self.assertEqual(SENT, [])

    def test_bad_haikus_are_never_posted_and_tried_again(self):
        GOOD[0] = False
        self.assertFalse(self.run_bot()["made"])
        self.assertEqual(SENT, [])
        self.assertEqual(check_day.missing(self.config, DAY), ["No haikus were written."])
        GOOD[0] = True
        self.run_bot()
        self.assertEqual(set(SENT), self.everything())

    def test_it_gives_up_after_four_failed_runs(self):
        BREAK["t_mail"] = True
        for _ in range(4):
            self.run_bot()
        BREAK.clear()
        self.run_bot()
        self.assertNotIn(("t_mail", 3), SENT)
        self.assertEqual(check_day.missing(self.config, DAY), ["T Mail: nothing went out, after 4 failed run(s)."])

    def test_a_damaged_record_stops_everything(self):
        path = pathlib.Path(self.dir.name) / "sent" / f"{DAY}.json"
        path.parent.mkdir()
        path.write_text("{ broken")
        with self.assertRaises(json.JSONDecodeError):
            self.run_bot()
        self.assertEqual(SENT, [])

    def test_which_day_is_checked(self):
        self.assertEqual(check_day.day_to_check(datetime(2027, 1, 1, 21, 43)), "2027-01-01")
        self.assertEqual(check_day.day_to_check(datetime(2027, 1, 2, 1, 5)), "2027-01-01")


class RealOutletsTest(unittest.TestCase):
    """The real posting code, with a pretend network that fails on the second haiku."""

    LOGINS = {
        "mastodon": {"MASTODON_INSTANCE_URL": "https://m.example", "MASTODON_ACCESS_TOKEN": "tttttttttt"},
        "bluesky": {"BLUESKY_HANDLE": "x.example", "BLUESKY_APP_PASSWORD": "pppppppppp"},
        "tumblr": {k: "kkkkkkkkkk" for k in ("TUMBLR_CONSUMER_KEY", "TUMBLR_CONSUMER_SECRET", "TUMBLR_OAUTH_TOKEN", "TUMBLR_OAUTH_SECRET")},
        "telegram": {"TELEGRAM_BOT_TOKEN": "1234567890:FAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE", "TELEGRAM_CHANNEL": "@x"},
        "wordpress": {"WORDPRESS_TOKEN": "tttttttttt", "WORDPRESS_BLOG_ID": "1"},
    }

    @staticmethod
    def answer(status=200):
        r = requests.Response()
        r.status_code, r.url = status, "https://example.com/x"
        r._content = json.dumps({"id": 7, "url": "u", "uri": "at://x", "cid": "c", "accessJwt": "j", "did": "d", "ID": 7, "URL": "u",
                                 "response": {"id": 7, "user": {"blogs": [{"name": "b", "primary": True}]}},
                                 "result": {"message_id": 7}}).encode()
        return r

    def go(self, name):
        import yaml
        config = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
        runner._load_plugins(config)
        with tempfile.TemporaryDirectory() as d:
            config.update(state_dir=d, adapters=[name])
            result = Result(event=Source(None).produce(), engine_id="e", content="x",
                            metadata={"haikus": [haiku(t) for t in TAGS], "themes": TAGS, "date": DAY})
            posts, state = [], {"broken": True}

            def pretend(url, **kw):
                if "createSession" in url:
                    return self.answer()
                posts.append(str(kw.get("data") or kw.get("json")))
                if state["broken"] and len(posts) == (2 if name != "wordpress" else 1):
                    raise requests.ConnectionError("reset")
                return self.answer()
            with mock.patch.dict(os.environ, self.LOGINS[name]), mock.patch("requests.post", pretend), \
                 mock.patch("requests.get", lambda *a, **k: self.answer()), mock.patch("time.sleep"):
                first = runner.post(config, result)
                self.assertEqual([n for n, _ in first[1]], [name])
                state["broken"] = False
                self.assertEqual(runner.post(config, result), ([name], []))
                count = len(posts)
                self.assertEqual(runner.post(config, result), ([], []))
                self.assertEqual(len(posts), count)
            return posts

    def test_all_of_them(self):
        for name in self.LOGINS:
            with self.subTest(name):
                posts = self.go(name)
                if name == "wordpress":
                    self.assertEqual(len(posts), 2)
                else:
                    self.assertEqual([next(t for t in TAGS if t in p) for p in posts], ["One", "Two", "Two", "Three"])


class PatienceTest(unittest.TestCase):
    def go(self, *codes, wait=""):
        answers = []
        for c in codes:
            r = requests.Response(); r.status_code = c
            if wait: r.headers["Retry-After"] = wait
            answers.append(r)
        with mock.patch("requests.post", side_effect=answers) as p, mock.patch("time.sleep") as s:
            return http.post("u").status_code, p.call_count, [c.args[0] for c in s.call_args_list]

    def test_busy_then_fine(self):
        self.assertEqual(self.go(429, 200, wait="5"), (200, 2, [6]))

    def test_other_errors_are_not_repeated(self):
        self.assertEqual(self.go(500), (500, 1, []))

    def test_a_very_long_wait_is_left_for_later(self):
        self.assertEqual(self.go(429, wait="3600"), (429, 1, []))


class SaveTest(unittest.TestCase):
    def test_two_jobs_saving_at_once(self):
        with tempfile.TemporaryDirectory() as d:
            sh = lambda cmd, cwd=d: subprocess.run(cmd, shell=True, cwd=cwd, check=True, capture_output=True, text=True)
            sh("git init -q --bare -b main hub.git && git clone -q hub.git a && cd a && git checkout -q -b main && mkdir state && "
               "echo 1 > state/x && git add . && git -c user.name=t -c user.email=t@example.com commit -qm s && git push -q -u origin main")
            sh("git clone -q hub.git b")
            for who in "ab":
                (pathlib.Path(d) / who / "state" / who).write_text("mine")
                sh(f"bash {ROOT}/scripts/save_state.sh 'from {who}' state", f"{d}/{who}")
            files = sh("git clone -q hub.git c && ls c/state").stdout.split()
            self.assertEqual(files, ["a", "b", "x"])


if __name__ == "__main__":
    unittest.main()
