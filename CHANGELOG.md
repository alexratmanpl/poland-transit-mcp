# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow [Semantic Versioning](https://semver.org/).

## 0.5.8 - 2026-12-22

### Security
- **`--http` refuses a request over 64 kB.** The limit was the MCP SDK's 4 MB; the largest valid call is under 50 kB.
- **SECURITY.md says where a default install takes city files from.** With the `data-latest` release published, the server downloads a missing city file it is asked for from that release over https. The file is not checked against a checksum or signature, and anyone with write access to the repository can replace it. The text says how to take no file from the release: pass `--no-download` and use files you built.

### Fixed
- **A download that is not the city's file is not saved.** An empty or wrong answer was stored as the city file, and the next start skipped the city. A download must now be a readable city file of the id asked for, in a format this version reads, and at most 1 GiB unpacked.
- **A start never replaces a file that you built.** When a city's file was missing and your build of it ended while the server downloaded it, the download replaced the build.
- **A city file under another city's name is refused.** Its answers carried one city's id and another's data. A malformed record of timetables now skips that city instead of ending the server.
- **A place name that matched badly says so more often.** A match between 5 and 10 km from the centre is questioned when a nearer place matched too, and a name that matched only inside a word ("Molo" in "Samolot") is said to have. Names in the note are quoted and cut to 80 characters.
- **A malformed timetable tells the client to rebuild or download the file.** It was told to try other arguments.
- **Pedestrian streets are found by name.** The build left every named `highway=pedestrian` street out of a city's places, as it does with park paths, so the main streets of old towns were missing: "Długa" in Gdańsk meant a street 6 km away, "Szeroka" in Toruń one almost 10 km away, and Długi Targ was not there. They are places now. Squares that are mapped only as areas are still left out. City files have to be rebuilt.
- **A refused timetable leaves nothing behind.** When the build refused a feed part of the way through (a line over 4 MB, for example), the stops, routes and calendar that it had already read stayed in the city file: the undo needs SQLite's journal, and the build had turned it off. The journal is now kept in memory.
- **A city that is not published no longer stops the downloads after it.** The first 404 ended the download, so with `--cities all`, `poland` (sorted before `poznan`, and never published) kept `poznan`, `torun`, `warszawa`, `wroclaw` and `zakopane` from being fetched. A 404 now skips only that city: it is logged, the others are fetched, and a last line says which cities were saved and which were not found. Any other failure stops the download as before. `download` exits 1 when a city named on its command line did not arrive. With no list it asks for every built-in city, and exits 1 when any of them but the national layer `poland`, which is not published, did not arrive.

### Added
- **A downloaded city file is renewed when its timetable has ended.** At start, the server asks the `data-latest` release for a newer file, and uses it only when that timetable is current again and none got worse. A file that you built is never replaced, and `--no-download` turns this off. A start waits at most 5 seconds; a slower download goes on in the background for the next start (not on Windows). Whatever fails, the server starts with the file it has and names the command to run.
- **The Zakopane transcription is in the repository.** The input of `scripts/zakopane_gtfs.py`, two readings of the 16 timetable pages of the town's lines 10–18 (one JSON file per page, folders `A` and `B`), is in `data-inputs/zakopane/transcribe/`, with a README on its source: the timetables the town publishes as image PDFs on zakopane.pl, credited to Gmina Miasto Zakopane. The folder is left out of the sdist (the wheel holds only the package).

### Build
- **The city files are rebuilt on Mondays and Thursdays** and attached to the `data-latest` release. A scheduled run in which a build or the upload did not succeed opens an issue, or adds a comment to the issue that an earlier run opened.
- **A release builds the server with locked tools and without the shared cache.** `uv build` took the newest `hatchling` of the day, and the jobs restored the Actions cache, which other workflows on `main` can write. The build backend now comes from `uv.lock` with its hashes, uv is a fixed version, no job of `release.yml` uses the cache, and the upload takes exactly the package that the `server` job made.
- **A release cannot go out with part of the engine.** One cancelled macOS or Windows job did not stop the upload, and later releases then skipped the engine, as PyPI already had its version. When the engine is built, every one of its jobs must have succeeded, and five wheels and the source must be there.
- **A published city file is replaced only by a whole one.** The `city-data` upload used `gh release upload --clobber`, which deletes the published file before it sends the new one, so an interrupted run could leave a city with no file. The new files are now uploaded under temporary names and compared with GitHub's own SHA-256 of them, and only then take the old ones' places. A run that stops half way is finished by the next one that publishes, before anything else, and until then the builds compare with the file that is waiting. The tests stop the script at every call to `gh`.
- **The `city-data` build jobs cannot use the Actions cache** (`cache-mode: none`). They run third-party tools on third-party data with a read-only token, but could still write the cache that a release build restores.
- **City files built for the release are marked.** `build --channel NAME` writes the release's name into the file (`channel` in its `meta` table), and the `city-data` workflow passes `data-latest`. A file you build yourself has no mark, so a server can tell the two apart. Servers up to 0.5.7 ignore it.
- **The build no longer says it used an old map when it used the second source.** When the first source of the OSM extract did not answer and the second did, the log ended with "this build used the previous file, if any". It now names the source it used.
- **A rebuild does not replace a valid timetable with one that has ended.** The build compared a feed's status and its number of runs with the current file's, not its last day, so a feed whose server went back to an old timetable replaced a good one. It is now refused like a missing feed (exit code 3).
- **A city file with a missing or ended timetable is caught before it is published.** The `city-data` check looked for transit only in a file that has a timetable, and asked for the timetable's first valid day, so a file whose feed failed to download, or whose timetable had ended, passed. A new step (`scripts/check_feeds.py`) stops a city's first file when any timetable is missing, broken, without runs or ended, and a later one when none is usable. A later file that lost a timetable which is still valid in the published one is refused by the build before that; when it has ended there too, the file is attached if another timetable is usable, and its job ends red.
- **A manual `city-data` run can be a rehearsal.** It attaches files only when it runs on `main` with its new "publish" input ticked (off by default). Without it the run builds and checks every city, checks and hashes the artifacts and lists them in the job summary. The release must exist, and can be empty.
- **The `city-data` upload script has tests:** they run the script as the workflow has it, with a stand-in for `gh`.
- **Each published city file has its SHA-256 beside it.** The `city-data` upload attaches `<city>.sqlite.gz.sha256` (a `sha256sum` line) with each `<city>.sqlite.gz`, in the same upload, and once the upload has returned writes the city, hash and size of each file with the commit and the run to the job summary. The hashes are written outside the artifact folders, so the check of what the artifacts hold is unchanged. Clients ask only for `<city>.sqlite.gz` and do not read the hash.
- **DECISIONS.md says what `data-latest` holds** (section "Published city files"): files of format 1 (`schema_version` "1") that 0.5.x servers read. A build they cannot read gets a new tag, and a channel is retired by removing its assets. The `city-data` workflow's header points there.
- **The `city-data` upload attaches only the listed cities' files.** It merged every `city-*` artifact into one folder and attached any file ending in `.sqlite.gz`. The artifacts are no longer merged: only `<city>.sqlite.gz` from the folder of the artifact `city-<city>`, for a city of a list kept equal to the build matrix, is attached. Any other entry (an extra or hidden file, another name, a link, an artifact of another name), and an empty `<city>.sqlite.gz`, stops the upload before anything is attached. A city whose build failed keeps its published file, and when two or more cities built, their files are attached. When only one city built, nothing is attached and the job fails with an error saying why: the download action unpacks a lone artifact without its folder, and the upload refuses that layout.
- **The `city-data` build no longer skips the comparison with the published file on an error.** The download of the published file hid any failure, so a network or permission error looked like "nothing published yet" and the build was not compared with that file. The step now reads the release's asset names first: a release without the city's file passes as before (the first run), and any other failure, reading the release or downloading a listed file, fails the step.
- **The `city-data` workflow builds Warszawa, and Zakopane with its timetable.** Warszawa (mkuran.pl's conversion of ZTM Warszawa's data, published with ZTM's conditions as DATA-LICENSE.md states them) is in the build matrix. Zakopane was built with map and walking only; a step for Zakopane now runs a first build for the street geometry, OSM stops and places, then `scripts/zakopane_gtfs.py` on the transcription, before the published file is downloaded, so the build that follows imports the timetable and is compared with the published file as every city's is.
- **The engine's wheels are built only when its version is new.** `release.yml` built the engine for every platform on every run, so a server-only release waited on the scarce macOS runners for wheels PyPI already had. A first job, `engine`, reads the engine's version from `engine/pyproject.toml` (the version maturin publishes; it fails when `engine/Cargo.toml` has another) and asks PyPI for it, reading only the HTTP status: on 404 the engine is built, on 200 its jobs are skipped, and on anything else (PyPI unreachable, an error) it is built, to be safe. A pull request that changes `engine/` or `release.yml` still builds it, and the new "engine" input of a manual run forces it. When the engine was not built, `check` runs the test suite with the Linux wheel PyPI has for that version, and `publish` runs with the engine's jobs skipped, never after a failed job.

## 0.5.7 - 2026-11-23

### Fixed
- **"Rynek" in Kraków is Rynek Główny.** A place named the query followed by "Główny" now counts as an exact match of the query (the main one of that name), as the city's own name before a stop's name already does not count. 0.5.6 matched the square of Skawina (a landmark named just "Rynek", with Wikipedia), 13.5 km from Kraków Główny, with a note naming a nearer place; now Rynek Główny, 1.1 km, with no note. Only the masculine form: "Główna" is also a street, and with it "Warszawa" in Warszawa matched Warszawa Główna instead of Warszawa Centralna. Of 31 names (30 common words and the city's own) resolved without a point in each of the nine weekly city files, four answers changed, all for "Dworzec": Toruń's bus station (1.8 km from the centre) → the stop Dworzec Główny (0.1 km); Wrocław's bus station → the stop Dworzec Główny (both 0.2 km); in Gdańsk the landmark "Dworzec PKP Gdańsk Główny" → the stop Dworzec Główny beside it. Katowice "Rondo", "Rynek" and "Teatr" still give Katowice Rondo, Katowice Rynek and Teatr Bez Sceny.
- **A feed made locally has a date.** Zakopane's timetable is a folder written by `scripts/zakopane_gtfs.py`, not a download, so it had no publication date, no Last-Modified and no zip file dates: every answer gave `as_of: {"gtfs_Z": "unknown"}`, and `detail: "full"` only its validity dates. Such a feed is now dated by its newest file, in Polish time, like a zip's file dates, so the short and the full `as_of` give that date. For Zakopane that is when `zakopane_gtfs.py` last wrote the folder (2026-11-18 for the weekly build, which runs it just before building), not when the town published its PDFs. City files get this when they are next built. The full answer's label for a date from files is now "newest file date in the feed" (was "file dates in the zip").
- **`scripts/compare_engines.py` runs on a national layer.** With `--cities poland` it stopped with an IndexError (it chose points from stops on a walking graph, and the national layer has none). On a national layer it now compares `plan_stations` between stations served on the date, with random minutes at each end, and prints how many answers hold an itinerary; a city without timetables is skipped with a line. On the weekly national layer, 100 calls: identical answers 100/100 (52 with an itinerary; the rest found no connection within 2 changes), p50/p95 Python 25/106 ms, Rust 2/24 ms (4.3x faster in total).

### Changed
- **Zakopane's name and notes describe this project's transcription, not a file.** The name was "Zakopane (map and walking only)", and a note said the county lines and the private minibuses (e.g. to Morskie Oko) "are not included"; a file built with the transcription has timetables, and a builder may add trips. The name is now "Zakopane" (`list_cities`' features say what a file holds), and the note says the transcription covers the town's lines 10–18, not the county lines or the minibuses. Both are stored in a city file when it is built, so they show after the next build.

### Build
- **The macOS x86_64 wheel is built on an Intel runner.** It was cross-built on Apple Silicon (`macos-15`), and on 2026-11-23 that job went three times without a runner (GitHub: capacity constraints on macOS arm64). It now runs on `macos-15-intel`, which GitHub supports until August 2027; the arm64 wheel stays on `macos-15`.

## 0.5.6 - 2026-11-23

### Security
- **A file beside a city file no longer changes what is read.** A `<city>.sqlite-wal` file planted next to a city file overrode its content (a security audit renamed a city this way), also when the city file itself was not in WAL mode, and opening a file in WAL mode created a `-shm` file in the data directory. City files are now opened `immutable`: SQLite reads the file alone, never a `-wal` or `-journal` file beside it, and writes nothing next to it. A city file in WAL mode is refused with a readable error (its newest data may sit in the `-wal` file) and skipped at start-up like a damaged file; the build never writes one, as it writes a new file without a journal and renames it into place.
- **A timetable with a stop number far out is refused.** The timetable keeps its stops in a list indexed by stop number, so one stop numbered 150 million in a city file allocated a list that long and got the process killed (`2**62` gave a MemoryError), and a negative number was stored from the end of the list. A stop number below 0, or at least twice the number of stops plus 1000, now fails with the usual "timetable is malformed … rebuild or re-download" error, as do a stop pattern or foot transfer naming a stop the file does not have. The ten cities built so far stay well inside it: their largest stop number equals their stop count, and 1.12 times it in the national layer.
- **`scripts/zakopane_gtfs.py` opens the city file with the shared read-only helper.** It built the SQLite address from the path as it is, so a `?` or `#` in the data directory's path cut the file name short and dropped `mode=ro`, as the server did before 0.5.4.
- **Every GitHub Action is pinned to a commit.** `actions/checkout`, `astral-sh/setup-uv` and the artifact actions of `release.yml` were still pinned by tag, which their owners can move to other code; each `uses:` now names a full commit SHA, with its version in a comment, in the same major version as before. `.github/dependabot.yml` proposes updates to the pins weekly.

### Fixed
- **A bare place name no longer lands in another town.** A name in `plan_trip`, `walk_route` or `stops_near` took the best-scored place of the whole file, where an exact name scored the same 20 km out as in the centre: "Rondo" in Katowice was a road named just "Rondo" near Kobiór, 23 km south, not the stop "Katowice Rondo", and a trip asked for 16:50 arrived at 18:54 (a 66-minute ride after an hour's wait) instead of a 16-minute walk. Among comparable matches the one nearer the city's centre now wins (its main station, or the middle of the file's box), and the city's own name before a stop's name is no part of it. When the match is over 10 km from the centre, or another place over 1 km away scored about the same, `note` says so in one line, with the other place's name. `find_places` without `near` ranks the same way. On the weekly files, Katowice "Rondo", "Rynek" and "Teatr" now give Katowice Rondo, Katowice Rynek and Teatr Bez Sceny (0.3–0.9 km from the station) instead of places 15–49 km out; "Ratusz" in Katowice and Kraków, and "Rynek" in Kraków, still match a town hall or square of another town in the area, now with a note that names a nearer place.
- **Walks go through station halls.** Indoor walkways (`highway=corridor`) were left out of the walking graph, so a walk from Katowice station's platforms to the city side went round by the next street west: from the station to Rondo Ziętka 1,712 m (21 min) instead of 1,265 m (16 min), and trips from the station first walked 755 m to a stop instead of 155 m to Katowice Dworzec. Corridors are now walked unless their access is private or no (140 in the Katowice file's area, 18 of them private). City files get this when they are next built. A corridor in a shopping centre is walked at any hour: OSM opening hours are not read.
- **`find_places` on a national layer reads the index of folded names**, as `resolve_stops` has since 0.5.4, instead of folding every stop's name per call: about 12 ms → 0.05 ms per call on the national layer (9,400 stops), with the same stations in the same order.

### Added
- **A regression test for idle connections** against a real uvicorn server (`tests/test_http_connections.py`): 110 sockets that never send a request must not turn a call away. `web.config` returns the uvicorn settings `--http` runs with. The first postmortem, [docs/postmortems/2026-11-19-idle-connections-503.md](docs/postmortems/2026-11-19-idle-connections-503.md), explains why 0.5.4 needed it.

### Changed
- **`plan_trip` and `plan_stations` state their order**: earliest arrival first; with `arrive_by`, latest departure first. Both searches, in both engines, already ranked options so (one ranking, in Python, after the search); only the descriptions are new.
- **One release workflow for both packages.** `engine-wheels.yml` is now `release.yml`: it also builds the server (`poland-transit-mcp`), publishes only from a release tag that matches the server's version, and uploads both packages with PyPI Trusted Publishing after a maintainer approves the `pypi` environment. Files PyPI already has for a version are skipped, so a release first uploaded by hand gets the engine's wheels added. docs/PUBLISHING.md describes the one-time setup (a trusted publisher per package) and the steps.

## 0.5.5 - 2026-11-19

### Changed
- **No cap on HTTP connections by default.** 0.5.4's default cap of 100 counted every open connection, also one that had not sent a request yet, so about 100 silent sockets turned every call away with 503: a cheaper flood than before. `--max-connections N` stays, opt-in, for a server behind a gateway. SECURITY.md has a new section on connection floods (one process only bounds them; a shared `--http` belongs behind a buffering proxy or gateway) and a note on model clients' token cost (the "code mode" pattern).

## 0.5.4 - 2026-11-19

### Security
- **DNS rebinding is stopped on every loopback address.** The MCP SDK checked the Host and Origin headers by itself only when the server was bound to exactly `127.0.0.1`, `localhost` or `::1`. Bound to another loopback address (`--host 127.0.0.2`, or `127.1`), it checked nothing, so a web page that pointed its own name at that address could call the tools. The check is now always set by the server: on for every loopback address, and explicitly off for any other address (behind a gateway the server cannot know the gateway's name; it warns at start, as before). The start-up warning no longer calls `127.0.0.2` "not loopback".
- **`--http` answers POST only.** Each reply comes in the POST's own response (stateless, JSON), so the server never sends anything on a GET stream, but the SDK opened one for every GET and held it open for ever: a few thousand idle ones used up the process's file descriptors and every later call timed out. GET and DELETE on `/mcp` are now answered 405 (`Allow: POST`).
- **A limit on HTTP connections.** New `--max-connections N` (`POLAND_TRANSIT_MAX_CONNECTIONS`, default 100): past N connections or requests at once uvicorn answers 503, and a connection idle for 5 s is closed.
- **The log keeps the caller's text out in more places.** A failed resource read logged the URI the caller sent, an unknown prompt name was logged inside a full traceback, and a refused Host or Origin header was logged in full. Each is now logged by the kind of failure and the place it was raised, without the caller's text, as tool calls already were.
- **City files open read-only whatever their path.** The read-only SQLite address was built from the path as it is, so a `?` or `#` in the data directory's path cut the file name short and dropped `mode=ro`: another file was opened, or created, writable. The path is now percent-encoded, and the connection is also set to `query_only`. The build's check of the current file (`<city>.sqlite`) and the measuring scripts use the same.
- **Downloads follow redirects to https only**, and a whole download has a deadline (one hour; 30 minutes for a city file) on top of the timeout for each network wait, so a server that sends a byte now and then cannot hold it for ever. A redirect to plain http or ftp, where anyone on the path could change the file, is refused.
- **A downloaded city file is unpacked into a new temporary file of its own** in the data directory (created exclusively, not named `*.sqlite`), which replaces the city file only when complete and is deleted when the unpack fails. Before, it was written to a fixed `<city>.sqlite.part` name, which followed a link planted there and was left behind after a failure.
- **CI installs exactly the locked versions.** `uv.lock` is committed, and every workflow runs `uv sync --locked`. Before, each run took the newest release of every dependency, including the data build, which held a token that can write to the data release.
- **The data workflow's write token is in a job of its own.** `city-data.yml` builds each city with a read-only token, and a separate upload job, which checks out nothing and installs nothing, attaches the cities that built.
- **The engine's build action and maturin are pinned**: `PyO3/maturin-action` to a commit (v1.51.0), and maturin to v1.16.0. The PyPI publish action is pinned to a commit too (`pypa/gh-action-pypi-publish` v1.14.3), as it runs with the upload token.

### Fixed
- **One unreadable `*.sqlite` file no longer stops the server from starting.** A damaged file, or a database that is not a city file, in the data directory raised an error at start-up and nothing was served. It is now named in the log and skipped, and the other cities load.
- **Station names cost the same whatever the size of the timetable.** A stop or station name was matched by folding every stop's name up to three times, so a `plan_stations` call with 20 + 20 names took seconds of CPU on a large national layer. The timetable now keeps an index of folded names (and their sorted list for prefix matches), built when it loads: 40 names on 40,000 stops take 0.1 ms instead of 3.5 s, with the same matches, order and messages.
- **Calls on several new dates at once stay nearer the memory budget.** Dates held by calls in flight are now counted until those calls end, a date's expected size is reserved before it is built, and a call that would pass the budget while other calls hold dates waits for them (at most 5 s) before it builds its first date. Six calls on six dates of a synthetic national layer at a 480 MB budget: peak 754 → 565 MB resident with the Python search, 829 → 642 MB with the Rust engine, in the same time ([docs/SCALING.md](docs/SCALING.md#dates-kept-per-city)).
- **Walking graphs with nodes far outside the city are refused.** A node more than 0.5° outside the file's box (or off the globe), or a snapping grid over 4 million cells, now fails with the usual "walking graph is malformed … rebuild or re-download" error, instead of a grid large enough to get the process killed.
- **The live feed has one deadline per call.** Its 2.5 s timeout applied to each read, so a slow upstream could hold a call for 20 s or more; now the whole fetch of a call's stops takes at most 2.5 s, at most 24 live fetches run at once, and stop ids from the feed are URL-quoted.
- **GTFS import refuses endless lines and oversized files.** A feed file with a line over 4 MB or over 8 GB unpacked (a zip bomb: 1.2 MB holding one 1.2 GB line got the build killed) is reported as broken and nothing of that feed is kept.

### Changed
- **SECURITY.md** no longer says the slowest calls take under 0.6 s: some inputs take seconds, and the server limits the calls it answers at once (`--max-calls`) rather than their time, so a gateway in front of it still needs a time limit per call. The `render_map` limits it named (30 legs, 5,000 points) were removed from the code earlier and are gone from the text. It also describes the new HTTP limits and the download rules, and its list of open items drops the two fixed here.
- **The engine's first PyPI upload is its source only.** README and docs/PUBLISHING.md promised a prebuilt wheel; until wheels are published, `poland-transit-mcp-engine` from PyPI builds from source and needs a Rust toolchain.
- `net.urlopen` takes an optional `deadline` (seconds for the whole download; `None` for no limit).

## 0.5.3 - 2026-11-19

### Changed
- **Warszawa's terms read; Zakopane's basis named.** ZTM Warszawa's timetables are public sector information that anyone may re-use under the Polish Act of 11 August 2021 on open data, on two conditions: name the source with when the data was made and obtained, and say it was processed. The server already does both (each answer's `as_of` and credits; the retrieval date with `detail: "full"` and in `list_cities`; the credits notice). Warszawa's credit text now states those conditions, and the docs mark a Warszawa file as redistributable with them (bus shapes stay ODbL). Zakopane's credit text names the same act; its transcription stays unpublished. The texts are stored in a city file when it is built, so they show after the next build.

## 0.5.2 - 2026-11-19

### Added
- `--max-calls N` (`POLAND_TRANSIT_MAX_CALLS`, default 6) and `--call-wait SECONDS` (`POLAND_TRANSIT_CALL_WAIT`, default 5): at most N tool calls run at once. Each call in flight holds memory the budget does not count, so a server shared by several clients (over `--http`) could pass any budget: with six calls in flight on Warszawa it already reached 790 MB resident at a 480 MB budget. A call that finds no free place within the wait is refused with an error starting `busy:`, a quick answer the caller can retry, instead of a queue that grows past the caller's timeout. Telemetry records it with the outcome `busy`. `create_server` takes the limit as `calls=CallLimit(...)`; without it there is no limit, as before.

### Changed
- Before, calls ran side by side up to the MCP SDK's thread limit (40). A client sending more than 6 calls at once now has the rest wait their turn ([docs/SCALING.md](docs/SCALING.md#how-the-server-stays-within-memory)).

## 0.5.1 - 2026-11-18

### Changed
- **A pinned city's older dates can be dropped.** Calls that overlap (several clients, or one over `--http`) kept a city pinned for as long as they kept coming, so it kept all `--days-kept` dates whatever the budget: with six calls in flight on Warszawa and `--days-kept 7`, the pool counted 436 MB of city data against the 250 MB it had. Over the budget, a pinned city's dates now go after those of unpinned cities, down to its most recently used one; a pinned city is still never unloaded, and a call holding a dropped date finishes on it.

### Fixed
- **The memory budget holds on macOS, one call at a time.** macOS keeps freed large blocks in the process (resident, and counted in its physical footprint), and nothing returned them: loading Warszawa's walking graph (83 MB of arrays) left 290 MB resident, and unloading cities or dropping dates gave little or none of it back. With `--memory-budget 480 --days-kept 7` and Gdańsk, Warszawa and Kraków planned over seven dates each, the server reached 770 MB resident with the Rust engine and 697 MB with the Python search. The server now starts itself again with `MallocLargeCache=0` (same process id, same stdin and stdout), so freed large blocks go back to the OS: the same run peaks at a 424 and 455 MB footprint (525 and 511 MB resident, briefly, while a date is built). The cost is a few milliseconds more per trip plan with everything loaded (at the median: Rust engine 12-13 → 18-19 ms, Python search 35-37 → 40 ms) and 0.14-0.2 s more at start. Set `MallocLargeCache=1` yourself to keep the macOS default. Linux and other systems are unchanged. With six calls in flight the server still passes the budget (790 MB resident instead of 1,165 with the Rust engine): each call's walking searches, about 45 MB a call on Warszawa, are not counted ([docs/SCALING.md](docs/SCALING.md#memory-on-macos)).
- **A date's memory estimate counts what it holds.** It was 0.72 to 0.89 of it (Warszawa 40 MB of 46 with the Rust engine, the national layer 22.6 of 31), so the budget was passed by that much when many dates were kept: it missed the Python objects kept beside the engine's tables and undercounted each trip's objects. It is now within 2 % on Warszawa, Kraków, Gdańsk and the national layer, with either search (`trips_bytes`, `raptor_bytes`; measured in [docs/SCALING.md](docs/SCALING.md#dates-kept-per-city)). With more counted, a budget that kept a set of cities and dates loaded before may now drop a date or unload a city sooner.
- **The start-up hint ("To keep them all: --memory-budget N") counts a date at its size with the search in use**: each further date 0.5 × the file size with the Python search (0.4 × with the Rust engine, as before), and for the national layer 1.7 × with the Rust engine and 3.2 × with the Python search instead of 2.5 × for both. With the Python search the hint undercounted (Gdańsk, Warszawa, Kraków and `poland` with 7 dates: 1,500 MB hinted, 1,558 MB needed; now 1,800); with the Rust engine it is lower where it was too high (the same set: 1,450 instead of 1,500, 1,189 needed).

## 0.5.0 - 2026-11-18

### Added
- `--days-kept N` (`POLAND_TRANSIT_DAYS_KEPT`, default 2): how many dates each city keeps built in memory. A client planning many trips over several dates (a week) no longer has a date built again a few calls later.
- `--warm-days N` (`POLAND_TRANSIT_WARM_DAYS`, default 1) and `--warm-from N` (`POLAND_TRANSIT_WARM_FROM`, default 0): the start-up warm-up builds N dates from that many days after today, breadth-first over the cities (every city's first date, then every city's second), each with both routing directions, and stops before a date would pass 70 % of the budget. `--warm-days` above `--days-kept` is capped, with a log line. The defaults warm today, as before.

### Changed
- **Budget enforcement:** over the memory budget, the cached dates of the least recently used cities are now dropped first (least recently used date first, down to one date each), and only then are whole cities unloaded, as before. This holds for every setting, the default included: a city's second date now goes before another city is unloaded. Only cities no call is using are touched.
- The start-up line ("these cities need about N MB") counts `--days-kept` dates per city. It counted one, although two were kept, so with the defaults it is now higher: Gdańsk, Warszawa and Katowice 700 MB instead of 600, with `poland` 850 instead of 700. `--days-kept 1` gives the old figure.
- The memory estimate is kept per date (set when a date or one of its routing tables is built) instead of walking every trip of every date.

### Fixed
- Calls arriving together for a date that is not built yet build it, and each of its routing directions, once; the others wait for that build. Before, 16 threads asking for one new date built it 16 times and its routing tables 43 times (synthetic city), each copy memory the budget did not count.

## 0.4.0 - 2026-11-18

### Changed
- **One answer rule on every tool**, stated in the server's instructions and in [AGENTS.md](AGENTS.md#lean-by-default-more-on-demand): the default answer holds what a person asking needs and every id another tool takes; `detail: "full"` adds every field code needs, `limit` more rows, filters narrow the question; an answer that was cut says so in `note`, with how to get the rest.
- Each tool's `detail` says what `full` adds there and about how much larger the answer gets (measured on real data: `departures` about 1.4 times, `line_info` 3 to 6, `walk_route` 3 to 4, `plan_trip` 2 to 3, `plan_stations` 5 to 9), instead of one sentence shared by five tools that was wrong for two of them.
- Every argument has a description: `limit`, `max_transfers`, `max_walk_min` and a station's `minutes` had none. `render_map`'s `size` says a picture's cost grows with the square of its side.
- `find_places` says in `note` when more places matched than it lists, and how to narrow the question or raise `limit`; `stops_near` says when more platforms than its 20 are within the walk, and points to `find_places`.
- **Breaking:** `render_map` takes a trip one way, its `trip` reference: `itinerary` is gone. A call that passes it is refused with an error that says to pass the option's `trip`. What a model loads of the tool list is about 100 characters smaller although every argument now has a description.

### Added
- `departures` takes `mode` (`tram`, `bus`, `trolleybus`, `metro`, `rail`, `ferry`): "the next trams" from a stop that buses also serve is one call.

### Fixed
- Several calls at the same time (over `--http`) no longer fail with "could not answer this request". Each city file had one SQLite connection that every worker thread used at once; their statements interleaved and raised `InterfaceError` (32 of 60 `departures` calls, fired 20 at a time on a national rail layer). Each statement now runs to its last row under the connection's lock. Calls that arrive together at an unloaded city load it once instead of once each. Caches of loaded days and shapes, and a city's timetable while the memory budget unloads it, are read safely from several threads too.

## 0.3.0 - 2026-11-18

### Changed
- **Answers carry credit ids, not credit text:** `source` (the full credits, repeated in every answer) is replaced by `credits`, a list of ids (`osm`, `<city>/<feed key>`, `<city>/live`). The full text comes from the new `credits` tool, the `credits://all` resource, or `poland-transit-mcp credits`. A feed that is not available shows in `as_of`.
- Unknown arguments are refused with an error that names them (they were ignored: `departures` with `date` answered for now).
- `line_info` leaves out line geometry unless `detail: "full"` and keeps the 10 directions with the most trips.
- `render_map` draws a trip longer than 18 km from its start, with an arrow to its end, instead of failing; the PNG now follows the text block and is at most 2,576 px on its longest side.
- `walk_route` gives `from`/`to` as `{name, at}` also when no route is found, and its path only with `detail: "full"`.
- Trip references read like a URL query (`t2?c=…`), half the tokens of the base64 form, and trips between cities have one too.
- `render_map`: `size` (the longer side) replaces `width`; a PNG stays within 4,784 patches of 28 px; a bbox outside the city, unknown `style` keys and values that are not colours are refused.
- `map_extract`: shapes are cut at the box and detail is reduced until the layers fit `max_points` (default 1,000, about 20,000 characters); a layer that still does not fit is left out whole and named.
- `list_cities`: each feed names its `credit` id instead of its licence and credit text; `in_memory` and `search_engine` are gone.
- Tools have titles; argument errors are one line; `null` means "not given" for every argument.
- The server's instructions name the loaded cities (the `city` ids) and say which tool answers which question, so a session needs no `list_cities` call first. Tool descriptions are shorter; every bound and every field left out by default is still described.
- A name the data does not have is refused with the names that are close: places (`closest: Kopiec Kościuszki (landmark), …`), stops (`stops with that in their name: Teatr Bagatela`) and lines (`it has tram: 1, 3, 5, …`).
- The `credits` tool gives each id's `text` and the notice only; `name`, `licence`, `city` and `about` stay in the `credits://all` resource and the published file. It also takes city ids (`["krakow"]`: every source of that city), so it can be called alongside the first data call. Its note about unknown ids names at most five, each cut to 80 characters.
- `plan_stations` says that its options are the best connections, not every train.
- `find_places` on a national layer no longer repeats a `use` sentence in every station.

### Fixed
- Two cities with a feed of the same key (e.g. Kraków's and Toruń's `T`) reported one data date for both; such keys are now per city (`gtfs_<city>_<key>`).

### Added
- `departures` takes `to` (another stop or station): only the runs that go on there, each with its arrival time (`arrive`). "Which trains go from Kraków to Warszawa between 6 and 9" is one call instead of a board and one `line_info` per train.
- `list_cities` gives each data file's build time (`built_at`, UTC), so a caller can tell how old the loaded data is.
- Smaller answers for agents: `plan_trip` and `plan_stations` leave out line geometry unless `detail: "full"` (Praha → Kraków on `plan_stations`: about 1,050 tokens instead of 5,750); each itinerary in one city carries a short `trip` reference; `render_map` takes it (`trip`) and returns a PNG image by default (a trip map: about 1,060 image tokens and 235 text tokens instead of about 32,000 tokens of SVG text). `output: "svg"` keeps the SVG. PNG rendering uses `resvg` (MIT), now a dependency.
- Every tool declares the shape of its answer (`outputSchema`) and returns it as `structuredContent`, with the same compact JSON as text as before. Clients that generate code from tool definitions (for example Cloudflare's Code Mode) get typed results.
- `--host ADDR` (or `POLAND_TRANSIT_HOST`) for `--http`: bind another address than `127.0.0.1`, e.g. `0.0.0.0` in a container. There is still no authentication; the server warns at start when it is not on loopback.
- FlixBus trips that serve Poland are kept whole as far as their stops keep Polish time (Czechia, Germany, Austria, …), so Praha → Wrocław and Brno → Wrocław coaches appear as one leg. Stops on another clock are still dropped. The feed's name is now "FlixBus Europe GTFS (trips serving Poland)", which changes its credit text.
- Data sets from a definitions file: `build ID --datasets FILE` (or `POLAND_TRANSIT_DATASETS`) builds a data set that is not in `config.py`, for example another country's trains as a second national layer. The file states its time zone; the build refuses one whose clock differs from Polish time (e.g. `Europe/Prague` is accepted), and the server refuses such a file. Name, time zone, notes and credits are written into the data file, so the server needs no definitions file.
- National layers are found by their kind, not by the id `poland`. `plan_trip` (with `to_city`) and `plan_stations` take `layer` to choose one when several are loaded; `list_cities` shows each layer's time zone.
- `plan_stations`: trains and coaches of the national layer between stations, from several start stops to several end stops, each with its own minutes (from `depart_at` until the traveller is ready to board there; from arriving there until the trip is over). It adds no walk or city transport, and each option names the stops and minutes it used. For a caller that brings the traveller to a station itself, for example from another country's timetable.
- Build safeguards: a rebuild keeps the current city file when a feed that was `ok` there is now missing, broken or
  skipped, or stores less than half its runs (the new file is kept as `<city>.sqlite.rejected`, exit code 3; the new
  `--force` replaces it anyway). After writing, it names feeds that are not `ok` or end within 14 days, and repeats
  failed downloads. The `city-data` workflow starts from the published file, so a worse build is never uploaded. Each
  feed's record in the city file now holds its number of stored runs (`runs`).
- Lublin: ZDiTM Lublin buses and trolleybuses, from the GTFS conversion at mkuran.pl (CC0 1.0), with the `lubelskie` map. In the `city-data` workflow's build matrix.

### Fixed
- A plan's `depart_at`/`arrive_by` after midnight reads as one date and time (`2026-11-19 01:10`, was `2026-11-18 2026-11-19 01:10`).
- Error messages keep their own leading quote (`"Alfa" matches several stops`, was `Alfa" matches…`).
- Stop names with a house or school number lost it as a "platform" ("Bierutowska 65" in Wrocław, "Gołonóg Szkoła
  Podstawowa nr 11" in GZM). A trailing two-digit number is now a platform only in a feed whose names nearly all end
  in one (ZTM Gdańsk), or when it is zero-padded or shared by three or more stops of the same name ("GALERIA
  DOMINIKAŃSKA 10"), and never after "nr".
- Gdańsk's credit gives the publisher's address over https (`https://www.ztm.gda.pl/otwarty_ztm`; its terms print the
  same address with http).
- Downloads failed with `CERTIFICATE_VERIFY_FAILED` on some publishers' servers (Wrocław's and Poznań's open-data
  portals) with Python builds whose default trust store lacks their root (for example uv's standalone Python on macOS).
  Every download now trusts the system's roots plus Mozilla's root list from `certifi` (a new dependency); nothing is
  removed, so a root added to the system (a company proxy) keeps working. When a missing root is the likely cause, the
  build and `download` say how to fix it; an expired or wrong-host certificate is reported as rejected.
- FlixBus stop names keep their trailing numbers ("Kostrzyn nad Odra, Dworcowa Street 22 and 17" was stored as "… 22 and" with platform 17). The split of a trailing platform number off a stop name is now a per-feed setting (`platform_in_name`), on by default and off for FlixBus.

## 0.2.0 - 2026-11-17

The first public release.

### Added
- Optional Rust search engine (`poland-transit-mcp-engine`, the `fast` extra). Same answers as the built-in Python search; 17–21× faster per search and 2.3–3.4× per whole trip plan (total time, Apple Silicon Mac). Without it, the server falls back to Python.
- Cities load on demand within a memory budget (`--memory-budget`, default 480 MB), and the least recently used city is unloaded.
- More cities: Warszawa, Poznań, Toruń, Katowice (GZM) and Zakopane; timetables for Wrocław. Credits with links in every answer.
- Trips between cities: the national layer `poland` (PKP PLK train data and FlixBus in Poland) and `plan_trip` with `to_city`.
- Opt-in OpenTelemetry traces and metrics (the `otel` extra and the standard `OTEL_*` variables).
- `AGENTS.md` and `scripts/smoke.py`: from an empty machine to a working MCP entry.

### Changed
- Smaller city files with the same answers: identical trips are stored once, and unused map features are left out.

### Security
- The walking graph is validated before scipy's compiled code reads it.
- City files are never loaded from the caller's working directory.
- The MCP SDK must be 2.3 or newer (`mcp>=2.3,<3`), the version the code is written for.
- Tools check their input (repeated layers, malformed points and boxes). A malformed live-feed reply falls back to the timetable, and the read is capped at 2 MiB.
- The data workflow (`city-data.yml`, run by hand until the data release exists) keeps its write token off disk.

## 0.1.0 - never released

- MCP server for Polish cities: `list_cities`, `find_places`, `stops_near`, `walk_route`, `departures`, `line_info`, `plan_trip`, `map_extract` and `render_map`.
- Gdańsk and Kraków with timetables; Wrocław with map and walking only. Opt-in live departures for Gdańsk.
- One SQLite file per city, built from OpenStreetMap and official GTFS feeds (`poland-transit-mcp build`).
