"""City files from the data release: what a download must be before it is used, and a file whose timetable has ended,
which a server fetches again at start (release_files.py, cli.renew_ended)."""
import gzip
import io
import os
import threading
import time
import types
import urllib.error
from datetime import date, timedelta
from email.utils import formatdate, parsedate_to_datetime

import pytest
from fixture import published_file

from poland_transit_mcp import cli, net, release_files
from poland_transit_mcp.city import City

TODAY = date(2027, 1, 6)


def feed(key="G", end=20270120, status="ok", runs=100):
    return {"key": key, "name": f"{key} buses", "status": status, "start_date": 20261220, "end_date": end, "runs": runs}


OVER, FRESH = feed(end=20270105), feed(end=20270120)
OLD_TIME = 1_797_000_000  # when the file on disk was downloaded
PUBLISHED = OLD_TIME + 300_000  # when the release's file was published


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(cli, "today_local", lambda: TODAY)
    monkeypatch.delenv("POLAND_TRANSIT_DATA_URL", raising=False)


def on_disk(folder, city, *feeds, **kw):
    path = folder / f"{city}.sqlite"
    path.write_bytes(gzip.decompress(published_file(city, *feeds, **kw)))
    os.utime(path, (OLD_TIME, OLD_TIME))
    return path


@pytest.fixture()
def release(monkeypatch):
    """The published files, by city: bytes, or an exception to raise. `asked` keeps the requests."""
    class Release(dict):
        """a dict that can also keep `asked`"""
    files = Release()
    files.asked = []

    def answer(request, timeout):
        url = request if isinstance(request, str) else request.full_url
        since = None if isinstance(request, str) else request.get_header("If-modified-since")
        city = url.rsplit("/", 1)[1].removesuffix(".sqlite.gz")
        files.asked.append((city, since))
        body = files.get(city, 404)
        if isinstance(body, int):
            raise urllib.error.HTTPError(url, body, "no", {}, None)
        if isinstance(body, Exception):
            raise body
        response = io.BytesIO(body)
        response.headers = {"Last-Modified": formatdate(PUBLISHED, usegmt=True)}
        return response
    monkeypatch.setattr(net, "_open", answer)
    return files


@pytest.fixture()
def no_server(monkeypatch):
    """The start ends once the files would be opened; returns what each file held then."""
    opened = {}

    def refuse(directory, city):
        opened[city] = release_files.read_meta(directory / f"{city}.sqlite")["feeds"]
        raise ValueError("not in this test")
    monkeypatch.setattr(City, "open", refuse)
    return opened


def names(folder):
    return sorted(p.name for p in folder.iterdir())


def test_a_file_from_the_release_is_replaced_once_its_timetable_has_ended(tmp_path, release, capsys):
    path = on_disk(tmp_path, "gdansk", OVER)
    release["gdansk"] = published_file("gdansk", FRESH)
    cli.renew_ended(["gdansk"], tmp_path, ask=True)
    assert path.read_bytes() == gzip.decompress(release["gdansk"]) and names(tmp_path) == ["gdansk.sqlite"]
    (city, since), = release.asked
    assert city == "gdansk" and parsedate_to_datetime(since).timestamp() == OLD_TIME
    assert path.stat().st_mtime == PUBLISHED  # not this machine's clock, which may be wrong
    err = capsys.readouterr().err
    assert 'gdansk: the timetable of "G buses" has ended' in err and "gdansk: replaced by the newly published file" in err
    cli.renew_ended(["gdansk"], tmp_path, ask=True)
    assert len(release.asked) == 1  # it is current now: no request


@pytest.mark.parametrize("feeds, kw", [
    ([feed(end=20270106)], {}),  # its last day is today
    ([feed(status="missing", end=20270101)], {}),  # never a timetable here
    ([OVER], {"channel": None}),  # built by the user
    ([OVER], {"channel": "someone-else"}),
])
def test_no_other_file_is_asked_for_or_touched(tmp_path, release, feeds, kw):
    path = on_disk(tmp_path, "gdansk", *feeds, **kw)
    before = path.read_bytes()
    release["gdansk"] = published_file("gdansk", FRESH)
    cli.renew_ended(["gdansk"], tmp_path, ask=True)
    assert release.asked == [] and path.read_bytes() == before and path.stat().st_mtime == OLD_TIME


def test_the_user_is_told_when_nothing_is_fetched(tmp_path, release, capsys):
    on_disk(tmp_path, "gdansk", OVER)
    on_disk(tmp_path, "torun", OVER, channel=None)
    cli.renew_ended(["gdansk", "torun"], tmp_path, ask=False)
    err = capsys.readouterr().err
    assert release.asked == [] and f"poland-transit-mcp download gdansk --data-dir {tmp_path}" in err
    assert 'torun: the timetable of "G buses" has ended. This file is not from the data release' in err


@pytest.mark.parametrize("published, says, seen", [
    (published_file("gdansk", OVER), "no newer timetable", True),
    (published_file("gdansk", feed(status="missing")), "no newer timetable", True),
    (published_file("gdansk", FRESH, meta={"bbox": None}), "the server cannot open it (KeyError: 'bbox')", False),
    (published_file("krakow", FRESH), "another city's file", False),
    (published_file("gdansk", FRESH, schema="2"), "upgrade poland-transit-mcp", False),
    (published_file("gdansk", meta={"feeds": "{"}), "not a readable city file", False),
    (gzip.compress(b""), "not a readable city file", False),
    (gzip.compress(b"<html>busy</html>" * 100), "not a readable city file", False),
], ids=["ended too", "no timetable", "no map area", "another city", "newer format", "broken record", "empty", "a web page"])
def test_a_published_file_that_is_not_better_is_refused(tmp_path, release, capsys, published, says, seen):
    path = on_disk(tmp_path, "gdansk", OVER)
    before = path.read_bytes()
    release["gdansk"] = published
    cli.renew_ended(["gdansk"], tmp_path, ask=True)
    assert path.read_bytes() == before and names(tmp_path) == ["gdansk.sqlite"]
    assert "kept the file in use" in (err := capsys.readouterr().err) and says in err
    # after a real file of the city, the next start asks only for one published later; after anything else, again
    assert path.stat().st_mtime == (PUBLISHED if seen else OLD_TIME)


def test_a_city_with_several_timetables_is_renewed_only_when_none_is_lost(tmp_path, release, capsys):
    old = [feed("A", 20270105), feed("M", 20270301)]
    path = on_disk(tmp_path, "krakow", *old)
    release["krakow"] = published_file("krakow", feed("A"), feed("M", status="broken"))
    cli.renew_ended(["krakow"], tmp_path, ask=True)
    assert release_files.read_meta(path)["feeds"] == old and "lost a timetable" in capsys.readouterr().err
    release["krakow"] = published_file("krakow", feed("A"), feed("M", 20270301))
    cli.renew_ended(["krakow"], tmp_path, ask=True)
    assert release_files.current(release_files.read_meta(path)["feeds"], TODAY) == 2


def test_a_feed_that_is_no_longer_published_does_not_stop_the_renewal_of_another(tmp_path, release):
    path = on_disk(tmp_path, "krakow", feed("A", 20270105), feed("M", 20270301))
    release["krakow"] = published_file("krakow", feed("A"))
    cli.renew_ended(["krakow"], tmp_path, ask=True)
    assert release_files.read_meta(path)["feeds"] == [feed("A")]


def test_a_timetable_that_comes_back_under_another_key_renews_the_file(tmp_path, release):
    path = on_disk(tmp_path, "gdansk", OVER)
    release["gdansk"] = published_file("gdansk", feed("G2"))
    cli.renew_ended(["gdansk"], tmp_path, ask=True)
    assert release_files.read_meta(path)["feeds"] == [feed("G2")]


@pytest.mark.parametrize("answer, says, asked", [
    (304, "none was published since it was saved", 2),
    (404, "HTTP 404", 2),
    (urllib.error.URLError("no route to host"), "no route to host", 1),  # one wait for a missing network, not one a city
    (gzip.compress(bytes(range(256)) * 4000)[:900], "could not be fetched", 2),  # cut off on the way
])
def test_the_server_starts_with_what_it_has_when_a_renewal_fails(tmp_path, release, capsys, answer, says, asked):
    paths = [on_disk(tmp_path, c, OVER) for c in ("gdansk", "torun")]
    release.update(gdansk=answer, torun=answer)
    before = [p.read_bytes() for p in paths]
    cli.renew_ended(["gdansk", "torun"], tmp_path, ask=True)
    assert [p.read_bytes() for p in paths] == before and names(tmp_path) == ["gdansk.sqlite", "torun.sqlite"]
    err = capsys.readouterr().err
    assert says in err and len(release.asked) == asked and err.count("has ended") == 2
    assert all(p.stat().st_mtime == OLD_TIME for p in paths)  # the next start asks again


def test_a_file_open_in_another_server_on_windows_does_not_stop_the_other_renewals(tmp_path, release, monkeypatch, capsys):
    paths = [on_disk(tmp_path, c, OVER) for c in ("gdansk", "torun")]
    release.update({c: published_file(c, FRESH) for c in ("gdansk", "torun")})
    replace = os.replace

    def held(src, dest):
        if dest == paths[0]:
            raise PermissionError(13, "The process cannot access the file")
        replace(src, dest)
    monkeypatch.setattr(os, "replace", held)
    cli.renew_ended(["gdansk", "torun"], tmp_path, ask=True)
    assert [release_files.read_meta(p)["feeds"] for p in paths] == [[OVER], [FRESH]]
    assert names(tmp_path) == ["gdansk.sqlite", "torun.sqlite"] and "cannot access the file" in capsys.readouterr().err


def test_a_build_that_ends_during_a_renewal_is_kept(tmp_path, release, monkeypatch, capsys):
    path = on_disk(tmp_path, "gdansk", OVER)
    release["gdansk"] = published_file("gdansk", FRESH)
    answer = net._open

    def build_meanwhile(request, timeout):
        on_disk(tmp_path, "gdansk", OVER, channel=None)
        return answer(request, timeout)
    monkeypatch.setattr(net, "_open", build_meanwhile)
    cli.renew_ended(["gdansk"], tmp_path, ask=True)
    assert "channel" not in release_files.read_meta(path) and path.stat().st_mtime == OLD_TIME
    assert "you have replaced it meanwhile" in capsys.readouterr().err


@pytest.mark.parametrize("command, kept", [([], True), (["download"], False)])
def test_a_build_that_ends_while_its_missing_file_is_downloaded_is_kept(tmp_path, release, monkeypatch, no_server, command, kept):
    """By a start; the `download` command replaces what is there, as asked."""
    release["gdansk"] = published_file("gdansk", FRESH)
    answer = net._open

    def build_meanwhile(request, timeout):
        on_disk(tmp_path, "gdansk", OVER, channel=None)
        return answer(request, timeout)
    monkeypatch.setattr(net, "_open", build_meanwhile)
    if command:
        cli.main(["download", "gdansk", "--data-dir", str(tmp_path)])
    else:
        with pytest.raises(SystemExit):
            cli.main(["--cities", "gdansk", "--data-dir", str(tmp_path)])
    assert release_files.read_meta(tmp_path / "gdansk.sqlite")["feeds"] == ([OVER] if kept else [FRESH])
    assert names(tmp_path) == ["gdansk.sqlite"]


def test_a_file_under_another_name_is_not_asked_for(tmp_path, release):
    on_disk(tmp_path, "gdansk", OVER).rename(tmp_path / "my-trip-home.sqlite")
    cli.renew_ended(["my-trip-home"], tmp_path, ask=True)
    assert release.asked == []


def test_what_a_killed_download_left_is_removed_and_a_running_one_is_not(tmp_path, release):
    release["gdansk"] = published_file("gdansk", FRESH)
    left, running, other = (tmp_path / n for n in (".gdansk.a.part", ".gdansk.b.part", ".torun.a.part"))
    for p in (left, running, other):
        p.write_bytes(b"x")
    os.utime(left, (OLD_TIME, OLD_TIME))
    os.utime(other, (OLD_TIME, OLD_TIME))
    os.utime(running, (time.time() - 1500,) * 2)  # still within a download's time limit
    cli.download(["gdansk"], tmp_path)
    assert names(tmp_path) == [".gdansk.b.part", ".torun.a.part", "gdansk.sqlite"]


def test_control_characters_do_not_reach_the_log(tmp_path, capsys):
    on_disk(tmp_path, "gdansk", {**OVER, "name": "a\x1b[2Jb\r\nc" + "x" * 5000})
    cli.renew_ended(["gdansk"], tmp_path, ask=False)
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "\x1b" not in err and "\r" not in err and len(err) < 500


def test_the_smallest_file_is_renewed_first(tmp_path, release):
    on_disk(tmp_path, "gdansk", OVER, meta={"notes": "x" * 100_000})
    on_disk(tmp_path, "torun", OVER)
    release.update({c: published_file(c, FRESH) for c in ("gdansk", "torun")})
    cli.renew_ended(["gdansk", "torun"], tmp_path, ask=True)
    assert [c for c, _ in release.asked] == ["torun", "gdansk"]


def test_a_slow_renewal_does_not_hold_the_start_and_is_there_for_the_next(tmp_path, release, monkeypatch, no_server, capsys):
    path = on_disk(tmp_path, "gdansk", OVER)
    monkeypatch.setattr(cli, "RENEW_WAIT_S", 0.2)
    arrived, body = threading.Event(), published_file("gdansk", FRESH)

    class Slow(io.BytesIO):
        def read1(self, n=-1):
            arrived.wait(10)
            return super().read1(n)
    monkeypatch.setattr(net, "_open", lambda request, timeout: Slow(body))
    started = time.monotonic()
    with pytest.raises(SystemExit):
        cli.main(["--cities", "gdansk", "--data-dir", str(tmp_path)])
    assert time.monotonic() - started < 3 and no_server == {"gdansk": [OVER]}
    assert "goes on in the background" in capsys.readouterr().err
    assert all(t.daemon for t in threading.enumerate() if t is not threading.main_thread())  # it never keeps a server alive
    arrived.set()
    end = time.monotonic() + 5
    while release_files.read_meta(path)["feeds"] != [FRESH] and time.monotonic() < end:
        time.sleep(0.01)
    assert release_files.read_meta(path)["feeds"] == [FRESH]


def test_on_windows_a_download_ends_with_the_wait(tmp_path, release, monkeypatch):
    """For all cities together: the clock here moves 3 s with each look at it."""
    asked, opened = [], net.urlopen
    monkeypatch.setattr(net, "urlopen", lambda url, timeout, deadline: asked.append((timeout, deadline)) or opened(url, timeout, None))
    release.update({c: published_file(c, FRESH) for c in ("gdansk", "torun")})
    seen = {}
    for name in ("nt", "posix"):
        clock = iter(range(0, 1000, 3))
        monkeypatch.setattr(cli, "os", types.SimpleNamespace(**{**vars(os), "name": name}))
        monkeypatch.setattr(cli, "time", types.SimpleNamespace(monotonic=lambda: next(clock), time=time.time))
        for c in ("gdansk", "torun"):
            on_disk(tmp_path, c, OVER)
        cli.renew_ended(["gdansk", "torun"], tmp_path, ask=True)
        seen[name], asked[:] = list(asked), []
    assert seen == {"nt": [(2, 2)], "posix": [(30, 1797), (30, 1794)]} and cli.RENEW_WAIT_S == 5


@pytest.mark.parametrize("args, asked, held", [([], ["gdansk", "torun"], FRESH), (["--no-download"], [], OVER)])
def test_a_server_renews_at_start_and_not_with_no_download(tmp_path, release, no_server, args, asked, held):
    on_disk(tmp_path, "gdansk", OVER)
    release.update(gdansk=published_file("gdansk", FRESH), torun=published_file("torun", FRESH))
    if args:
        on_disk(tmp_path, "torun", FRESH)
    with pytest.raises(SystemExit):
        cli.main(["--cities", "gdansk,torun", "--data-dir", str(tmp_path), *args])
    assert [c for c, _ in release.asked] == asked
    assert no_server == {"gdansk": [held], "torun": [FRESH]}  # renewed before it is opened


def test_a_download_that_is_no_city_file_is_not_saved_and_the_others_are(tmp_path, release, capsys):
    kept = on_disk(tmp_path, "torun", OVER)
    release.update(gdansk=gzip.compress(b""), torun=published_file("krakow", FRESH), lublin=published_file("lublin", OVER))
    before = kept.read_bytes()
    with pytest.raises(SystemExit) as e:
        cli.main(["download", "gdansk,torun,lublin", "--data-dir", str(tmp_path)])
    assert e.value.code == 1 and kept.read_bytes() == before
    assert names(tmp_path) == ["lublin.sqlite", "torun.sqlite"]  # the user asked for lublin: an ended one is saved too
    err = capsys.readouterr().err
    assert "did not save gdansk: it is not a readable city file" in err and "did not save torun: it is another city's" in err


def test_unpacking_stops_at_the_limit(tmp_path, release, monkeypatch, capsys):
    monkeypatch.setattr(cli, "MAX_UNPACKED", 1 << 20)
    release["gdansk"] = gzip.compress(bytes(3 << 20))
    with pytest.raises(SystemExit):
        cli.main(["download", "gdansk", "--data-dir", str(tmp_path)])
    assert names(tmp_path) == [] and "did not save gdansk: it unpacks to more than" in capsys.readouterr().err


def test_the_channel_is_the_one_the_workflow_writes_and_the_address_names():
    workflow = (cli.Path(__file__).resolve().parents[1] / ".github" / "workflows" / "city-data.yml").read_text(encoding="utf-8")
    assert f"--channel {release_files.CHANNEL}" in workflow and cli.DEFAULT_DATA_URL.endswith(f"/{release_files.CHANNEL}")


def test_a_bad_date_in_a_file_is_no_date():
    ends = [20261399, "soon", None, 10 ** 30, -10 ** 30, 1.5, [], True]
    assert release_files.ended([feed(end=e) for e in ends], TODAY) == []
    assert release_files.ended([feed(end=int((TODAY - timedelta(1)).strftime("%Y%m%d")))], TODAY)
