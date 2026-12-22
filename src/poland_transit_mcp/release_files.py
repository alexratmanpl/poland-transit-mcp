"""City files from the data release: what a downloaded file must be before it is used, and which file on disk a server
may fetch again.

A file that the release published says so in its `meta` table (`channel`, written by the build). Only such a file is
ever replaced by a server, only when a timetable in it has ended, and only by a file in which that one is current again
and none got worse. A file that a user built has no `channel`: the server leaves it alone."""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

from .build.safeguard import day, worse_feeds
from .shared_db import connect_read_only

CHANNEL = "data-latest"
FORMATS = ("1",)  # the schema_version values this version reads
MAX_UNPACKED = 1 << 30  # the largest published file unpacks to about 130 MB


def read_meta(path: Path) -> dict | None:
    """What a city file says about itself (city, schema_version, channel, feeds), or None when it cannot be read."""
    try:
        con = connect_read_only(path)
        try:
            meta = dict(con.execute("SELECT key, value FROM meta WHERE key IN ('city', 'schema_version', 'channel', 'feeds')"))
        finally:
            con.close()
        meta["feeds"] = json.loads(meta["feeds"])
    except (sqlite3.Error, OSError, KeyError, TypeError, ValueError):
        return None
    feeds = meta["feeds"]
    return meta if isinstance(feeds, list) and all(isinstance(f, dict) and isinstance(f.get("key"), str) for f in feeds) else None


def ended(feeds: list[dict], today: date) -> list[dict]:
    """The timetables that were usable and have ended."""
    return [f for f in feeds if f.get("status") == "ok" and (d := day(f.get("end_date"))) and d < today]


def current(feeds: list[dict], today: date) -> int:
    """How many timetables are usable and have not ended."""
    return sum(f.get("status") == "ok" for f in feeds) - len(ended(feeds, today))


def unusable(city: str, new: Path) -> str | None:
    """Why a downloaded file cannot be the city's file, or None."""
    meta = read_meta(new)
    if meta is None:
        return "it is not a readable city file"
    if meta.get("city") != city:
        return "it is another city's file"
    if meta.get("schema_version") not in FORMATS:
        return "its format is not one this version reads: upgrade poland-transit-mcp"
    return None


def no_better(new: Path, old: Path, today: date) -> str | None:
    """Why a usable downloaded file must not replace the one in use, or None."""
    feeds, before = read_meta(new)["feeds"], read_meta(old)["feeds"]
    if worse_feeds(before, feeds, today):
        return "it lost a timetable that the file in use still has"
    # an ended one is current again, or there are more of them. Not the number alone: a feed that the project no longer
    # publishes must not stop the renewal of the others
    over = {f["key"] for f in ended(before, today)}
    if not current([f for f in feeds if f["key"] in over], today) and current(feeds, today) <= current(before, today):
        return "it has no newer timetable"
    return None
