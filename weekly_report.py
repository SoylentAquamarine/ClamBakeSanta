#!/usr/bin/env python3
"""
Email Steve a report on how Clam Bake Santa is doing.

    python weekly_report.py               the last 7 full days
    python weekly_report.py --days 31     any other number of days
    python weekly_report.py --all-time    since the beginning
    python weekly_report.py --save x.html write it to a file, don't email it

Everything comes from files in state/. Nothing here talks to an AI.
Every period ends yesterday, because today's haikus may not be out yet.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import smtplib
from collections import Counter
from datetime import date, datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

STATE = Path("state")
ZONE = ZoneInfo("America/New_York")
OUTLETS = {"wordpress": "WordPress", "bluesky": "Bluesky", "tumblr": "Tumblr",
           "mastodon": "Mastodon", "telegram": "Telegram"}
FIRST_DAY = date(2026, 4, 17)
RUN_LOG_DAYS = 30        # state/run_log keeps this many days

_COMMON = set("""the and with from into over under through that this they them their there then than what when where
while your you our his her its for are was were has have had not but all one two each every more like upon beneath
above still now here day night time""".split())


# ── Reading ───────────────────────────────────────────────────────────────────

def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def reactions(platform: dict) -> dict:
    """The same four numbers for every outlet, whatever it calls them."""
    likes = platform.get("likes", platform.get("notes", platform.get("upvotes", 0))) or 0
    shares = platform.get("boosts", platform.get("reposts", 0)) or 0
    replies = platform.get("replies", platform.get("comments", 0)) or 0
    return {"likes": likes, "shares": shares, "replies": replies, "total": likes + shares + replies}


def kind(theme: str) -> str:
    if theme.lower().startswith("birthday"):
        return "Birthdays"
    if re.search(r"\b(moon|meteor|equinox|solstice|season|eclipse|zodiac|enters|retrograde|shower)\b", theme, re.I):
        return "Night sky"
    return "Holidays"


def load_day(day: date) -> dict:
    """Everything recorded about one day."""
    name = f"{day}.json"
    engagement = _read(STATE / "engagement" / name, {})
    runs = _read(STATE / "run_log" / name, [])
    ids = _read(STATE / "post_ids" / name, {})
    haikus = []
    for h in _read(STATE / "haiku_log" / name, []):
        entry = engagement.get(h.get("tag", ""), {})
        by = {p: reactions(v) for p, v in entry.get("platforms", {}).items()}
        haikus.append({
            "day": day, "theme": h.get("theme", ""), "poem": h.get("haiku", "").split("\n")[:3], "by": by,
            "total": sum(r["total"] for r in by.values()),
            "links": {p: v.get("url") for p, v in ids.get(h.get("tag", ""), {}).items() if v.get("url")},
        })
    blog = engagement.get("_wp_daily", {}).get("platforms", {}).get("wordpress", {})
    first = min((r["timestamp"] for r in runs if r.get("timestamp")), default=None)
    return {
        "day": day, "haikus": haikus, "blog": {**reactions(blog), "views": blog.get("views", 0), "url": blog.get("url")},
        "posts": Counter(p for tag in ids.values() for p in tag),
        "failed": [(a, str(e)) for r in runs for a, e in r.get("adapters_failed", [])],
        "blocked": [w.get("theme", "") for r in runs for w in r.get("writers_block", [])],
        "finished": datetime.fromisoformat(first).astimezone(ZONE) if first else None,
    }


def summarize(days: list[dict]) -> dict:
    out = {p: Counter() for p in OUTLETS}
    for d in days:
        for p, n in d["posts"].items():
            if p in out:
                out[p]["posts"] += n
        out["wordpress"].update({k: d["blog"][k] for k in ("likes", "shares", "replies", "total", "views")})
        for h in d["haikus"]:
            for p, r in h["by"].items():
                if p in out and p != "wordpress":
                    out[p].update(r)
    haikus = [h for d in days for h in d["haikus"]]
    return {"outlets": out, "haikus": haikus, "total": sum(c["total"] for c in out.values()),
            "views": out["wordpress"]["views"], "missed": [d["day"] for d in days if not d["haikus"]]}


def audience(end: date) -> dict:
    """{outlet: (followers now, change or None)}. The change is against about a week before."""
    counts = _read(STATE / "engagement" / "audience.json", {})
    result = {}
    for p in OUTLETS:
        dated = sorted((d, v[p]) for d, v in counts.items() if v.get(p) is not None)
        if dated:
            before = [n for d, n in dated if d <= str(end - timedelta(days=6))]
            result[p] = (dated[-1][1], dated[-1][1] - before[-1] if before else None)
    return result


# ── Writing ───────────────────────────────────────────────────────────────────

SEA, SAND, RED, INK, QUIET, LINE = "#1d5658", "#f3dcb0", "#a3201b", "#2b2118", "#5f564b", "#d9d2c5"
e = html.escape


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def short(d: date) -> str:
    return f"{d:%a}, {d:%b} {d.day}"


def change(now: int, before: int | None) -> str:
    if before is None:
        return ""
    diff = now - before
    return "same" if diff == 0 else f"{'up' if diff > 0 else 'down'} {abs(diff):,}"


def heading(text: str) -> str:
    return f'<h2 style="font:bold 20px Georgia,serif;color:{SEA};margin:34px 0 10px;">{e(text)}</h2>'


def para(text: str, color: str = INK) -> str:
    return f'<p style="margin:0 0 10px;color:{color};">{text}</p>'


def table(head: list[str], rows: list[list], left: int = 1) -> str:
    """The first `left` columns are text, the rest are numbers."""
    side = lambda i: "left" if i < left else "right"
    top = "".join(f'<th style="text-align:{side(i)};padding:6px 8px;border-bottom:2px solid {SEA};font-size:14px;">'
                  f'{e(h)}</th>' for i, h in enumerate(head))
    body = "".join(
        "<tr>" + "".join(f'<td style="text-align:{side(i)};padding:6px 8px;border-bottom:1px solid {LINE};'
                         f'vertical-align:top;">{c}</td>' for i, c in enumerate(row)) + "</tr>" for row in rows)
    return f'<table style="width:100%;border-collapse:collapse;font-size:15px;"><tr>{top}</tr>{body}</table>'


def poem_block(h: dict) -> str:
    where = ", ".join(f"{OUTLETS.get(p, p)} {r['total']}" for p, r in h["by"].items() if r["total"])
    link = h["links"].get("mastodon")
    title = f'<a style="color:{RED};" href="{e(link)}">{e(h["theme"])}</a>' if link else e(h["theme"])
    return (f'<div style="margin:0 0 18px;padding-left:14px;border-left:4px solid {SAND};">'
            f'<b style="color:{RED};">{title}</b> <span style="color:{QUIET};">{short(h["day"])}</span><br>'
            f'<span style="font:18px/1.5 Georgia,serif;">{"<br>".join(e(x) for x in h["poem"])}</span><br>'
            f'<span style="color:{QUIET};font-size:14px;">{plural(h["total"], "reaction")}'
            f'{": " + e(where) if where else ""}</span></div>')


def problems(days: list[dict], end: date) -> list[str]:
    found = []
    recent = [d for d in days if d["day"] > end - timedelta(days=RUN_LOG_DAYS)]
    missed = [d for d in days if not d["haikus"]]
    if missed:
        names = ", ".join(short(d["day"]) for d in missed[:12]) + (" and more" if len(missed) > 12 else "")
        found.append(f"<b>No haikus on {plural(len(missed), 'day')}:</b> {names}.")
    for d in recent:
        for outlet, error in d["failed"]:
            code = re.search(r"\b([45]\d\d) (?:Client|Server) Error: ([A-Za-z ]+?)(?: for|$)", error)
            why = f"{code[2]} ({code[1]})" if code else "the connection was dropped" if "onnection" in error else error[:80]
            sent, wanted = d["posts"].get(outlet, 0), len(d["haikus"])
            done = _read(STATE / "sent" / f"{d['day']}.json", {}).get("sent", {}).get(outlet, {})
            if "_all" in done or (wanted and len(done) >= wanted):
                part = " A later run sent the rest."
            elif outlet in ("wordpress", "github_pages", "email_list"):
                part = ""
            else:
                part = f" {sent} of {wanted} got out."
            found.append(f"<b>{OUTLETS.get(outlet, outlet)} failed on {short(d['day'])}:</b> {e(why)}.{part}")
        if d["blocked"]:
            found.append(f"<b>A subject was skipped on {short(d['day'])}:</b> {e(', '.join(d['blocked']))}. No haiku passed the check.")
    return found


def suggestion(now: dict, issues: list[str], people: dict) -> str:
    """One thing worth doing, from the numbers. The first that applies."""
    if any("failed on" in i and "later run" not in i for i in issues):
        return "Look at the outlet that failed. The bot tries several times a day, so this one needs a person."
    if now["missed"]:
        return "Find out why days are being missed. An outside check later in the day would catch it."
    silent = [OUTLETS[p] for p, c in now["outlets"].items() if c["posts"] and not c["total"] and p != "telegram"]
    if silent:
        return (f"{' and '.join(silent)} had no reactions at all. Try haikus on pictures there, or put the effort "
                "where people do respond.")
    return "Look at the best haikus above and add more subjects like them."


def build(days: list[dict], before: list[dict] | None, history: list[dict], title: str) -> tuple[str, str]:
    """(html, one line for the subject)"""
    start, end = days[0]["day"], days[-1]["day"]
    now, old = summarize(days), summarize(before) if before else None
    people, issues = audience(end), problems(days, end)
    posted = len(days) - len(now["missed"])
    total, was = now["total"], old["total"] if old else None

    out = []
    lead = (f"Santa wrote <b>{plural(len(now['haikus']), 'haiku')}</b> on {posted} of {plural(len(days), 'day')}. "
            f"People reacted <b>{total:,} times</b>")
    lead += f", {change(total, was)} from {was:,} in the period before" if was is not None and total != was else \
            ", the same as the period before" if was is not None else ""
    lead += f". The WordPress posts were viewed {plural(now['views'], 'time')}."
    out.append(f'<div style="font-size:18px;line-height:1.5;">{para(lead)}</div>')

    out.append(heading("What went wrong"))
    if issues:
        out.append('<ul style="margin:0;padding-left:20px;">' +
                   "".join(f'<li style="margin-bottom:6px;">{i}</li>' for i in issues) + "</ul>")
    else:
        out.append(para("Nothing. Every day went out and every outlet worked."))
    if len(days) > RUN_LOG_DAYS:
        out.append(para(f"Failures are only kept for {RUN_LOG_DAYS} days, so older ones aren't here.", QUIET))

    out.append(heading("Where people respond"))
    rows = []
    for p, c in sorted(now["outlets"].items(), key=lambda kv: -kv[1]["total"]):
        if p == "telegram":
            cells = ["not shared", "", "", ""]
        else:
            cells = [c["likes"], c["shares"] if p not in ("wordpress", "tumblr") else "",
                     c["replies"] if p != "tumblr" else "", f"<b>{c['total']}</b>"]
        followers = ""
        if p in people:
            n, diff = people[p]
            followers = f"{n:,}" + (f" ({diff:+d})" if diff else "")
        row = [OUTLETS[p], c["posts"], *cells]
        if old:
            row.append("" if p == "telegram" else old["outlets"][p]["total"])
        rows.append(row + [followers])
    out.append(table(["Outlet", "Posts", "Likes", "Shares", "Replies", "All"] + (["Before"] if old else []) +
                     ["Followers"], rows))
    out.append(para("Tumblr only gives one combined number. Telegram doesn't tell bots about reactions. "
                    "Reactions are counted for about three days after each post.", QUIET))

    best = sorted((h for h in now["haikus"] if h["total"]), key=lambda h: (-h["total"], h["day"]))[:5]
    out.append(heading("The haikus people liked"))
    out.append("".join(map(poem_block, best)) if best else
               para("No single haiku got a reaction. WordPress reactions are for the whole day's post, so they are in "
                    "the next table."))

    if len(days) <= 40:
        out.append(heading("Day by day"))
        out.append(table(["Day", "Subjects", "Out at", "Views", "Reactions"], [[
            short(d["day"]).replace(" ", "&nbsp;"), e(", ".join(h["theme"] for h in d["haikus"])) or "<i>nothing written</i>",
            f"{d['finished']:%I:%M&nbsp;%p}".lstrip("0") if d["finished"] else "", d["blog"]["views"],
            d["blog"]["total"] + sum(h["total"] - h["by"].get("wordpress", {}).get("total", 0) for h in d["haikus"]),
        ] for d in reversed(days)], left=2))
        times = [d["finished"] for d in days if d["finished"]]
        if times:
            hours = sorted(t.hour * 60 + t.minute for t in times)
            show = lambda m: f"{(m // 60 - 1) % 12 + 1}:{m % 60:02d} {'AM' if m < 720 else 'PM'}"
            out.append(para(f"Posting finished between {show(hours[0])} and {show(hours[-1])} Eastern. It is set to "
                            "start at 9:00 UTC, which is 4:00 AM Eastern in winter and 5:00 AM in summer.", QUIET))

    kinds = {}
    for h in now["haikus"]:
        kinds.setdefault(kind(h["theme"]), []).append(h["total"])
    words = Counter(w for h in now["haikus"] for w in set(re.findall(r"[a-z]{4,}", " ".join(h["poem"]).lower()))
                    if w not in _COMMON)
    out.append(heading("The writing"))
    out.append(table(["Kind of subject", "Haikus", "Reactions each"],
                     [[k, len(v), f"{sum(v) / len(v):.2f}"] for k, v in sorted(kinds.items(), key=lambda x: -len(x[1]))]))
    if words and now["haikus"]:
        top = ", ".join(f"{w} ({100 * n // len(now['haikus'])}%)" for w, n in words.most_common(10))
        out.append(f'<div style="margin-top:12px;">{para("<b>Most used words,</b> and the share of haikus they are in: " + e(top) + ".")}</div>')

    whole = summarize(history)
    months = {}
    for d in history:
        months.setdefault(f"{d['day']:%B %Y}", []).append(d)
    rows = []
    for name, ds in reversed(months.items()):
        s = summarize(ds)
        rows.append([name, f"{len(ds) - len(s['missed'])} of {len(ds)}", len(s["haikus"]), s["views"], s["total"]])
    out.append(heading("Since the beginning"))
    out.append(para(f"{plural(len(whole['haikus']), 'haiku')} since {FIRST_DAY:%B} {FIRST_DAY.day}, {FIRST_DAY.year}, with "
                    f"{plural(whole['total'], 'reaction')} and {plural(whole['views'], 'WordPress view')}."))
    out.append(table(["Month", "Days", "Haikus", "Views", "Reactions"], rows))
    record = max(whole["haikus"], key=lambda h: h["total"], default=None)
    if record and record["total"] and len(days) < len(history):
        out.append(f'<div style="margin-top:20px;">{para("<b>The most liked haiku so far</b>")}{poem_block(record)}</div>')

    out.append(heading("Worth trying next"))
    out.append(para(suggestion(now, issues, people)))

    span = f"{start:%B} {start.day} to {end:%B} {end.day}, {end.year}"
    page = f"""<!doctype html>
<html><body style="margin:0;background:#ffffff;">
<div style="max-width:680px;margin:0 auto;font:16px/1.5 Arial,Helvetica,sans-serif;color:{INK};">
<div style="background:{SEA};color:#ffffff;padding:22px 24px;">
<div style="font:bold 28px Georgia,serif;">Clam Bake Santa</div>
<div>{e(title)}: {span}</div>
</div>
<div style="padding:22px 24px 30px;">
{"".join(out)}
<p style="margin:34px 0 0;color:{QUIET};font-size:14px;"><a style="color:{RED};" href="https://soylentaquamarine.github.io/ClamBakeSanta/">Website</a> and
<a style="color:{RED};" href="https://github.com/SoylentAquamarine/ClamBakeSanta">project</a></p>
</div></div></body></html>"""
    trouble = f", {plural(len(issues), 'problem')}" if issues else ""
    return page, f"{plural(len(now['haikus']), 'haiku')}, {plural(total, 'reaction')}{trouble}"


# ── Sending ───────────────────────────────────────────────────────────────────

def send_email(subject: str, page: str) -> None:
    gmail, pw, to = (os.environ.get(k) for k in ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "REPORT_EMAIL"))
    if not gmail or not pw or not to:
        raise SystemExit("GMAIL_ADDRESS, GMAIL_APP_PASSWORD and REPORT_EMAIL are all needed to send the report.")
    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = subject, f"Clam Bake Santa <{gmail}>", to
    msg.attach(MIMEText(page, "html", "utf-8"))
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(gmail, pw)
        smtp.sendmail(gmail, to, msg.as_string())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--all-time", action="store_true")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--save", help="write the report here and don't email it")
    args = parser.parse_args()

    global STATE
    config = yaml.safe_load(Path("config.yml").read_text(encoding="utf-8"))
    STATE = Path(config.get("state_dir", "state"))

    end = datetime.now(ZONE).date() - timedelta(days=1)
    history = [load_day(FIRST_DAY + timedelta(days=i)) for i in range((end - FIRST_DAY).days + 1)]
    if args.all_time:
        days, before, title = history, None, "All-time report"
    else:
        n = max(1, min(args.days, len(history)))
        days = history[-n:]
        before = history[-2 * n:-n] if len(history) >= 2 * n else None
        title = "Weekly report" if n == 7 else f"{n}-day report"
    page, line = build(days, before, history, title)
    if args.save:
        Path(args.save).write_text(page, encoding="utf-8")
        print(f"Saved. Subject would be: {line}")
    else:
        send_email(f"Clam Bake Santa {title.lower()}: {line}", page)
        print("Sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
