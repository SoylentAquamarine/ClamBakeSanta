"""
What has been sent, one file for each day: state/sent/YYYY-MM-DD.json

    {
      "sent":  {"mastodon": {"TickTockDay": "2026-12-30T14:02:11+00:00"},
                "email_list": {"_all": "..."}},
      "tries": {"telegram": 2},       runs in which this outlet failed
      "off":   ["discord"]            outlets without a login
    }

An outlet that posts each haiku on its own has one entry for each. One that
sends the whole day at once has a single entry, "_all".

This is what makes it safe to run the bot several times a day: only what isn't
in here is sent.
"""
from __future__ import annotations

import json
import pathlib
from datetime import datetime, timezone

WHOLE_DAY = "_all"
MAX_TRIES = 4   # Then a person has to look at it


class Ledger:
    def __init__(self, config: dict, date_str: str):
        self.path = pathlib.Path(config.get("state_dir", "state")) / "sent" / f"{date_str}.json"
        self.data = {"sent": {}, "tries": {}, "off": []}
        if self.path.exists():
            # A damaged file must stop the run. Reading it as empty would post everything again.
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        new.replace(self.path)

    def is_sent(self, outlet: str, item: str = WHOLE_DAY) -> bool:
        return item in self.data["sent"].get(outlet, {})

    def mark(self, outlet: str, item: str = WHOLE_DAY) -> None:
        self.data["sent"].setdefault(outlet, {})[item] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._save()

    def failed(self, outlet: str) -> None:
        self.data["tries"][outlet] = self.data["tries"].get(outlet, 0) + 1
        self._save()

    def given_up(self, outlet: str) -> bool:
        return self.data["tries"].get(outlet, 0) >= MAX_TRIES

    def switched_off(self, outlet: str, off: bool) -> None:
        if off != (outlet in self.data["off"]):
            self.data["off"] = sorted(set(self.data["off"]) ^ {outlet})
            self._save()
