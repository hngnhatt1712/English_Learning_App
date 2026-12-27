"""Offline migration graph, PostgreSQL DDL parity and downgrade guard tests."""
import importlib.util
import io
import re
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from alembic import op
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.database.base import Base
from sqlalchemy import Table
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable
from tests.schema_history import metadata_at

PREVIOUS = "c6e8a4b21d90"
REVISION = "d9f3b7a12e64"
BACKEND = Path(__file__).resolve().parents[1]


def migration_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def load_migration() -> ModuleType:
    path = BACKEND / "alembic" / "versions" / f"{REVISION}_create_vocabularies.py"
    spec = importlib.util.spec_from_file_location("migration_vocabularies", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_sql(direction: str) -> str:
    buffer = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": buffer, "target_metadata": Base.metadata},
    )
    with Operations.context(context):
        getattr(load_migration(), direction)()
    return buffer.getvalue()


def _ddl_lines(value: str) -> set[str]:
    return {re.sub(r"\s+", " ", line).strip().rstrip(";,") for line in value.splitlines() if line.strip()}


def test_migration_extends_actual_previous_head() -> None:
    script = ScriptDirectory.from_config(migration_config())
    assert len(script.get_heads()) == 1
    assert REVISION in {item.revision for item in script.walk_revisions()}
    assert load_migration().down_revision == PREVIOUS
    assert script.get_revision(REVISION).down_revision == PREVIOUS


def test_create_revision_keeps_historical_nullable_and_only_adds_required_topic_key() -> None:
    sql = render_sql("upgrade")
    table = metadata_at(REVISION).tables["vocabularies"]
    assert isinstance(table, Table)
    block = re.search(r"CREATE TABLE vocabularies \(.*?\n\);", sql, re.DOTALL)
    assert block is not None
    assert _ddl_lines(block.group()) == _ddl_lines(str(CreateTable(table).compile(dialect=postgresql.dialect())))
    for index in table.indexes:
        assert str(CreateIndex(index).compile(dialect=postgresql.dialect())) + ";" in sql
    key = "ALTER TABLE topics ADD CONSTRAINT uq_topics_id_level_id UNIQUE (id, level_id);"
    assert sql.index(key) < sql.index("CREATE TABLE vocabularies")
    assert set(re.findall(r"CREATE TABLE (\w+)", sql)) == {"vocabularies"}
    assert re.findall(r"ALTER TABLE .*?;", sql) == [key]
    assert not re.search(r"\b(DROP|UPDATE|INSERT|TRUNCATE)\b", sql)
    assert "CREATE TYPE" not in sql and "CREATE EXTENSION" not in sql
    assert "phonetic TEXT," in sql and "audio_url TEXT," in sql


def test_downgrade_drops_only_owned_objects_in_dependency_order() -> None:
    sql = render_sql("downgrade")
    assert sql.index("DROP INDEX") < sql.index("DROP TABLE vocabularies") < sql.index("ALTER TABLE topics")
    assert re.findall(r"ALTER TABLE .*?;", sql) == ["ALTER TABLE topics DROP CONSTRAINT uq_topics_id_level_id;"]
    assert set(re.findall(r"DROP TABLE (\w+)", sql)) == {"vocabularies"}
    assert "CASCADE" not in sql and "SELECT" not in sql


def test_online_downgrade_refuses_nonempty_content(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(op, "get_context", lambda: SimpleNamespace(as_sql=False))
    monkeypatch.setattr(op, "get_bind", lambda: SimpleNamespace(
        execute=lambda statement: SimpleNamespace(first=lambda: (1,)),
    ))
    with pytest.raises(RuntimeError, match="non-empty table vocabularies"):
        load_migration().downgrade()
