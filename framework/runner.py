"""
Main execution loop — the only place that wires all four layers together.

Pipeline
--------
  make :  Source -> Engine -> check the count -> save
  post :  for each outlet: send what the ledger doesn't have, mark it, save
  check:  a separate job, scripts/check_day.py

It is safe to run several times a day. Each run only does what is missing.

The runner contains ZERO business logic.  It knows:
  - how to load plugins
  - how to call each layer in the right order
  - how to validate the hand-off between layers
  - how to record the outcome in state

Everything else lives in plugins.

Haiku caching
-------------
After the engine runs, today's haikus are saved to state/haiku_cache.json.
On any subsequent run for the same date (re-runs, --force, adapter tests)
the engine is skipped and the cached haikus are used instead.
This ensures every adapter always uses the same poems for a given day.
Use --regenerate (run.py) to force fresh AI generation and overwrite the cache.

Schema validation
-----------------
validate_event()  is called right after the source produces an Event.
validate_result() is called right after the engine produces a Result,
                  and again as a guard immediately before each adapter runs.
A ValidationError from either check is treated as a hard failure — the run
stops rather than posting corrupt or incomplete content to any platform.
"""
from __future__ import annotations
import importlib
import json
import logging
import os
import pathlib
import subprocess
from datetime import datetime, timezone

from .registry import get_plugin
from .state.json_store import JsonStateStore
from .models import Event, Result
from .haiku_log import append_haikus
from .ledger import WHOLE_DAY, Ledger
from .validation import validate_event, validate_result, ValidationError
from . import run_log
from .redact import redact

log = logging.getLogger(__name__)

# Default plugin modules to import on startup.
# Adding a new plugin = add its module path here (or in config.yml plugin_modules).
DEFAULT_PLUGIN_MODULES = [
    "plugins.sources.daily_holidays",
    "plugins.engines.clambakesanta",
    "plugins.adapters.github_pages",
    "plugins.adapters.discord",
    "plugins.adapters.mastodon_adapter",
]


def _load_plugins(config: dict) -> None:
    """
    Import all plugin modules so their @register decorators fire.
    Safe to call multiple times — importlib caches modules.
    """
    modules = config.get("plugin_modules", DEFAULT_PLUGIN_MODULES)
    for module_path in modules:
        try:
            importlib.import_module(module_path)
            log.debug("Loaded plugin: %s", module_path)
        except ImportError as exc:
            log.warning("Could not load plugin module '%s': %s", module_path, exc)


def _cache_path(config: dict) -> pathlib.Path:
    state_dir = pathlib.Path(config.get("state_dir", "state"))
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / "haiku_cache.json"


def _load_cache(config: dict, date_str: str) -> dict | None:
    """Return cached haiku data for date_str, or None if not available."""
    path = _cache_path(config)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("date") == date_str:
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return None


def _save_cache(config: dict, result: Result) -> None:
    """Persist today's haiku result to cache file."""
    path = _cache_path(config)
    data = {
        "date":    result.event.date_str,
        "haikus":  result.metadata.get("haikus", []),
        "themes":  result.metadata.get("themes", []),
        "content": result.content,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Haiku cache saved → %s", path)


def _result_from_cache(event: Event, engine_id: str, cache: dict) -> Result:
    """Reconstruct a Result object from cached data."""
    return Result(
        event=event,
        engine_id=engine_id,
        content=cache.get("content", ""),
        metadata={
            "haikus": cache.get("haikus", []),
            "themes": cache.get("themes", []),
            "date":   cache.get("date", event.date_str),
        },
    )


def _produce(config: dict) -> Event:
    """Ask the source what today is about."""
    event = get_plugin("sources", config["source"])(config).produce()
    try:
        validate_event(event)
    except ValidationError as exc:
        raise RuntimeError(str(exc)) from exc
    return event


def _checkpoint(message: str) -> None:
    """
    Save to GitHub now, if this is the real daily run (CBS_SAVE=1).

    If it can't be saved the run stops here. Posting on without a record is how
    things get posted twice.
    """
    if os.environ.get("CBS_SAVE") == "1":
        subprocess.run(["bash", "scripts/save_state.sh", message, "docs", "state"], check=True)


# ── Step 1 ────────────────────────────────────────────────────────────────────

def make(config: dict, event: Event, regenerate: bool = False) -> Result | None:
    """
    Today's haikus: the ones already written, or new ones. Posts nothing.

    Returns None if no haiku was good enough. Nothing is marked as done then,
    so the next run tries again.
    """
    cache = None if regenerate else _load_cache(config, event.date_str)
    if cache and cache.get("haikus"):
        log.info("Today's %d haiku(s) are already written", len(cache["haikus"]))
        return _result_from_cache(event, config["engine"], cache)

    result = get_plugin("engines", config["engine"])(config).process(event)
    haikus = result.metadata.get("haikus", [])
    good = [h for h in haikus if h.get("valid_syllables", True)]
    if len(good) < len(haikus):
        log.warning("Left out %d haiku(s) with the wrong count", len(haikus) - len(good))
        result.metadata["haikus"] = good
        result = Result(event=event, engine_id=result.engine_id,
                        content="\n\n".join(h["haiku"] for h in good), metadata=result.metadata)
    if not good:
        log.error("No haiku was good enough. The next run will try again.")
        return None
    try:
        validate_result(result)
    except ValidationError as exc:
        raise RuntimeError(str(exc)) from exc
    _save_cache(config, result)
    append_haikus(config, event.date_str, good)
    return result


# ── Step 2 ────────────────────────────────────────────────────────────────────

def post(config: dict, result: Result, force: bool = False) -> tuple[list[str], list[tuple[str, str]]]:
    """
    Send what hasn't been sent. Returns (outlets that worked, outlets that failed).

    Each haiku is marked the moment it is out, and the record is saved to
    GitHub after every outlet.
    """
    date_str = result.event.date_str
    haikus = result.metadata.get("haikus", [])
    ledger = Ledger(config, date_str)
    ok: list[str] = []
    failed: list[tuple[str, str]] = []

    for name in config.get("adapters", []):
        try:
            adapter = get_plugin("adapters", name)(config)
        except Exception as exc:
            failed.append((name, redact(exc)))
            log.error("Outlet '%s' could not be loaded: %s", name, redact(exc))
            continue
        adapter.name, adapter.ledger = name, ledger

        todo = haikus
        if not force:
            if adapter.per_haiku:
                todo = [h for h in haikus if not ledger.is_sent(name, h.get("tag", ""))]
                if not todo:
                    continue
            elif ledger.is_sent(name):
                continue
            if ledger.given_up(name):
                log.warning("Outlet '%s' has failed too often today. Leaving it", name)
                continue

        part = Result(event=result.event, engine_id=result.engine_id, content=result.content,
                      metadata={**result.metadata, "haikus": todo})
        try:
            if adapter.publish(part):
                for item in ([h.get("tag", "") for h in todo] if adapter.per_haiku else [WHOLE_DAY]):
                    if not ledger.is_sent(name, item):
                        ledger.mark(name, item)
                ledger.switched_off(name, False)
                ok.append(name)
                log.info("Outlet '%s': sent", name)
            else:
                ledger.switched_off(name, True)
                log.info("Outlet '%s': no login, skipped", name)
        except Exception as exc:
            error = redact(exc)  # Can contain a token, and state/ is public
            failed.append((name, error))
            ledger.failed(name)
            log.error("Outlet '%s' FAILED: %s", name, error)
        if name != "github_pages":  # Harmless to repeat, and saved at the end anyway
            _checkpoint(f"🦪 {date_str}: {name}")
    return ok, failed


# ── Both ──────────────────────────────────────────────────────────────────────

def run(config: dict, force: bool = False, regenerate: bool = False) -> dict:
    """
    Make today's haikus if they aren't there yet, then send what isn't sent.

    Safe to run as often as you like. When everything is out it does nothing.
    Step 3, checking, is a job of its own: scripts/check_day.py.

    force      : send again even if it was sent. For tests
    regenerate : write new haikus even if today's exist
    """
    _load_plugins(config)
    event = _produce(config)
    themes = event.payload.get("themes", [])
    log.info("Run starting | date=%s themes=%s", event.date_str, themes)

    was_made = bool((_load_cache(config, event.date_str) or {}).get("haikus"))
    result = make(config, event, regenerate)
    if result is None:
        _checkpoint(f"🦪 {event.date_str}: no haiku was good enough yet")
        return {"date": event.date_str, "engine": config["engine"], "skipped": False, "made": False,
                "adapters_ok": [], "adapters_failed": []}
    if not was_made:
        _checkpoint(f"🦪 {event.date_str}: haikus written")

    ok, failed = post(config, result, force)
    summary = {"date": event.date_str, "engine": config["engine"], "made": True, "adapters_ok": ok,
               "adapters_failed": failed, "skipped": not ok and not failed and was_made}

    if ok or failed:
        JsonStateStore(config.get("state_dir", "state")).record_run(result)
        run_log.append(config, {
            "timestamp":       datetime.now(timezone.utc).isoformat(),
            "date":            event.date_str,
            "themes_found":    themes,
            "haikus_posted":   [{"theme": r.get("theme"), "tag": r.get("tag"),
                                 "valid_syllables": r.get("valid_syllables", True),
                                 "counts": r.get("syllable_counts", [])} for r in result.metadata.get("haikus", [])],
            "writers_block":   [] if was_made else result.metadata.get("writers_block", []),
            "adapters_ok":     ok,
            "adapters_failed": failed,
            "skipped":         False,
        })
        _checkpoint(f"🦪 {event.date_str}: run finished")
    log.info("Run complete | date=%s sent=%s failed=%s", event.date_str, ok, [n for n, _ in failed])
    return summary
