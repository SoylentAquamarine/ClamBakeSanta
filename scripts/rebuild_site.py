#!/usr/bin/env python3
"""
Rebuild every page of the website from the haikus already in docs/archives/.

Use it after changing the look. It only writes files in docs/. It never calls
an AI, posts anywhere or touches the RSS feed.

    python scripts/rebuild_site.py
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml

from plugins.adapters.github_pages import GitHubPagesAdapter, _day_page, _home_page

CARD = re.compile(r'<div class="haiku-card">.*?</div>\s*<div class="hashtag">.*?</div>\s*</div>', re.S)


def main() -> int:
    config = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
    title = config["site_title"]
    docs = ROOT / "docs"
    archives = docs / "archives"
    cards = ""
    pages = sorted(archives.glob("????-??-??.html"))
    for page in pages:
        found = CARD.findall(page.read_text(encoding="utf-8"))
        cards = '<div class="poems">\n' + "\n".join(found) + "\n</div>" if found \
            else "<p>No haikus were written for this day.</p>"
        page.write_text(_day_page(cards, page.stem, title, "../", ""), encoding="utf-8")
    newest = pages[-1].stem
    (docs / "index.html").write_text(_home_page(cards, newest, title), encoding="utf-8")
    (docs / "daily.html").write_text(_day_page(cards, newest, title, "", "today"), encoding="utf-8")
    GitHubPagesAdapter(config)._update_archive_index(archives, title)
    print(f"Rebuilt {len(pages)} day(s). Front page shows {newest}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
