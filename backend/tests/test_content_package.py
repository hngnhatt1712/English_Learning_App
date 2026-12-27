"""The committed content package: integrity, Alembic revision, row counts and media files. No database."""
import json
import re

import pytest

from app.seeds import content_package
from app.seeds.content_package import (
    PACKAGE_FILE,
    TABLES,
    PackageError,
    compare,
    read_package,
)
from app.seeds.content_seed import get_head_revision
from app.seeds.sprint5_seed import STATIC_ROOT

ROW_COUNTS = {
    "levels": 3, "topics": 9, "lessons": 9, "activities": 45,
    "vocabularies": 90, "grammar_lessons": 6, "questions": 774,
}


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def test_committed_package_is_intact_and_current():
    package = read_package(PACKAGE_FILE)
    assert {table: len(rows) for table, rows in package.tables.items()} == ROW_COUNTS
    assert tuple(ROW_COUNTS) == TABLES
    assert package.revision == get_head_revision(), (
        "Migrations changed: run scripts/build_content_package.py --write"
    )


def test_every_media_path_has_a_file():
    paths = {
        path for text in strings(read_package(PACKAGE_FILE).tables)
        for path in re.findall(r"media/[^\s\"'()<>]+", text)
    }
    # Compare names, not Path.exists(): Windows ignores letter case, the Linux image does not.
    files = {file.relative_to(STATIC_ROOT).as_posix() for file in (STATIC_ROOT / "media").rglob("*") if file.is_file()}
    assert len(paths) > 100
    assert paths - files == set()


def test_changed_value_is_refused(tmp_path):
    document = json.loads(PACKAGE_FILE.read_text(encoding="utf-8"))
    document["tables"]["vocabularies"][0]["meaning"] += "!"
    damaged = tmp_path / "package.json"
    damaged.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PackageError, match="sha256"):
        read_package(damaged)


@pytest.mark.parametrize("content", ["", "{", "[]", "{}", '{"revision": "x", "sha256": "x", "tables": {}}'])
def test_malformed_package_is_refused(tmp_path, content):
    damaged = tmp_path / "package.json"
    damaged.write_text(content, encoding="utf-8")
    with pytest.raises(PackageError):
        read_package(damaged)


def test_crlf_checkout_is_accepted(tmp_path):
    lf = PACKAGE_FILE.read_bytes().replace(b"\r\n", b"\n")
    checkout = tmp_path / "package.json"
    checkout.write_bytes(lf.replace(b"\n", b"\r\n"))
    package = read_package(checkout)
    assert package == read_package(PACKAGE_FILE)
    assert content_package.dump_package(package) == lf


def test_compare_counts_missing_changed_and_extra_rows():
    empty = {table: [] for table in TABLES}
    expected = {**empty, "levels": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}, {"id": "c", "name": "C"}]}
    actual = {**empty, "levels": [{"id": "b", "name": "B"}, {"id": "c", "name": "?"}, {"id": "d", "name": "D"}]}
    item = compare(expected, actual)["levels"]
    assert (item.package, item.database, item.missing, item.changed, item.extra) == (3, 3, 1, 1, 1)
