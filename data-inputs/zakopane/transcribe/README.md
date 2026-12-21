# Zakopane city buses: transcription of the town's timetables

The input of `scripts/zakopane_gtfs.py`, which turns it into the GTFS feed `Z` of the `zakopane` data set.

- **Source:** the timetables of Zakopane's town bus lines 10–18 on
  <https://www.zakopane.pl/komunikacjamiejska/rozklady-jazdy> (Gmina Miasto Zakopane). The lines are run by the
  town's municipal company, TESKO. The town publishes them only as PDFs whose pages are images, with no text layer;
  the PDFs were created on 2026-09-29.
- **What is here:** one JSON file per timetable page (16 pages), in two folders, `A` and `B`. They are two
  independent readings of the same pages, compared cell by cell. The two copies kept here are identical, and
  `scripts/zakopane_gtfs.py` refuses to run if their timetable blocks differ.
- **What is not here:** only the town's lines 10–18. No county lines, no private minibuses.
- **File shape:** `line`, `page`, `legend` (the page's footnotes, as printed), and `blocks`, each with `stops`
  (`name`, as printed) and `trips` (`times`, one per stop, as printed, and `mark`, the footnote marks of the trip).
  Printed misprints are kept as printed; the script leaves them out (see `docs/CHECKS.md`).
- **Credit:** Gmina Miasto Zakopane. The town's page states no re-use conditions (its footer reads "all rights
  reserved"). See `DATA-LICENSE.md` and `SOURCES.md`.

The `city-data` workflow copies both folders to `data/raw/zakopane/transcribe/`, where the script reads them. To do
the same by hand:

```
uv run poland-transit-mcp build zakopane --download   # map, walking graph and places: the script places stops with them
mkdir -p data/raw/zakopane/transcribe && cp -R data-inputs/zakopane/transcribe/A data-inputs/zakopane/transcribe/B data/raw/zakopane/transcribe/
uv run python scripts/zakopane_gtfs.py
uv run poland-transit-mcp build zakopane              # now with the timetable
```

This folder is not part of the Python package (wheel or sdist).
