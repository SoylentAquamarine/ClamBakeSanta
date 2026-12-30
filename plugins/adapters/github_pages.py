"""
github_pages — Adapter plugin.

Writes static HTML and RSS to docs/ so GitHub Pages can serve the site.

Produces / updates:
  docs/index.html               — front page, with today's haikus on it
  docs/daily.html               — today's haikus on their own
  docs/archives/YYYY-MM-DD.html — permanent per-day archive page
  docs/archives/index.html      — auto-updated list of all archive links
  docs/feed.xml                 — RSS 2.0 feed (last 30 days)

GitHub Pages serves docs/ when enabled in repo settings.
The look is in docs/style.css. After changing this file, run
scripts/rebuild_site.py to redo every page. It posts nothing.
"""
from __future__ import annotations
import html as html_lib
import pathlib
from datetime import datetime
from zoneinfo import ZoneInfo

from framework.registry import register
from framework.adapters.base import BaseAdapter
from framework.models import Result


# Where to follow. Change it here and every page follows.
FOLLOW = [
    ("Bluesky", "https://bsky.app/profile/clambakesanta.bsky.social"),
    ("Mastodon", "https://mastodon.social/@ClamBakeSanta"),
    ("Tumblr", "https://www.tumblr.com/clambakesanta"),
    ("Telegram", "https://t.me/clambakesanta"),
    ("WordPress", "https://clambakesanta.wordpress.com"),
]
REPO = "https://github.com/SoylentAquamarine/ClamBakeSanta"

_SHORE = (
    '<svg class="shore" viewBox="0 0 1200 44" preserveAspectRatio="none" aria-hidden="true">'
    '<path fill="currentColor" d="M0 44V22C110 4 210 2 330 16S560 40 690 26 900 2 1010 8'
    's140 16 190 14V44Z"/></svg>'
)


def _long_date(date_str: str) -> str:
    """2026-12-29 -> Tuesday, December 29, 2026"""
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        return date_str
    return f"{d:%A}, {d:%B} {d.day}, {d.year}"


def _page(title: str, body: str, site_title: str, root: str = "",
          current: str = "", hero: str = "") -> str:
    """
    One page of the site. The look is in docs/style.css.

    root    : "" for pages in docs/, "../" for pages in docs/archives/
    current : which link in the top bar is this page
    hero    : extra content for the sea at the top (front page only)
    """
    def link(href: str, text: str, name: str) -> str:
        here = ' aria-current="page"' if name == current else ""
        return f'<a href="{root}{href}"{here}>{text}</a>'

    safe_title = html_lib.escape(title)
    description = "A haiku for every odd holiday and birthday, every day."
    home_class = ' class="home"' if hero else ""
    # The front page already has the name in large letters
    name = "" if hero else f'<a class="name" href="{root or "./"}">{html_lib.escape(site_title)}</a>'
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{safe_title}</title>
  <meta name="description" content="{description}">
  <meta property="og:title" content="{safe_title}">
  <meta property="og:description" content="{description}">
  <meta property="og:image" content="https://soylentaquamarine.github.io/ClamBakeSanta/santa_clambake.png">
  <link rel="icon" href="{root}santa_clambake.png">
  <link rel="alternate" type="application/rss+xml" title="{html_lib.escape(site_title)}" href="{root}feed.xml">
  <link rel="stylesheet" href="{root}style.css">
</head>
<body{home_class}>
  <header class="sea">
    <nav class="wrap bar" aria-label="Main">
      {name}
      {link("daily.html", "Today", "today")}
      {link("archives/", "Past days", "archive")}
      {link("feed.xml", "RSS", "rss")}
    </nav>
    {hero}
    {_SHORE}
  </header>
{body}
</body>
</html>
"""


def _render_haiku_cards(haiku_records: list[dict]) -> str:
    """The class names here are also read by _write_rss, so keep them."""
    if not haiku_records:
        return "<p>No haikus were written for this day.</p>"
    parts = []
    for rec in haiku_records:
        raw_theme = rec["theme"]
        display_theme = (
            f"Happy {raw_theme}" if raw_theme.lower().startswith("birthday") else raw_theme
        )
        theme = html_lib.escape(display_theme)
        lines = rec["haiku"].split("\n")
        # Last line is the hashtag line
        hashtag_line = html_lib.escape(lines[-1]) if lines else ""
        poem_lines = "\n".join(html_lib.escape(l) for l in lines[:-1])
        parts.append(
            f'<div class="haiku-card">'
            f'<h2>{theme}</h2>'
            f'<div class="haiku-text">{poem_lines}</div>'
            f'<div class="hashtag">{hashtag_line}</div>'
            f'</div>'
        )
    return '<div class="poems">\n' + "\n".join(parts) + "\n</div>"


def _day_page(cards: str, date_str: str, site_title: str, root: str, current: str) -> str:
    body = (
        f'  <main class="wrap">\n<h1 class="date">{html_lib.escape(_long_date(date_str))}</h1>\n'
        f'{cards}\n<p class="more"><a href="{root}archives/">See past days</a></p>\n  </main>'
    )
    title = f"{_long_date(date_str)} | {site_title}"
    return _page(title, body, site_title, root, current)


def _home_page(cards: str, date_str: str, site_title: str) -> str:
    follow = "\n".join(f'<li><a href="{url}">{name}</a></li>' for name, url in FOLLOW)
    hero = f"""<div class="wrap hero">
      <img src="santa_clambake.png" width="512" height="512"
           alt="Painting of Santa in his red suit, sitting on a beach beside a grill full of clams">
      <div class="words">
        <h1>{html_lib.escape(site_title)}</h1>
        <p>Santa has the rest of the year off. He spends it at the beach, writing a haiku for every odd holiday.</p>
      </div>
    </div>"""
    body = f"""  <main class="wrap">
    <h2 class="date">{html_lib.escape(_long_date(date_str))}</h2>
{cards}
    <p class="more"><a href="archives/">See past days</a></p>
  </main>
  <footer class="deep">
    <div class="wrap">
      <div class="about">
        <section>
          <h2>Follow along</h2>
          <ul>
{follow}
<li><a href="feed.xml">RSS</a></li>
          </ul>
        </section>
        <section>
          <h2>Who really writes these?</h2>
          <p>An AI does. It doesn't pick the subjects, though. Those come from lists of holidays, birthdays and events in the night sky.</p>
          <p>A program counts the syllables, 5-7-5, and sends most mistakes back for another try. Then it posts the day's poems by itself.</p>
          <p><a href="{REPO}">See how it's built</a></p>
        </section>
      </div>
      <p class="small">Made by Steve Pleasants. Running since April 2026.</p>
    </div>
  </footer>"""
    return _page(f"{site_title}: a haiku for every odd holiday", body, site_title, hero=hero)


@register("adapters", "github_pages")
class GitHubPagesAdapter(BaseAdapter):
    """
    Writes the static site files committed to docs/ by the workflow.
    No external services, no credentials needed — just file writes.
    """

    def publish(self, result: Result) -> bool:
        out_dir = pathlib.Path(self.config.get("output_dir", "docs"))
        archives_dir = out_dir / "archives"
        archives_dir.mkdir(parents=True, exist_ok=True)

        site_title = self.config.get("site_title", "Clam Bake Santa")
        base_url = self.config.get("site_base_url", "").rstrip("/")
        date_str = result.event.date_str
        haiku_records = result.metadata.get("haikus", [])

        cards = _render_haiku_cards(haiku_records)

        # ── index.html and daily.html ─────────────────────────────────────────
        (out_dir / "index.html").write_text(
            _home_page(cards, date_str, site_title), encoding="utf-8")
        (out_dir / "daily.html").write_text(
            _day_page(cards, date_str, site_title, "", "today"), encoding="utf-8")

        # ── archives/YYYY-MM-DD.html ──────────────────────────────────────────
        (archives_dir / f"{date_str}.html").write_text(
            _day_page(cards, date_str, site_title, "../", ""), encoding="utf-8")

        # ── archives/index.html ───────────────────────────────────────────────
        self._update_archive_index(archives_dir, site_title)

        # ── feed.xml ──────────────────────────────────────────────────────────
        self._write_rss(out_dir, archives_dir, site_title, base_url)

        return True

    def _update_archive_index(self, archives_dir: pathlib.Path, site_title: str) -> None:
        """Every day with haikus, newest month first."""
        months: dict[str, list[datetime]] = {}
        for p in sorted(archives_dir.glob("????-??-??.html"), reverse=True):
            try:
                day = datetime.strptime(p.stem, "%Y-%m-%d")
            except ValueError:
                continue
            months.setdefault(f"{day:%B} {day.year}", []).append(day)

        sections = []
        for month, days in months.items():
            items = "".join(
                f'<li><a href="{d:%Y-%m-%d}.html" aria-label="{d:%B} {d.day}, {d.year}">{d.day}</a></li>'
                for d in reversed(days)
            )
            sections.append(f'<section class="month"><h2>{month}</h2><ul class="days">{items}</ul></section>')
        body = '  <main class="wrap">\n<h1 class="date">Past days</h1>\n' + "\n".join(sections) + "\n  </main>"
        (archives_dir / "index.html").write_text(
            _page(f"Past days | {site_title}", body, site_title, "../", "archive"),
            encoding="utf-8",
        )

    def _write_rss(
        self,
        out_dir: pathlib.Path,
        archives_dir: pathlib.Path,
        site_title: str,
        base_url: str,
    ) -> None:
        files = sorted(
            [p for p in archives_dir.glob("*.html") if p.stem != "index"],
            key=lambda p: p.stem,
            reverse=True,
        )[:30]  # last 30 days in feed

        items_xml = []
        for p in files:
            ymd = p.stem
            link = f"{base_url}/archives/{p.name}"
            try:
                dt = datetime.strptime(ymd, "%Y-%m-%d")
                pub = dt.strftime("%a, %d %b %Y 12:00:00 +0000")
            except ValueError:
                pub = ""
            # Pull ALL haiku cards from the archive file for description
            try:
                import re
                raw_html = p.read_text(encoding="utf-8")
                # Extract each card: theme heading + poem lines + hashtag line
                cards = re.findall(
                    r'<div class="haiku-card">(.*?)</div>\s*</div>',
                    raw_html, re.S
                )
                card_blocks = []
                for card in cards:
                    theme_m = re.search(r'<h2[^>]*>(.*?)</h2>', card, re.S)
                    poem_m  = re.search(r'class="haiku-text">(.*?)</div>', card, re.S)
                    tag_m   = re.search(r'class="hashtag">(.*?)</div>', card, re.S)
                    theme_t = re.sub(r"<[^>]+>", "", theme_m.group(1)).strip() if theme_m else ""
                    poem_t  = re.sub(r"<[^>]+>", "", poem_m.group(1)).strip()  if poem_m  else ""
                    tag_t   = re.sub(r"<[^>]+>", "", tag_m.group(1)).strip()   if tag_m   else ""
                    # poem uses white-space:pre-line so newlines are literal \n
                    # strip trailing commas from each line before joining
                    poem_t = "<br>".join(l.rstrip(",") for l in poem_t.split("\n") if l.strip())
                    block = f"<p><strong>{theme_t}</strong><br>{poem_t}<br><em>{tag_t}</em></p>"
                    card_blocks.append(block)
                desc_html = "\n".join(card_blocks) if card_blocks else ""
            except Exception:
                desc_html = ""

            items_xml.append(
                f"  <item>\n"
                f"    <title>{html_lib.escape(f'{site_title} — {ymd}')}</title>\n"
                f"    <link>{html_lib.escape(link)}</link>\n"
                f"    <guid isPermaLink=\"true\">{html_lib.escape(link)}</guid>\n"
                f"    <pubDate>{pub}</pubDate>\n"
                f"    <description><![CDATA[{desc_html}]]></description>\n"
                f"  </item>"
            )

        rss = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0">\n'
            '  <channel>\n'
            f'    <title>{html_lib.escape(site_title)}</title>\n'
            f'    <link>{html_lib.escape(base_url)}/</link>\n'
            f'    <description>Daily haikus celebrating holidays and birthdays.</description>\n'
            f'    <language>en-us</language>\n'
            + "\n".join(items_xml) + "\n"
            '  </channel>\n'
            '</rss>\n'
        )
        (out_dir / "feed.xml").write_text(rss, encoding="utf-8")
