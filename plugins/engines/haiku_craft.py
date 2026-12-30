"""
What makes a good Clam Bake Santa haiku.

The engine asks for several haikus at once, throws away the ones that break a
rule, and lets the AI pick the best of the rest. The rules are here:

  mood()       playful or plain. Decided by code, never by the AI
  facts()      a little background on the person, from Wikipedia
  write()      the request for a batch of haikus
  problem()    why a haiku is refused, or None if it is fine
  choose()     the request to pick the best one
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from urllib.parse import quote

import requests

from framework.haiku_validator import AMBIGUOUS_WORDS, find_ambiguous_word, validate_haiku

log = logging.getLogger(__name__)

BATCH = 6

# ── Mood ──────────────────────────────────────────────────────────────────────
# No jokes on days about faith, loss, illness, war, identity or rights.
# When in doubt a word belongs here: a plain haiku on a silly day does no harm.
_PLAIN = re.compile(
    r"\b(aids|hiv|cancer(?! season)|disease|illness|health|autism|disabilit\w*|special education|stutter\w*"
    r"|syndrome|suicide|grief|hospice|survivors?|victims?|awareness|remembrance|memorial(?<!sock memorial)"
    r"|veterans?|armed forces|war|peace|pearl harbor|patriot|d-day|holocaust|genocide|slave\w*|emancipation"
    r"|juneteenth|martin luther king|mlk|civil rights|human rights|equality|women'?s|indigenous|native|heritage"
    r"|refugees?|migrants?|poverty|hunger|homeless\w*|violence|bullying|pride|transgender|racial|racism|tolerance"
    r"|christmas|nativity|easter|good friday|palm sunday|ash wednesday|lent|epiphany|advent|pentecost|saints?"
    r"|st\.|patrick|ramadan|eid|hanukkah|chanukah|passover|rosh hashanah|yom|purim|sukkot|diwali|holi|vesak"
    r"|buddha|kwanzaa|lunar new year|day of the dead|dia de los muertos|prayer|religi\w*|bible|church"
    r"|nurses?|firefighters?|police|first responders?|organ donor|blood donor|adoption|foster)\b", re.I)


def is_birthday(theme: str) -> bool:
    return theme.lower().startswith("birthday ")


def mood(theme: str) -> str:
    """'person', 'plain' or 'playful'."""
    if is_birthday(theme):
        return "person"
    return "plain" if _PLAIN.search(theme) else "playful"


# ── Facts ─────────────────────────────────────────────────────────────────────

def facts(theme: str, mm_dd: str) -> str:
    """
    Two sentences about a birthday person, or "" if we aren't sure.

    The birth date on the page has to match today, so a different person with
    the same name is never used.
    """
    if not is_birthday(theme):
        return ""
    name = theme[9:].strip()
    try:
        resp = requests.get(
            "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(name.replace(" ", "_"), safe=""),
            headers={"User-Agent": "ClamBakeSanta/1.0 (https://github.com/SoylentAquamarine/ClamBakeSanta)"},
            timeout=10)
        if resp.status_code != 200:
            return ""
        page = resp.json()
        if page.get("type") != "standard":
            return ""
        text = page.get("extract", "")
        born = datetime.strptime("2000-" + mm_dd, "%Y-%m-%d")
        if not re.search(rf"\b({born:%B} {born.day}|{born.day} {born:%B})\b", text[:400]):
            log.info("No facts used for %r: the birth date didn't match", name)
            return ""
        return text[:600]
    except Exception as exc:
        log.info("No facts for %r: %s", name, type(exc).__name__)
        return ""


# ── Words ─────────────────────────────────────────────────────────────────────
# Worn out: these filled two thirds of the poems in late 2026.
WORN_OUT = frozenset("""
soft softly softest bright brightly brighter warm warmth warmly glow glows glowing gleam gleams shimmer shimmers
sparkle sparkles twinkle twinkles joy joys joyful joyous delight delights bliss heart hearts dream dreams dreamy
dance dances dancing whisper whispers whispering gentle gently golden drift drifts drifting bloom blooms
celebrate celebrates magic magical wonder wonders cheer cheers embrace laughter smiles symphony tapestry
""".split())

# Never, in any mood
_NEVER = re.compile(
    r"\b(god|gods|jesus|christ|allah|buddha|lord|bible|heaven|hell|damn|pray\w*|sin|sins|holy|race|races|tribe\w*"
    r"|savage\w*|exotic|oriental|gypsy|gypsies|cripple\w*|crazy|insane|lame|dumb|fat|ugly|sexy?|nude|naked|drunk\w*"
    r"|booze|gun|guns|kill\w*|murder\w*|blood\w*|suicide|president|congress|vote\w*|liberal\w*|republican\w*"
    r"|democrat\w*)\b", re.I)

# Santa jokes don't belong on the serious days
_SANTA = re.compile(r"\b(santa|clams?|sleigh|elf|elves|reindeer|ho ho|north pole)\b", re.I)


def problem(poem: str, theme: str) -> str | None:
    """Why this three-line poem can't be used, or None."""
    lines = poem.split("\n")
    if len(lines) != 3:
        return "not three lines"
    odd = find_ambiguous_word(poem)
    if odd:
        return f"uses '{odd}', which people count differently"
    ok, counts = validate_haiku(poem)
    if not ok:
        return "counts " + "-".join(map(str, counts)) if counts else "can't be counted"
    allowed = set(re.findall(r"[a-z]+", theme.lower()))
    worn = [w for w in re.findall(r"[a-z]+", poem.lower()) if w in WORN_OUT and w not in allowed]
    if worn:
        return f"uses the worn-out word '{worn[0]}'"
    bad = _NEVER.search(poem)
    if bad and bad.group().lower() not in allowed:
        return f"uses '{bad.group()}'"
    if mood(theme) == "plain" and _SANTA.search(poem):
        return "puts Santa in a serious day"
    return None


# ── Requests to the AI ────────────────────────────────────────────────────────

SYSTEM_PROMPT = (
    "You write haikus as Clam Bake Santa: Santa Claus in his off season, living on a beach, grilling clams. "
    "He is observant, dry and kind. He notices small real things. Any joke is on himself, never on a person, "
    "a people, a faith, a body or a place. Everything is fit for a family of any background to read aloud. "
    "No politics, no religion, no stereotypes, no accents."
)

_MOODS = {
    "playful": (
        "This is a silly day, so have fun. Each haiku needs a small surprise or a dry joke in the last line. "
        "Santa, the beach or the clams may appear in about half of them, only where it is funny."
    ),
    "plain": (
        "This day matters deeply to people. No jokes, no Santa, no beach, no clams. Write quietly and plainly "
        "about one small human thing: a hand, a chair, a name, a door. Don't preach, don't explain, and don't "
        "speak for a faith or a people."
    ),
    "person": (
        "This is a real person's birthday. Each haiku must show what they are known for through one exact thing: "
        "an instrument, a tool, a book, a role. Be fond of them. Never mention looks, health, death, age, love "
        "life or scandal. Light humor is welcome if it is on Santa."
    ),
}


def write(theme: str, background: str, avoid: list[str], refused: list[str]) -> str:
    kind = mood(theme)
    subject = theme[9:] if is_birthday(theme) else theme
    parts = [f"Subject: {subject}", _MOODS[kind]]
    if background:
        parts.append(f"Background, for facts only. Don't copy its wording:\n{background}")
    else:
        parts.append("Use only facts you are sure of. If you aren't sure, stay with what the name itself tells you.")
    parts.append(
        "Every haiku:\n"
        "- has three lines of exactly 5, 7 and 5 syllables. Count each line twice\n"
        "- names at least one real object that belongs to this subject and to no other\n"
        "- reads like something a person would say. Whole phrases, not a string of pretty nouns\n"
        "- uses short everyday words\n"
        "- never uses these: " + ", ".join(sorted(w for w in WORN_OUT if not w.endswith(("s", "ly", "ing", "er")))) + "\n"
        "- never uses these, because people count them differently: " + ", ".join(sorted(AMBIGUOUS_WORDS)[:30])
    )
    parts.append(
        "Good ones, for other subjects. Learn the manner, don't reuse them:\n"
        "National Sock Day:\nOne sock in the wash\nIts partner left on Tuesday\nand has not written\n\n"
        "Birthday of the inventor of the zipper:\nHe closed all our coats\nMine is stuck at the belly\nHappy day, old friend"
    )
    if avoid:
        parts.append("Don't open like these recent ones: " + "; ".join(avoid[:10]))
    if refused:
        parts.append("Your last ones were refused. Don't repeat the mistakes:\n" + "\n".join(refused[-6:]))
    parts.append(
        f"Write {BATCH} haikus that differ from each other. Put a line with only --- between them. "
        "No numbers, titles, hashtags or comments."
    )
    return "\n\n".join(parts)


def split(raw: str) -> list[str]:
    """The haikus in a reply, tidied up."""
    poems = []
    for block in re.split(r"(?m)^\s*-{3,}\s*$|\n\s*\n", raw):
        lines = [re.sub(r"^\s*(?:\d+[.)]\s*|[-*]\s+)|\s*\(\d+\)\s*$|[*_`\"]", "", ln).strip() for ln in block.splitlines()]
        lines = [ln for ln in lines if ln]
        if len(lines) == 3 and all(len(ln) < 60 for ln in lines):
            poems.append("\n".join(ln.rstrip(" ,;") for ln in lines))
    return poems


def choose(theme: str, background: str, poems: list[str]) -> str:
    listed = "\n\n".join(f"{i}.\n{p}" for i, p in enumerate(poems, 1))
    return (
        f"Subject: {theme}\n" + (f"Facts: {background}\n" if background else "") +
        f"Mood: {mood(theme)}\n\n{listed}\n\n"
        "You are a strict poetry editor. First drop every haiku that could hurt or mock anyone, leans on a stereotype, "
        "touches politics or religion, or says something about the subject that may be false. From the rest pick the "
        "one that makes the most sense when read aloud, says something true and particular about this subject, and "
        "has the best last line. Answer with its number only. Answer 0 if none is fit to publish."
    )
