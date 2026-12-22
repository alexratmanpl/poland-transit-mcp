"""The city-data workflow. It keeps its city list twice, the build job's matrix and the upload job's "cities=" line:
the upload attaches only the cities of its own list, so the two must hold the same names. Its two scripts that use the
release are run here as written in the workflow, with a stand-in for `gh` (fake_gh.py) that keeps a release: the upload,
the only one with a write token, and the step that fetches the published file. And scripts/check_feeds.py decides
whether a city file with a bad timetable may be attached."""
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "city-data.yml"
_spec = importlib.util.spec_from_file_location("check_feeds", ROOT / "scripts" / "check_feeds.py")
check_feeds = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_feeds)


def city_lists(text: str) -> tuple[list[str], list[str]]:
    """Returns the matrix's cities and the upload script's cities, as written in the workflow's text."""
    matrix = re.findall(r"^\s*city:\s*\[([^\]]*)\]\s*$", text, re.MULTILINE)
    upload = re.findall(r'^\s*cities="([^"]*)"\s*$', text, re.MULTILINE)
    assert len(matrix) == 1, f"expected one 'city: [...]' matrix line in {WORKFLOW.name}, found {len(matrix)}"
    assert len(upload) == 1, f"expected one 'cities=\"...\"' line in {WORKFLOW.name}, found {len(upload)}"
    return [c.strip() for c in matrix[0].split(",") if c.strip()], upload[0].split()


def check_same_cities(text: str) -> None:
    matrix, upload = city_lists(text)
    assert len(matrix) == len(set(matrix)), f"a city is twice in the build matrix: {matrix}"
    assert len(upload) == len(set(upload)), f"a city is twice in the upload list: {upload}"
    assert sorted(matrix) == sorted(upload), (
        f"the build matrix {sorted(matrix)} and the upload job's cities= list {sorted(upload)} differ: "
        "change both together"
    )
    assert len(matrix) == 9, f"expected the nine cities, found {len(matrix)}: {matrix}"


def test_matrix_and_upload_list_name_the_same_cities():
    check_same_cities(WORKFLOW.read_text(encoding="utf-8"))


def test_a_city_missing_from_the_upload_list_is_caught():
    """The check is not vacuous: the workflow's text with the upload list's last city dropped fails it."""
    text = WORKFLOW.read_text(encoding="utf-8")
    _, upload = city_lists(text)
    changed = re.sub(r'^(\s*cities=")[^"]*"', lambda m: m[1] + " ".join(upload[:-1]) + '"', text, flags=re.MULTILINE)
    with pytest.raises(AssertionError, match="change both together"):
        check_same_cities(changed)


# ---- the upload script ------------------------------------------------------------------------------

def script_of(step: str) -> str:
    """The `run:` text of a step, as the workflow has it."""
    text = WORKFLOW.read_text(encoding="utf-8").split(f"- name: {step}\n", 1)[1]
    lines = []
    for line in text.split("        run: |\n", 1)[1].splitlines():
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


UPLOAD = script_of("Attach to the data-latest release")
START = script_of("Start from the published file")
MARKER = "replacement-in-progress.txt"


class Release:
    """A data-latest release kept by fake_gh.py, and the workflow's scripts run against it."""

    def __init__(self, folder: Path, files: dict[str, bytes] | None = None):
        if not all(shutil.which(tool) for tool in ("bash", "sha256sum", "jq", "awk")):
            pytest.skip("needs bash, sha256sum, jq and awk")
        self.folder, self.runs = folder, 0
        (folder / "bin").mkdir(parents=True)
        for name, text in {"gh": f'exec "{sys.executable}" -I -S "{ROOT / "tests" / "fake_gh.py"}" "$@"', "sleep": "exit 0"}.items():
            (folder / "bin" / name).write_text(f"#!/bin/sh\n{text}\n")
            (folder / "bin" / name).chmod(0o755)
        self.save([{"id": i, "name": n, "state": "uploaded", "digest": "sha256:" + hashlib.sha256(c).hexdigest(),
                    "content": c.decode("latin-1")} for i, (n, c) in enumerate((files or {}).items(), 1)])

    def save(self, assets: list[dict]) -> None:
        last = max((x["id"] for x in assets), default=0)  # ids stay unique from one run to the next
        old = self.state() if (self.folder / "state.json").exists() else {}
        (self.folder / "state.json").write_text(json.dumps({**old, "n": 0, "next": last, "assets": assets}))

    def state(self) -> dict:
        return json.loads((self.folder / "state.json").read_text())

    def files(self) -> dict[str, bytes]:
        assert all(x["state"] == "uploaded" for x in self.state()["assets"])
        return {x["name"]: x["content"].encode("latin-1") for x in self.state()["assets"]}

    def run(self, script: str, cwd: Path, fail_at: int = 0, mode: str = "", **env: str):
        self.save(self.state()["assets"])  # counts the calls from 0 again
        r = subprocess.run(["bash", "-e", "-c", script], cwd=cwd, capture_output=True, text=True, env={
            **os.environ, "PATH": f"{self.folder / 'bin'}{os.pathsep}{os.environ['PATH']}", "GH_REPO": "o/r",
            "FAKE_GH": str(self.folder), "FAKE_FAIL_AT": str(fail_at), "FAKE_FAIL_MODE": mode, "GITHUB_SHA": "abc",
            "GITHUB_SERVER_URL": "https://example.org", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1", **env})
        return r.returncode, r.stdout + r.stderr

    def upload(self, artifacts: dict[str, bytes], publish: str = "true", fail_at: int = 0, mode: str = ""):
        """Runs the upload script on out/<path> files; returns (exit code, output, summary)."""
        self.runs += 1
        cwd = self.folder / f"run{self.runs}"
        cwd.mkdir(exist_ok=True)
        for name, content in artifacts.items():
            f = cwd / "out" / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(content)
        code, out = self.run(UPLOAD, cwd, fail_at, mode, PUBLISH=publish, GITHUB_STEP_SUMMARY=str(cwd / "summary.md"))
        summary = cwd / "summary.md"
        return code, out, summary.read_text() if summary.exists() else ""


def artifact(*cities: str, version: str = "v1") -> dict[str, bytes]:
    return {f"city-{c}/{c}.sqlite.gz": f"{c} {version}".encode() for c in cities}


def published(*cities: str, version: str = "v1") -> dict[str, bytes]:
    """What the release holds for these cities: each file, and its line of sha256sum."""
    out = {}
    for c in cities:
        out[f"{c}.sqlite.gz"] = data = f"{c} {version}".encode()
        out[f"{c}.sqlite.gz.sha256"] = f"{hashlib.sha256(data).hexdigest()}  {c}.sqlite.gz\n".encode()
    return out


def test_a_run_with_publish_attaches_every_city_with_its_hash_and_the_next_replaces_them(tmp_path):
    cities = city_lists(WORKFLOW.read_text(encoding="utf-8"))[1]
    release = Release(tmp_path)
    code, out, summary = release.upload(artifact(*cities))
    assert code == 0, out
    assert release.files() == published(*cities)
    assert "### Attached to data-latest" in summary and all(f"| {c} | " in summary for c in cities)
    code, out, _ = release.upload(artifact(*cities[1:], version="v2"))  # the first city's build failed: its file stays
    assert code == 0, out
    assert release.files() == {**published(cities[0]), **published(*cities[1:], version="v2")}


@pytest.mark.parametrize("publish", ["false", ""])
def test_a_rehearsal_checks_and_hashes_the_files_and_attaches_nothing(tmp_path, publish):
    release = Release(tmp_path, published("gdansk"))
    code, out, summary = release.upload(artifact("gdansk", "torun", version="v2"), publish)
    assert code == 0, out
    assert release.files() == published("gdansk")
    assert "nothing was attached" in out
    assert "### Rehearsal" in summary and "Attached to" not in summary and "| gdansk | " in summary


def test_a_file_that_arrives_damaged_replaces_nothing(tmp_path):
    release = Release(tmp_path, published("gdansk", "torun"))
    code, out, summary = release.upload(artifact("gdansk", "torun", version="v2"), fail_at=3, mode="garbled")  # the 3rd call is the upload
    assert code == 1 and "did not arrive whole" in out and summary == ""
    files = release.files()
    assert MARKER not in files and {n: files[n] for n in published("gdansk", "torun")} == published("gdansk", "torun")


def interrupted(cities: list[str]) -> dict[str, bytes]:
    """A release whose replacement stopped right after the first city's old file was deleted."""
    old, new = published(*cities), published(*cities, version="v2")
    del old[f"{cities[0]}.sqlite.gz"]
    return {**old, **{f"{n}.new": c for n, c in new.items()}, MARKER: b"run 1"}


@pytest.mark.parametrize("artifacts, code", [
    ({}, 1),  # no city built
    ({"torun.sqlite.gz": b"torun v3"}, 1),  # one city built: its artifact comes down without its folder
    ({**artifact("gdansk", "torun", version="v3"), "city-torun/extra": b"x"}, 1),
    (artifact("krakow", "lublin", version="v2"), 0),
])
def test_a_stopped_replacement_is_finished_whatever_the_next_run_built(tmp_path, artifacts, code):
    release = Release(tmp_path, interrupted(["gdansk", "torun"]))
    got, out, _ = release.upload(artifacts)
    assert got == code and "finishing the replacement" in out, out
    built = ["krakow", "lublin"] if code == 0 else []
    assert release.files() == published("gdansk", "torun", *built, version="v2")


@pytest.mark.parametrize("files", [{}, published("gdansk", "torun"), interrupted(["gdansk", "torun"]),
                                   {**published("gdansk"), "gdansk.sqlite.gz.new": b"half"}])
def test_a_rehearsal_never_changes_the_release(tmp_path, files):
    release = Release(tmp_path, files)
    code, out, _ = release.upload(artifact("gdansk", "torun", version="v3"), publish="false")
    assert code == 0, out
    assert release.files() == files


def test_a_replacement_stopped_at_any_call_loses_nothing_and_the_next_run_finishes_it(tmp_path):
    """Every call to gh is stopped in turn: before its effect, after it, and half way through an upload. At every stop
    each city still has one whole file. The next run, which builds another city only, ends with whole pairs, no
    temporary name, and the interrupted run's cities all old or all new."""
    old, new = published("gdansk", "torun"), published("gdansk", "torun", version="v2")
    whole = Release(tmp_path / "whole", old)
    assert whole.upload(artifact("gdansk", "torun", version="v2"))[0] == 0 and whole.files() == new
    calls = whole.state()["n"]

    def stop_at(mode: str, k: int) -> str:
        release = Release(tmp_path / f"{mode}{k}", old)
        code, out, summary = release.upload(artifact("gdansk", "torun", version="v2"), fail_at=k, mode=mode)
        if code == 0:  # not an upload (partial), or a rename that its second try finished
            assert release.files() == new and summary, (mode, k, out)
            return "went on"
        assert summary == "", (mode, k)
        have = {x["name"]: x for x in release.state()["assets"]}
        for c in ("gdansk", "torun"):
            x = have.get(f"{c}.sqlite.gz") or have[f"{c}.sqlite.gz.new"]
            assert x["state"] == "uploaded" and x["content"] in (f"{c} v1", f"{c} v2"), (mode, k, c)
        code, out, _ = release.upload(artifact("krakow", "lublin"))
        assert code == 0, (mode, k, out)
        rest = {n: x for n, x in release.files().items() if n not in published("krakow", "lublin")}
        assert rest in (old, new), (mode, k, sorted(rest))
        return "old" if rest == old else "new"

    with ThreadPoolExecutor(8) as pool:
        ends = list(pool.map(lambda x: stop_at(*x), [(m, k) for m in ("before", "after", "partial") for k in range(1, calls + 1)]))
    assert calls > 10 and {"old", "new", "went on"} == set(ends), (calls, ends)


@pytest.mark.parametrize("publish", ["true", "false"])
@pytest.mark.parametrize("artifacts", [
    {},                                                                      # no city built
    {"gdansk.sqlite.gz": b"x"},                                              # a lone artifact, unpacked flat
    {**artifact("gdansk"), **artifact("poland")},                            # not a city of the list
    {**artifact("gdansk"), "city-torun/krakow.sqlite.gz": b"x"},             # another city's file
    {**artifact("gdansk", "torun"), "city-torun/extra": b"x"},
    {**artifact("gdansk", "torun"), "city-torun/.hidden": b"x"},
    {**artifact("gdansk"), "city-torun/torun.sqlite.gz": b""},               # empty
    {**artifact("gdansk"), "other/torun.sqlite.gz": b"x"},
])
def test_anything_unexpected_among_the_artifacts_stops_the_run_before_the_upload(tmp_path, artifacts, publish):
    release = Release(tmp_path, published("gdansk"))
    code, out, summary = release.upload(artifacts, publish)
    assert code == 1 and "::error::" in out
    assert release.files() == published("gdansk") and summary == ""


def test_a_link_among_the_artifacts_stops_the_run_before_the_upload(tmp_path):
    release = Release(tmp_path)
    (tmp_path / "secret").write_text("x")
    (tmp_path / "run1" / "out" / "city-torun").mkdir(parents=True)
    (tmp_path / "run1" / "out" / "city-torun" / "torun.sqlite.gz").symlink_to(tmp_path / "secret")
    code, out, _ = release.upload(artifact("gdansk"))
    assert code == 1 and release.files() == {}, out


# ---- the published file that a build starts from -----------------------------------------------------

@pytest.mark.parametrize("files, code, found, says", [
    ({}, 0, None, "nothing is published yet"),
    (["torun.sqlite.gz"], 0, None, "::warning::gdansk has no published file"),
    (["gdansk.sqlite.gz", "gdansk.sqlite.gz.sha256"], 0, "gdansk.sqlite.gz", ""),
    # the waiting file is the one that this build's file will replace
    (["gdansk.sqlite.gz", "gdansk.sqlite.gz.new", MARKER], 0, "gdansk.sqlite.gz.new", "::warning::gdansk: an earlier upload stopped"),
    (["gdansk.sqlite.gz", "gdansk.sqlite.gz.new"], 0, "gdansk.sqlite.gz", ""),
    (["gdansk.sqlite.gz.new", MARKER], 0, "gdansk.sqlite.gz.new", "::warning::gdansk: an earlier upload stopped"),
    (["gdansk.sqlite.gz.new"], 0, None, "::warning::gdansk has no published file"),  # never checked: not used
    (["gdansk.sqlite.gz.sha256", "torun.sqlite.gz"], 1, None, "::error::gdansk.sqlite.gz is gone"),
])
def test_a_build_starts_from_the_published_file_or_says_why_not(tmp_path, files, code, found, says):
    release = Release(tmp_path / "release", {n: gzip.compress(n.encode()) for n in files})
    output = tmp_path / "output"
    got, out = release.run(START, tmp_path, CITY="gdansk", GITHUB_OUTPUT=str(output))
    assert got == code and says in out, out
    city = tmp_path / "data" / "cities" / "gdansk.sqlite"
    assert (city.read_text() if city.exists() else None) == found
    assert (output.read_text() if output.exists() else "") == ("found=yes\n" if found else "")


def test_a_half_sent_file_does_not_count_as_published(tmp_path):
    release = Release(tmp_path / "release", {"gdansk.sqlite.gz": gzip.compress(b"x"), "torun.sqlite.gz": gzip.compress(b"x")})
    assets = release.state()["assets"]
    assets[0]["state"] = "starter"
    release.save(assets)
    code, out = release.run(START, tmp_path, CITY="gdansk", GITHUB_OUTPUT=str(tmp_path / "output"))
    assert code == 0 and "::warning::gdansk has no published file" in out and not (tmp_path / "output").exists()


@pytest.mark.parametrize("fail_at", [1, 2])
def test_a_build_stops_when_the_release_or_the_file_cannot_be_read(tmp_path, fail_at):
    release = Release(tmp_path / "release", {"gdansk.sqlite.gz": gzip.compress(b"x")})
    code, _ = release.run(START, tmp_path, fail_at, "before", CITY="gdansk", GITHUB_OUTPUT=str(tmp_path / "output"))
    assert code != 0 and not (tmp_path / "output").exists()


def test_only_the_schedule_or_a_ticked_publish_on_main_attaches_files():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert ("PUBLISH: ${{ github.event_name == 'schedule' || (inputs.publish && github.ref == 'refs/heads/main') }}\n") in text
    assert re.search(r"^      publish:\n(?:        .*\n)*?        default: false$", text, re.MULTILINE)


def test_settings_that_the_scripts_rely_on():
    build, upload = WORKFLOW.read_text(encoding="utf-8").split("\n  upload:\n", 1)
    assert "\npermissions:\n  contents: read\n" in build and "contents: write" not in build  # third-party tools run there
    assert "\n    cache-mode: none\n" in build  # nor may they leave anything for a later run, a release for example
    assert "\nconcurrency: city-data\n" in build  # never two runs replacing files at once
    assert "fail-fast: false\n" in build and "if: ${{ !cancelled() }}\n" in upload  # one failed city does not stop the others
    assert "      contents: write" in upload and "actions/checkout" not in upload


def test_the_schedule_is_on_and_a_failed_scheduled_run_is_reported():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"^on:\n  schedule:\n    - cron: '\d+ \d+ \* \* 1,4'", text, re.MULTILINE)
    alarm = text.split("\n  alarm:\n", 1)[1]
    assert "needs: [build, upload]\n" in alarm and "    permissions:\n      issues: write\n" in alarm
    assert ("if: ${{ always() && github.event_name == 'schedule' && "
            "(needs.build.result != 'success' || needs.upload.result != 'success') }}\n") in alarm


def test_an_alarm_that_cannot_read_the_issues_fails(tmp_path):
    release = Release(tmp_path)
    code, _ = release.run(script_of("Report the failed run in an issue"), tmp_path, 1, "before", TITLE="T", BUILD="failure", UPLOAD="success")
    assert code != 0 and "said" not in release.state()


@pytest.mark.parametrize("issues, said", [
    ([], ["create", "--title", "T"]),
    ([{"number": 7, "title": "T, but another"}], ["create", "--title", "T"]),
    ([{"number": 7, "title": "another"}, {"number": 9, "title": "T"}], ["comment", "9"]),
])
def test_a_failed_scheduled_run_opens_one_issue_and_then_comments_on_it(tmp_path, issues, said):
    release = Release(tmp_path)
    state = release.state()
    (tmp_path / "state.json").write_text(json.dumps({**state, "issues": issues}))
    code, out = release.run(script_of("Report the failed run in an issue"), tmp_path, TITLE="T", BUILD="failure", UPLOAD="success")
    assert code == 0, out
    assert release.state()["said"][:len(said)] == said
    assert "gh issue list --app github-actions " in script_of("Report the failed run in an issue")  # not an outsider's issue
    body = release.state()["said"][-1]
    assert "Builds: failure. Upload: success." in body and "https://example.org/o/r/actions/runs/1" in body


def test_a_published_file_says_which_release_it_is_from():
    """The mark (`channel` in the file's meta) is how a server will tell a downloaded file from its user's own."""
    builds = re.findall(r"poland-transit-mcp build (.*)", WORKFLOW.read_text(encoding="utf-8").split("\n    steps:\n", 1)[1])
    assert builds == ["zakopane --download", "${{ matrix.city }} --download --channel data-latest"]


def test_the_build_job_checks_the_timetables_before_and_after_the_artifact():
    """The first check knows whether the city has a published file and comes before the artifact; the second does not,
    and comes after it, so a file with one bad timetable is attached and the job is red."""
    build = WORKFLOW.read_text(encoding="utf-8").split("\n  upload:\n", 1)[0]
    check = 'run: uv run python scripts/check_feeds.py "data/cities/$CITY.sqlite"'
    order = ["id: published\n", 'echo "found=yes" >> "$GITHUB_OUTPUT"\n',
             "PUBLISHED: ${{ steps.published.outputs.found }}\n", check + " ${PUBLISHED:+--published}\n",
             "uses: actions/upload-artifact@", check + "\n"]
    at = [build.find(text) for text in order]
    assert -1 not in at and at == sorted(at), dict(zip(order, at))


# ---- which files may be attached --------------------------------------------------------------------

TODAY = date(2026, 12, 22)
OK = {"key": "A", "name": "buses", "status": "ok", "end_date": 20270228}
ENDS_TODAY = {**OK, "end_date": 20261222}
ENDED = {**OK, "key": "M", "end_date": 20261221}
MISSING = {"key": "M", "name": "other buses", "status": "missing"}


@pytest.mark.parametrize("feeds, first, later", [
    ([OK], True, True),
    ([ENDS_TODAY], True, True),
    ([MISSING], False, False),
    ([ENDED], False, False),
    ([OK, MISSING], False, True),  # a first file must be complete; later the good feeds are still refreshed
    ([OK, ENDED], False, True),
    ([{**OK, "runs": 0}], False, False),
    ([OK, {**ENDED, "runs": 0}], False, True),  # bad twice over, but one timetable
    ([ENDED, MISSING], False, False),
    ([], False, False),
    (None, False, False),
])
def test_which_city_files_may_be_attached(feeds, first, later):
    assert check_feeds.verdict(feeds, published=False, today=TODAY)[0] is first
    assert check_feeds.verdict(feeds, published=True, today=TODAY)[0] is later


def test_the_check_reads_a_city_file_and_names_each_bad_timetable_on_one_line(tmp_path, capsys):
    path = tmp_path / "krakow.sqlite"
    broken = {**MISSING, "status": "broken (a\n::error::b)"}
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO meta VALUES ('feeds', ?)", [json.dumps([{**OK, "end_date": 29991231}, broken])])
    db.close()
    assert check_feeds.main([str(path)]) == 1
    assert check_feeds.main([str(path), "--published"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and lines[0].startswith("::error::krakow: ") and lines[1].startswith("::warning::krakow: ")
    assert check_feeds.main([str(tmp_path / "none.sqlite")]) == 1
