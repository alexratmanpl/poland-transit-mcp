"""The release workflow (.github/workflows/release.yml): what goes to PyPI is built from locked tools, without the shared
cache, and is complete. Its check before the upload is run here as the workflow has it."""
import os
import re
import shutil
import subprocess
import textwrap
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
SERVER = "poland_transit_mcp-0.5.7-py3-none-any.whl"
WHEELS = [f"poland_transit_mcp_engine-0.2.0-cp311-abi3-{p}.whl" for p in (
    "manylinux_2_17_x86_64", "manylinux_2_17_aarch64", "macosx_10_12_x86_64", "macosx_11_0_arm64", "win_amd64")]
SOURCE = "poland_transit_mcp_engine-0.2.0.tar.gz"


def test_no_job_uses_the_shared_cache():
    assert re.search(r"^cache-mode: none$", TEXT, re.MULTILINE) and TEXT.count("cache-mode:") == 1


def test_the_server_is_built_with_the_locked_build_backend():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["dependency-groups"]["build"] == project["build-system"]["requires"]
    locked = {p["name"] for p in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]}
    assert "hatchling" in locked
    builds = re.findall(r"uv build .*", TEXT)
    assert len(builds) == 1 and "--build-constraints" in builds[0] and "--require-hashes" in builds[0]


def test_publishing_needs_every_engine_job_when_the_engine_is_built():
    condition = " ".join(TEXT.split("\n  publish:\n", 1)[1].split("needs: [", 1)[0].split())
    jobs = " && ".join(f"needs.{j}.result == 'success'" for j in ("linux", "macos", "windows", "sdist"))
    assert f"(needs.engine.outputs.build == 'false' || ({jobs}))" in condition
    assert "needs.server.outputs.artifact != ''" in condition  # with no id the action downloads every artifact


@pytest.mark.parametrize("files, engine, ok", [
    ([SERVER], "false", True),
    ([SERVER, *WHEELS, SOURCE], "true", True),
    ([SERVER, *WHEELS[:2], *WHEELS[4:], SOURCE], "true", False),  # no macOS
    ([SERVER, *WHEELS], "true", False),
    ([SERVER], "true", False),
    ([*WHEELS, SOURCE], "true", False),  # no server
])
def test_an_incomplete_release_is_stopped_before_the_upload(tmp_path, files, engine, ok):
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    script = TEXT.split("- name: The tag matches the server's version, and a built engine is complete\n", 1)[1]
    script = textwrap.dedent(script.split("        run: |\n", 1)[1].split("\n      - uses:", 1)[0])
    for name in files:  # the server's package and the engine's files are downloaded to different folders
        folder = tmp_path / ("engine-dist" if "engine" in name else "dist")
        folder.mkdir(exist_ok=True)
        (folder / name).touch()
    (tmp_path / "dist").mkdir(exist_ok=True)
    r = subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "TAG": "v0.5.7", "ENGINE": engine})
    assert (r.returncode == 0) is ok, r.stdout + r.stderr


def test_the_server_package_is_the_one_its_job_made():
    """A job can replace or add an artifact by name: a server package among the engine's files is not uploaded."""
    publish = TEXT.split("\n  publish:\n", 1)[1]
    first, second = re.findall(r"download-artifact@.*?(?=\n      - )", publish, re.DOTALL)
    assert "artifact-ids: ${{ needs.server.outputs.artifact }}" in first and "path: dist\n" in first
    assert "path: engine-dist\n" in second and "if: needs.engine.outputs.build == 'true'" in second
    assert re.findall(r"cp (\S+) dist/", publish) == ["engine-dist/poland_transit_mcp_engine-*"]
    server = TEXT.split("\n  server:\n", 1)[1].split("\n  check:\n", 1)[0]
    assert "artifact: ${{ steps.upload.outputs.artifact-id }}" in server and "- id: upload\n" in server


def test_uv_is_a_fixed_version_with_a_checksum():
    assert TEXT.count("astral-sh/setup-uv@") == TEXT.count('version: "0.13.12"') == TEXT.count("require-checksums: true") == 2
