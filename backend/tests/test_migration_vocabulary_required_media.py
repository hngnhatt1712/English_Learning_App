"""Offline graph/DDL/preflight checks; DB semantics live in the PostgreSQL suite."""
import importlib.util
import io
import re
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from alembic import op
from tests.test_migration_vocabulary import migration_config

PREVIOUS = "f2b8d6a30c95"
REVISION = "a1c7e9d42b60"
SPRINT4_CONTENT = "34d4bbfb73c6"
SPRINT5_TABLES = {"activities", "questions", "vocabularies", "user_round_progress", "user_vocabulary_progress"}


def load_migration() -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / f"{REVISION}_require_vocabulary_phonetic_audio.py"
    spec = importlib.util.spec_from_file_location("migration_vocabulary_required_media", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_sql(direction: str) -> str:
    output = io.StringIO()
    ctx = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output})
    with Operations.context(ctx):
        getattr(load_migration(), direction)()
    return output.getvalue()


def test_required_media_revision_extends_vocabulary_progress() -> None:
    graph = ScriptDirectory.from_config(migration_config())
    assert graph.get_revision(REVISION).down_revision == PREVIOUS
    assert graph.get_revision("d9f3b7a12e64").down_revision == "c6e8a4b21d90"
    assert load_migration().down_revision == PREVIOUS


@pytest.mark.parametrize("direction, operation, columns", [
    ("upgrade", "SET", ["phonetic", "audio_url"]),
    ("downgrade", "DROP", ["audio_url", "phonetic"]),
])
def test_offline_sql_only_alters_two_nullabilities(direction, operation, columns) -> None:
    sql = render_sql(direction)
    assert re.findall(r"ALTER TABLE .*?;", sql) == [
        f"ALTER TABLE vocabularies ALTER COLUMN {column} {operation} NOT NULL;" for column in columns
    ]
    assert not re.search(r"\b(CREATE TABLE|DROP TABLE|UPDATE|INSERT|DELETE|TRUNCATE|DEFAULT)\b", sql)
    if direction == "upgrade":
        assert "Online data preflight required" in sql
        assert "NULL phonetic or audio_url" in sql


def test_preflight_checks_both_fields_before_any_alter(monkeypatch: pytest.MonkeyPatch) -> None:
    statements = []
    monkeypatch.setattr(op, "get_context", lambda: SimpleNamespace(as_sql=False))
    monkeypatch.setattr(op, "get_bind", lambda: SimpleNamespace(
        execute=lambda stmt: statements.append(str(stmt)) or SimpleNamespace(first=lambda: (1,)),
    ))
    monkeypatch.setattr(op, "alter_column", lambda *args, **kwargs: pytest.fail("ALTER before preflight passed"))
    with pytest.raises(RuntimeError, match="Supply real phonetic and audio media paths"):
        load_migration().upgrade()
    assert statements == ["SELECT 1 FROM vocabularies WHERE phonetic IS NULL OR audio_url IS NULL LIMIT 1"]
