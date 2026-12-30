#!/usr/bin/env python3
"""
Step 3: is everything out? Emails Steve if not. Posts nothing.

Runs late in the evening as a job of its own (check_day.yml), so it notices
even when the daily job never started.
"""
from __future__ import annotations

import json
import pathlib
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml

from framework.alerts import send_failure_alert
from framework.ledger import Ledger

NAMES = {"email_list": "the daily email", "github_pages": "the website", "wordpress": "WordPress"}


def day_to_check(now: datetime) -> str:
    """Before noon it means yesterday, because this job can start late too."""
    return (now - timedelta(days=1) if now.hour < 12 else now).strftime("%Y-%m-%d")


def missing(config: dict, day: str) -> list[str]:
    path = pathlib.Path(config.get("state_dir", "state")) / "haiku_log" / f"{day}.json"
    try:
        tags = [h.get("tag", "") for h in json.loads(path.read_text(encoding="utf-8"))]
    except (OSError, json.JSONDecodeError):
        tags = []
    if not tags:
        return ["No haikus were written."]

    ledger, found = Ledger(config, day), []
    for outlet in config.get("adapters", []):
        if outlet in ledger.data["off"]:
            continue
        sent = ledger.data["sent"].get(outlet, {})
        name = NAMES.get(outlet, outlet.replace("_", " ").title())
        if "_all" in sent:
            continue
        got = sum(t in sent for t in tags)
        if got < len(tags):
            tries = ledger.data["tries"].get(outlet, 0)
            what = f"only {got} of {len(tags)} haikus went out" if got else "nothing went out"
            found.append(f"{name[0].upper() + name[1:]}: {what}" + (f", after {tries} failed run(s)." if tries else "."))
    return found


def main() -> int:
    config = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
    day = day_to_check(datetime.now(ZoneInfo(config.get("timezone", "America/New_York"))))
    found = missing(config, day)
    if not found:
        print(f"{day}: everything is out.")
        return 0
    print(f"{day}:\n" + "\n".join(found))
    send_failure_alert(
        subject=f"Clam Bake Santa: something is missing for {day}",
        body_lines=[*found, "", "The bot tried during the day and won't try this day again.",
                    "Details: https://github.com/SoylentAquamarine/ClamBakeSanta/actions/workflows/daily.yml"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
