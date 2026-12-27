"""UserVocabularyProgress Alembic graph, scoped DDL and guard tests (offline)."""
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
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from tests.schema_history import metadata_at

PREVIOUS = "e4a7c9b20f16"
REVISION = "f2b8d6a30c95"
BACKEND = Path(__file__).resolve().parents[1]


def migration_config() -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    return config


def load_migration() -> ModuleType:
    path = BACKEND / "alembic" / "versions" / f"{REVISION}_create_user_vocabulary_progress.py"
    spec = importlib.util.spec_from_file_location("migration_vocabulary_progress", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def render_sql(direction: str) -> str:
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={
        "as_sql": True, "output_buffer": buffer, "target_metadata": Base.metadata,
    })
    with Operations.context(context):
        getattr(load_migration(), direction)()
    return buffer.getvalue()


def _lines(value: str) -> set[str]:
    return {re.sub(r"\s+", " ", line).strip().rstrip(";,") for line in value.splitlines() if line.strip()}


def test_single_head_extends_previous_revision() -> None:
    script = ScriptDirectory.from_config(migration_config())
    assert len(script.get_heads()) == 1
    assert REVISION in {item.revision for item in script.walk_revisions()}
    assert load_migration().down_revision == PREVIOUS
    assert script.get_revision(REVISION).down_revision == PREVIOUS


def test_postgresql_ddl_matches_model_and_does_not_mutate_old_tables() -> None:
    sql = render_sql("upgrade")
    block = re.search(r"CREATE TABLE user_vocabulary_progress \(.*?\n\);", sql, re.DOTALL)
    assert block is not None
    table = metadata_at(REVISION).tables["user_vocabulary_progress"]
    assert _lines(block.group()) == _lines(str(CreateTable(table).compile(dialect=postgresql.dialect())))
    for index in table.indexes:
        assert str(CreateIndex(index).compile(dialect=postgresql.dialect())) + ";" in sql
    assert set(re.findall(r"CREATE TABLE (\w+)", sql)) == {"user_vocabulary_progress"}
    assert not re.search(r"\b(ALTER|INSERT|UPDATE|DROP|TRUNCATE)\b", sql)
    assert "CREATE TYPE" not in sql and "CREATE TRIGGER" not in sql
    assert "ease_factor NUMERIC DEFAULT 2.5 NOT NULL" in sql
    assert "TIMESTAMP WITH TIME ZONE" in sql


def test_downgrade_removes_only_own_table_and_index() -> None:
    sql = render_sql("downgrade")
    assert sql.index("DROP INDEX ix_user_vocabulary_progress_vocabulary_id") < sql.index("DROP TABLE user_vocabulary_progress")
    assert set(re.findall(r"DROP TABLE (\w+)", sql)) == {"user_vocabulary_progress"}
    assert "CASCADE" not in sql and "SELECT" not in sql


def test_online_guard_precedes_any_schema_mutation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(op, "get_context", lambda: SimpleNamespace(as_sql=False))
    monkeypatch.setattr(op, "get_bind", lambda: SimpleNamespace(
        execute=lambda statement: SimpleNamespace(first=lambda: (1,)),
    ))
    def refuse_mutation(*args, **kwargs):
        pytest.fail("downgrade mutated schema before checking existing progress")
    monkeypatch.setattr(op, "drop_index", refuse_mutation)
    monkeypatch.setattr(op, "drop_table", refuse_mutation)
    with pytest.raises(RuntimeError, match="non-empty table user_vocabulary_progress"):
        load_migration().downgrade()
