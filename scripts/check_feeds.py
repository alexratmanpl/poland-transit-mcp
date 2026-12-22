"""Says whether the city-data workflow may attach a new city file, by the state of its timetables.

  python scripts/check_feeds.py data/cities/krakow.sqlite [--published]

A timetable is bad when its feed is not ok (missing, broken or skipped), holds no runs or has already ended. The exit
code is 1:
- without --published: when any timetable is bad. A city's first published file must be complete: a server never
  replaces a file it has, so a first file without a timetable would stay on users' machines;
- with --published (the city has a published file, and the build compared the new one with it): only when no timetable
  is usable. The build has already refused a file that lost a timetable which is still valid in the published one
  (build/safeguard.py). What is left is a feed that is dead in both, and that must not keep the city's other timetables
  from being refreshed. To refresh them sooner, take the dead feed out of config.py.

Every bad timetable is printed either way. The workflow runs this again without --published once the file is handed
to the upload job, so a job with a bad timetable still ends red.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from poland_transit_mcp.build.safeguard import expiry_warnings, read_feeds


def verdict(feeds: list[dict] | None, published: bool, today: date | None = None) -> tuple[bool, list[str]]:
    """(may the file be attached, one line per bad timetable)."""
    if not feeds:  # unreadable, or no feed at all: every city of the workflow has a timetable
        return False, ["the city file has no readable record of its timetables"]
    feeds = [{**f, "status": "without any runs"} if f.get("status") == "ok" and f.get("runs") == 0 else f for f in feeds]
    bad = expiry_warnings(feeds, today, days=-1)  # -1: only feeds that are not ok or have ended, not those ending soon
    return (len(bad) < len(feeds) if published else not bad), bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Exit 1 when a new city file must not be attached (see the module's text)")
    ap.add_argument("file", type=Path)
    ap.add_argument("--published", action="store_true", help="the city already has a published file")
    a = ap.parse_args(argv)
    ok, bad = verdict(read_feeds(a.file), a.published)
    for line in bad:
        # always on one line: a new line in it could start a workflow command of its own
        print(f"::{'warning' if ok else 'error'}::{a.file.stem}: {' '.join(line.split())}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
