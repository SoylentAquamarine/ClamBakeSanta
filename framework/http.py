"""
requests.post, with patience.

If a service says clearly that it did NOT take the post (too busy, or down for
a moment), wait and try again. If the connection breaks half way we can't know,
so that is left to the caller: trying again could post twice.
"""
from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger(__name__)

_NOT_TAKEN = (429, 503)
_TRIES = 3
_LONGEST_WAIT = 90


def post(url: str, **kwargs) -> requests.Response:
    for attempt in range(1, _TRIES + 1):
        resp = requests.post(url, **kwargs)
        if resp.status_code not in _NOT_TAKEN or attempt == _TRIES:
            return resp
        asked = resp.headers.get("Retry-After", "")
        wait = int(asked) + 1 if asked.isdigit() else 15 * attempt
        if wait > _LONGEST_WAIT:
            return resp  # Too long. A later run will pick it up
        log.info("Service is busy (%d). Trying again in %d seconds", resp.status_code, wait)
        time.sleep(wait)
    return resp
