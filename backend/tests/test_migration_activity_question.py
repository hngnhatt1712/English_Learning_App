"""Migration graph, PostgreSQL DDL parity and scoped downgrade checks (offline)."""
import importlib.util
import io
import re
from pathlib import Path
from types import ModuleType

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Table
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.database.base import Base
from app.models.activity import Activity
from app.models.question import Question

PREVIOUS = "7f4a19c8e201"
REVISION = "c6e8a4b21d90"
BACKEND = Path(__file__).resolve().parents[1]


def migration_config() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    return cfg


def load_migration() -> ModuleType:
    path = BACKEND / "alembic" / "versions" / f"{REVISION}_create_activities_questions.py"
    spec = importlib.util.spec_from_file_location("migration_activities_questions", path)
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
    return {
        re.sub(r"\s+", " ", line).strip().rstrip(";,")
        for line in value.splitlines() if line.strip()
    }


def test_revision_extends_single_previous_head() -> None:
    script = ScriptDirectory.from_config(migration_config())
    assert len(script.get_heads()) == 1
    assert REVISION in {item.revision for item in script.walk_revisions()}
    assert load_migration().down_revision == PREVIOUS
    assert script.get_revision(REVISION).down_revision == PREVIOUS


def test_upgrade_matches_model_ddl_including_checks_and_indexes() -> None:
    sql = render_sql("upgrade")
    dialect = postgresql.dialect()
    for model in (Activity, Question):
        table = model.__table__
        assert isinstance(table, Table)
        # This revision intentionally predates the Grammar FK added in Sprint 9.
        expected = str(CreateTable(table, include_foreign_key_constraints=[
            fk for fk in table.foreign_key_constraints
            if not any(item.target_fullname == "grammar_lessons.id" for item in fk.elements)
        ]).compile(dialect=dialect))
        # Whitespace only: SQL types, nullability, expressions, FK rules must all match.
        block = re.search(rf"CREATE TABLE {model.__tablename__} \(.*?\n\);", sql, re.DOTALL)
        assert block is not None
        # Constraint order has no meaning; compare individual DDL lines instead.
        assert _ddl_lines(block.group()) == _ddl_lines(expected)
        for index in table.indexes:
            assert str(CreateIndex(index).compile(dialect=dialect)) + ";" in sql


def test_upgrade_only_creates_new_tables_and_required_indexes() -> None:
    sql = render_sql("upgrade")
    assert sql.index("CREATE TABLE activities") < sql.index("CREATE TABLE questions")
    assert set(re.findall(r"CREATE TABLE (\w+)", sql)) == {"activities", "questions"}
    assert set(re.findall(r"CREATE INDEX (\w+)", sql)) == {
        "ix_questions_activity_id", "ix_questions_topic_id", "ix_questions_grammar_lesson_id",
    }
    assert not re.search(r"\b(ALTER|DROP|INSERT|UPDATE|TRUNCATE)\b", sql)
    assert "CREATE TYPE" not in sql
    assert "REFERENCES grammar_lessons" not in sql
    assert "payload JSONB NOT NULL" in sql
    for identifier in re.findall(r"(?:CONSTRAINT|CREATE INDEX) (\w+)", sql):
        assert len(identifier) <= 63
        assert "_ck_" not in identifier.removeprefix("ck_")


def test_downgrade_only_drops_new_tables_in_reverse_order() -> None:
    sql = render_sql("downgrade")
    assert sql.index("DROP INDEX") < sql.index("DROP TABLE questions") < sql.index("DROP TABLE activities")
    assert set(re.findall(r"DROP TABLE (\w+)", sql)) == {"questions", "activities"}
    assert "CASCADE" not in sql
    assert "SELECT" not in sql


@pytest.mark.parametrize("non_empty", ["questions", "activities"])
def test_downgrade_refuses_nonempty_content(monkeypatch: pytest.MonkeyPatch, non_empty: str) -> None:
    from types import SimpleNamespace

    from alembic import op

    module = load_migration()
    monkeypatch.setattr(op, "get_context", lambda: SimpleNamespace(as_sql=False))
    monkeypatch.setattr(op, "get_bind", lambda: SimpleNamespace(
        execute=lambda statement: SimpleNamespace(
            first=lambda: (1,) if str(statement) == f"SELECT 1 FROM {non_empty} LIMIT 1" else None,
        ),
    ))
    with pytest.raises(RuntimeError, match=f"non-empty table {non_empty}"):
        module.downgrade()
