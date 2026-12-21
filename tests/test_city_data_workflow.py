"""The city-data workflow keeps its city list twice: the build job's matrix and the upload job's "cities=" line.
The upload attaches only the cities of its own list, so the two must hold the same names."""
import re
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "city-data.yml"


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
