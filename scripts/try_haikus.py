#!/usr/bin/env python3
"""
Try the haiku writer. Posts nothing and saves nothing.

    python scripts/try_haikus.py "12-05:National Sock Day" "12-29:Birthday Pablo Casals"
"""
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml

from plugins.engines.clambakesanta import ClamBakeSantaEngine, WritersBlock


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="   %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    config = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
    engine = ClamBakeSantaEngine(config)
    for arg in sys.argv[1:]:
        mm_dd, theme = arg.split(":", 1)
        try:
            text, counts = engine._generate(theme, engine._recent_openers(), mm_dd)
            print(f"\nRESULT {theme}\n{text}\n", flush=True)
        except WritersBlock as wb:
            print(f"\nRESULT {theme}\n(nothing good enough in {len(wb.attempts)} tries)\n", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
