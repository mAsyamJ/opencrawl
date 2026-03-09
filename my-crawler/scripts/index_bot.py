#!/usr/bin/env python3
"""Auto-scrape bot: runs opencrawl index periodically, skipping URLs already in the index.

By default uses limit 1000 and does NOT re-scrape same URLs (skip_existing).
Run once or in a loop with configurable interval.

Usage:
    uv run python scripts/index_bot.py              # Run once
    uv run python scripts/index_bot.py --loop      # Run every N hours (default 6)
    OPENCRAWL_BOT_INTERVAL_HOURS=12 uv run python scripts/index_bot.py --loop

Environment:
    OPENCRAWL_BOT_INTERVAL_HOURS  Hours between runs when --loop (default 6)
    OPENCRAWL_BOT_LIMIT           Max issues per run (default 1000)
    OPENCRAWL_BOT_SCRAPE_ALL      1 to scrape all (re-fetch existing); 0 to skip existing (default)
    OPENCRAWL_BOT_OUT             Storage dir (default ./storage)
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def run_index(
    *,
    wave: str = "stellar",
    limit: int = 1000,
    scrape_all: bool = False,
    out: Path | None = None,
) -> int:
    """Run opencrawl index via subprocess. Returns exit code."""
    out = out or Path("./storage")
    project_root = Path(__file__).resolve().parent.parent
    cmd = [
        "uv",
        "run",
        "opencrawl",
        "index",
        "--wave",
        wave,
        "--refresh",
        "--limit",
        str(limit),
        "--out",
        str(out.resolve()),
    ]
    if scrape_all:
        cmd.append("--scrape-all")
    # Without --scrape-all: skip URLs already in index (don't re-scrape same URL)

    proc = subprocess.run(cmd, cwd=project_root)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Auto-scrape bot: run opencrawl index periodically, skipping existing URLs",
    )
    parser.add_argument("--loop", action="store_true", help="Run repeatedly at interval")
    parser.add_argument("--wave", default="stellar", help="Wave name")
    parser.add_argument("--limit", type=int, default=None, help="Max issues per run (default: env or 1000)")
    parser.add_argument("--scrape-all", action="store_true", help="Re-scrape all URLs (default: skip existing)")
    parser.add_argument("--out", default=None, help="Storage directory (default: ./storage)")
    parser.add_argument("--interval-hours", type=float, default=None, help="Hours between runs when --loop")
    args = parser.parse_args()

    limit = args.limit or _env_int("OPENCRAWL_BOT_LIMIT", 1000)
    scrape_all = args.scrape_all or (os.environ.get("OPENCRAWL_BOT_SCRAPE_ALL", "").lower() in ("1", "true", "yes"))
    out = Path(args.out) if args.out else Path(os.environ.get("OPENCRAWL_BOT_OUT", "./storage"))
    interval_sec = (
        args.interval_hours * 3600
        if args.interval_hours is not None
        else _env_int("OPENCRAWL_BOT_INTERVAL_HOURS", 6) * 3600
    )
    if interval_sec < 3600:
        interval_sec = 3600  # min 1 hour

    if args.loop:
        print(f"Index bot: loop mode, interval={interval_sec / 3600:.1f}h, limit={limit}, scrape_all={scrape_all}")
        run = 0
        while True:
            run += 1
            print(f"\n--- Run {run} ---")
            rc = run_index(wave=args.wave, limit=limit, scrape_all=scrape_all, out=out)
            if rc != 0:
                print(f"Run failed (exit {rc})")
            print(f"Next run in {interval_sec / 3600:.1f} hours...")
            time.sleep(interval_sec)
    else:
        return run_index(wave=args.wave, limit=limit, scrape_all=scrape_all, out=out)


if __name__ == "__main__":
    sys.exit(main())
