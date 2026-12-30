"""
Remove secrets from text before it is saved or logged.

state/ is committed to a public repo, and error messages can contain
credentials. The Telegram API, for example, puts the bot token in the web
address, and `requests` puts the web address in its error text.

Two nets, because either one alone can miss something:
  1. The exact value of every credential in the environment.
  2. Patterns for the common kinds of token, and email addresses.
"""
from __future__ import annotations

import os
import re
from urllib.parse import quote

MASK = "[removed]"

_SECRET_NAME = re.compile(r"TOKEN|KEY|SECRET|PASSWORD|WEBHOOK", re.I)
_MIN_LENGTH = 8  # Shorter values could match ordinary words

_PATTERNS = [
    re.compile(r"(?<=bot)\d{6,}:[A-Za-z0-9_-]{20,}"),                  # Telegram, in an address
    re.compile(r"\b\d{8,}:[A-Za-z0-9_-]{30,}"),                        # Telegram, on its own
    re.compile(r"(?<=api/webhooks/)\d+/[A-Za-z0-9_-]+"),               # Discord webhook
    re.compile(r"\b(?:gsk_|hf_|gh[pousr]_|github_pat_|sk-|AIza)[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?<=Bearer )[A-Za-z0-9._~+/=-]{12,}", re.I),
    re.compile(r"(?<=[?&])(?:access_token|api_key|key|token)=[^&\s\"']+", re.I),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),                           # Email address
]


def redact(text: str) -> str:
    """Return text with every known secret replaced by [removed]."""
    text = str(text)
    values = {
        v.strip() for k, v in os.environ.items()
        if _SECRET_NAME.search(k) and len(v.strip()) >= _MIN_LENGTH
    }
    for value in sorted(values, key=len, reverse=True):
        text = text.replace(value, MASK).replace(quote(value, safe=""), MASK)
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    return text


def redact_all(data):
    """Apply redact() to every string inside lists, tuples and dicts."""
    if isinstance(data, str):
        return redact(data)
    if isinstance(data, dict):
        return {k: redact_all(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [redact_all(v) for v in data]
    return data
