"""Load, check and export the content package on a random scratch schema.

Skipped unless ``ELA_RUN_DB_TESTS=1``. See ``tests/db_guard.py`` and ``tests/scratch_schema.py``.
"""
import copy
import os
import threading
import uuid

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("real-database tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from sqlalchemy import text

from app.seeds import content_package
from app.seeds.content_package import (
    PACKAGE_FILE,
    TABLES,
    Package,
    dump_package,
    main,
    read_package,
    read_tables,
)
from tests.scratch_schema import scratch_schema

PACKAGE = read_package(PACKAGE_FILE)
WORD_ID = PACKAGE.tables["vocabularies"][0]["id"]


@pytest.fixture(scope="module")
def schema():
    with scratch_schema("content_package") as created:
        yield created


@pytest.fixture
def engine(schema):
    yield schema.engine
    with schema.engine.begin() as conn:
        conn.execute(text(f"TRUNCATE users, {', '.join(TABLES)} CASCADE"))
        conn.execute(text("UPDATE alembic_version SET version_num = :head"), {"head": PACKAGE.revision})


def content(engine):
    with engine.connect() as conn:
        return read_tables(conn)


def execute(engine, statement, **values):
    with engine.begin() as conn:
        conn.execute(text(statement), values)


def add_user(engine):
    execute(engine, "INSERT INTO users (id, username, email, password_hash) VALUES (:id, 'u', 'u@example.test', 'x')",
            id=uuid.uuid4())


def is_empty(engine):
    return not any(content(engine).values())


def test_load_fills_an_empty_database_and_exports_the_same_package(engine, capsysbinary):
    assert main(["--load"], engine=engine) == 0
    assert content(engine) == PACKAGE.tables
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM users")) == 0
    capsysbinary.readouterr()
    assert main(["--export"], engine=engine) == 0
    assert capsysbinary.readouterr().out == dump_package(PACKAGE)


def test_second_load_writes_nothing(engine, monkeypatch, capsys):
    assert main(["--load"], engine=engine) == 0
    monkeypatch.setattr(content_package, "write_tables", lambda *_: pytest.fail("The second load must not write"))
    capsys.readouterr()
    assert main(["--load"], engine=engine) == 0
    output = capsys.readouterr()
    assert "already has content" in output.out and output.err == ""
    assert content(engine) == PACKAGE.tables


@pytest.mark.parametrize("mode", ["--load", "--check"])
def test_changed_row_is_kept_with_a_warning(engine, capsys, mode):
    main(["--load"], engine=engine)
    execute(engine, "UPDATE vocabularies SET meaning = 'edited by hand' WHERE id = :id", id=WORD_ID)
    before = content(engine)
    capsys.readouterr()
    assert main([mode], engine=engine) == 0
    output = capsys.readouterr()
    assert "vocabularies: package=90 database=90 missing=0 changed=1 extra=0" in output.out
    assert "WARNING" in output.err
    assert content(engine) == before


@pytest.mark.parametrize("mode", ["--load", "--check"])
def test_missing_row_is_reported_and_not_added(engine, capsys, mode):
    main(["--load"], engine=engine)
    question_id = PACKAGE.tables["questions"][0]["id"]
    execute(engine, "DELETE FROM questions WHERE id = :id", id=question_id)
    before = content(engine)
    capsys.readouterr()
    assert main([mode], engine=engine) == 1
    output = capsys.readouterr()
    assert "questions: package=774 database=773 missing=1 changed=0 extra=0" in output.out
    assert "INCOMPLETE" in output.err
    assert content(engine) == before


def test_database_with_only_levels_is_incomplete(engine, capsys):
    with engine.begin() as conn:
        content_package.write_tables(conn, {**{table: [] for table in TABLES}, "levels": PACKAGE.tables["levels"]})
    before = content(engine)
    assert main(["--load"], engine=engine) == 1
    assert "INCOMPLETE" in capsys.readouterr().err
    assert content(engine) == before


def test_failure_in_the_last_table_rolls_everything_back(engine, monkeypatch, capsys):
    tables = copy.deepcopy(PACKAGE.tables)
    question = next(row for row in tables["questions"] if row["activity_id"])
    question["activity_id"] = str(uuid.uuid4())
    monkeypatch.setattr(content_package, "read_package", lambda _path: Package(PACKAGE.revision, tables))
    assert main(["--load"], engine=engine) == 1
    # Only the error type: no SQL, parameters or connection details.
    assert capsys.readouterr().err == "ERROR: IntegrityError\n"
    assert is_empty(engine)


@pytest.mark.parametrize("mode", ["--load", "--check", "--export"])
def test_other_revision_is_refused(engine, capsysbinary, mode):
    execute(engine, "UPDATE alembic_version SET version_num = '000000000000'")
    assert main([mode], engine=engine) == 1
    output = capsysbinary.readouterr()
    assert output.out == b"" and b"REFUSED: Expected database revision" in output.err
    assert is_empty(engine)


def test_two_loads_at_once_keep_one_copy(engine, monkeypatch):
    both_read = threading.Barrier(2)

    def slow_read(conn):
        tables = read_tables(conn)
        try:
            # Without the lock both loaders meet here, each having seen an empty database.
            both_read.wait(timeout=1)
        except threading.BrokenBarrierError:
            pass
        return tables

    monkeypatch.setattr(content_package, "read_tables", slow_read)
    results = []
    threads = [threading.Thread(target=lambda: results.append(main(["--load"], engine=engine)), daemon=True)
               for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert results == [0, 0]
    assert content(engine) == PACKAGE.tables


def test_export_refuses_a_database_with_users(engine, capsysbinary):
    main(["--load"], engine=engine)
    add_user(engine)
    capsysbinary.readouterr()
    assert main(["--export"], engine=engine) == 1
    output = capsysbinary.readouterr()
    assert output.out == b"" and b"has users" in output.err


def test_export_refuses_an_empty_table(engine, capsysbinary):
    main(["--load"], engine=engine)
    execute(engine, "DELETE FROM questions")
    capsysbinary.readouterr()
    assert main(["--export"], engine=engine) == 1
    output = capsysbinary.readouterr()
    assert output.out == b"" and b"empty tables: questions" in output.err
