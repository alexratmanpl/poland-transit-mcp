"""The city-data workflow. It keeps its city list twice, the build job's matrix and the upload job's "cities=" line:
the upload attaches only the cities of its own list, so the two must hold the same names. Its upload script, the only
one with a write token, is run here as written in the workflow, with a stand-in for `gh`. And scripts/check_feeds.py
decides whether a city file with a bad timetable may be attached."""
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import textwrap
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

def upload_script() -> str:
    """The `run:` text of the step that attaches the files, as the workflow has it."""
    step = WORKFLOW.read_text(encoding="utf-8").split("- name: Attach to the data-latest release\n", 1)[1]
    body = step.split("        run: |\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


def run_upload(tmp_path, artifacts: dict[str, bytes], publish: str = "true", upload_exit: int = 0):
    """Runs the script on out/<path> files; returns (exit code, output, the arguments of the upload or None, summary)."""
    if not shutil.which("bash") or not shutil.which("sha256sum"):
        pytest.skip("needs bash and sha256sum")
    for name, content in artifacts.items():
        f = tmp_path / "out" / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(content)
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f'''#!/bin/sh
if [ "$2" = upload ]; then printf "%s\\n" "$@" > "{tmp_path}/upload.txt"; exit {upload_exit}; fi
''')
    gh.chmod(0o755)
    summary = tmp_path / "summary.md"
    env = {**os.environ, "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}", "PUBLISH": publish,
           "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_SHA": "abc", "GITHUB_SERVER_URL": "https://example.org",
           "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "1"}
    r = subprocess.run(["bash", "-e", "-c", upload_script()], cwd=tmp_path, env=env, capture_output=True, text=True)
    uploaded = tmp_path / "upload.txt"
    return (r.returncode, r.stdout + r.stderr, uploaded.read_text().split() if uploaded.exists() else None,
            summary.read_text() if summary.exists() else "")


def artifact(*cities: str) -> dict[str, bytes]:
    return {f"city-{c}/{c}.sqlite.gz": c.encode() for c in cities}


def test_a_run_with_publish_attaches_every_city_with_its_hash(tmp_path):
    cities = city_lists(WORKFLOW.read_text(encoding="utf-8"))[1]
    code, out, uploaded, summary = run_upload(tmp_path, artifact(*cities))
    assert code == 0, out
    assert uploaded == ["release", "upload", "data-latest", *(f"out/city-{c}/{c}.sqlite.gz" for c in sorted(cities)),
                        *(f"sums/{c}.sqlite.gz.sha256" for c in sorted(cities)), "--clobber"]
    assert "### Attached to data-latest" in summary and summary.count(".sqlite") == 0


@pytest.mark.parametrize("publish", ["false", ""])
def test_a_rehearsal_checks_and_hashes_the_files_and_attaches_nothing(tmp_path, publish):
    code, out, uploaded, summary = run_upload(tmp_path, artifact("gdansk", "torun"), publish)
    assert code == 0, out
    assert uploaded is None
    assert "nothing was attached" in out
    assert "### Rehearsal" in summary and "Attached to" not in summary and "| gdansk | " in summary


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
    code, out, uploaded, summary = run_upload(tmp_path, artifacts, publish)
    assert code == 1 and "::error::" in out
    assert uploaded is None and summary == ""


def test_a_link_among_the_artifacts_stops_the_run_before_the_upload(tmp_path):
    (tmp_path / "secret").write_text("x")
    (tmp_path / "out" / "city-torun").mkdir(parents=True)
    (tmp_path / "out" / "city-torun" / "torun.sqlite.gz").symlink_to(tmp_path / "secret")
    code, out, uploaded, _ = run_upload(tmp_path, artifact("gdansk"))
    assert code == 1 and uploaded is None, out


def test_a_failed_upload_fails_the_run_and_writes_no_summary(tmp_path):
    code, _, uploaded, summary = run_upload(tmp_path, artifact("gdansk", "torun"), upload_exit=1)
    assert code == 1 and uploaded and summary == ""


def test_only_a_ticked_publish_or_the_schedule_attaches_files():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "PUBLISH: ${{ github.event_name == 'schedule' || inputs.publish }}" in text
    assert re.search(r"^      publish:\n(?:        .*\n)*?        default: false$", text, re.MULTILINE)
    commands = [line for line in text.splitlines() if re.match(r"\s*gh release upload\b", line)]
    assert len(commands) == 1, f"one upload command, inside the PUBLISH condition, expected: {commands}"


def test_the_build_job_checks_the_timetables_before_and_after_the_artifact():
    """The first check knows whether the city has a published file and comes before the artifact; the second does not,
    and comes after it, so a file with one bad timetable is attached and the job is red."""
    build = WORKFLOW.read_text(encoding="utf-8").split("\n  upload:\n", 1)[0]
    check = 'run: uv run python scripts/check_feeds.py "data/cities/$CITY.sqlite"'
    order = ["id: published\n", 'gunzip -f "data/cities/$CITY.sqlite.gz"\n            echo "found=yes" >> "$GITHUB_OUTPUT"\n',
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
