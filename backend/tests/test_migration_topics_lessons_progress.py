"""Offline tests for the topics, lessons, and user_topic_progress Alembic migration."""
import importlib.util
import io
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Table
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from alembic import op
from app.database.base import Base
from app.models.lesson import Lesson
from app.models.progress import UserTopicProgress
from app.models.topic import Topic

PREV_HEAD = "3d8b5c4e9123"
BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_INI_PATH = BACKEND_DIR / "alembic.ini"
ALEMBIC_DIR = BACKEND_DIR / "alembic"
VERSIONS_DIR = ALEMBIC_DIR / "versions"


def _find_migration_path() -> Path:
    matches = sorted(VERSIONS_DIR.glob("*_create_topics_lessons_user_topic_progress.py"))
    assert len(matches) == 1, f"Expected exactly 1 migration file, found: {matches}"
    return matches[0]


def _load_migration_module() -> ModuleType:
    path = _find_migration_path()
    spec = importlib.util.spec_from_file_location("migration_topics_lessons_progress", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _get_script_directory() -> ScriptDirectory:
    cfg = Config(str(ALEMBIC_INI_PATH))
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    return ScriptDirectory.from_config(cfg)


def _render_offline_sql(direction: str) -> str:
    module = _load_migration_module()
    buffer = io.StringIO()
    ctx = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": buffer, "target_metadata": Base.metadata},
    )
    with Operations.context(ctx):
        if direction == "upgrade":
            module.upgrade()
        elif direction == "downgrade":
            module.downgrade()
        else:
            raise ValueError(f"Unsupported direction: {direction}")
    return buffer.getvalue()


def _extract_table_block(sql: str, table_name: str) -> str:
    pattern = rf"CREATE TABLE {re.escape(table_name)}\s*\((.*?)\)\s*;"
    match = re.search(pattern, sql, flags=re.DOTALL)
    assert match is not None, f"CREATE TABLE {table_name} block not found in SQL"
    return match.group(1)


def _extract_table_columns(sql: str, table_name: str) -> set[str]:
    block = _extract_table_block(sql, table_name)
    cols: set[str] = set()
    for raw_line in block.splitlines():
        line = raw_line.strip().rstrip(",")
        if not line or line.startswith("CONSTRAINT "):
            continue
        col_name = line.split()[0]
        cols.add(col_name)
    return cols


def _table(model: type[Base]) -> Table:
    tbl = model.__table__
    assert isinstance(tbl, Table)
    return tbl


# ---------------------------------------------------------------------------
# Chain tests
# ---------------------------------------------------------------------------


def test_migration_is_single_head() -> None:
    module = _load_migration_module()
    script_dir = _get_script_directory()
    assert len(script_dir.get_heads()) == 1
    assert script_dir.get_revision(module.revision) is not None


def test_migration_down_revision_is_previous_head() -> None:
    module = _load_migration_module()
    assert module.down_revision == PREV_HEAD


# ---------------------------------------------------------------------------
# Upgrade tests
# ---------------------------------------------------------------------------


def test_upgrade_creates_three_tables_in_dependency_order() -> None:
    sql = _render_offline_sql("upgrade")
    pos_topics = sql.index("CREATE TABLE topics")
    pos_lessons = sql.index("CREATE TABLE lessons")
    pos_progress = sql.index("CREATE TABLE user_topic_progress")
    assert pos_topics < pos_lessons < pos_progress


def test_upgrade_topics_columns_and_defaults() -> None:
    sql = _render_offline_sql("upgrade")
    block = _extract_table_block(sql, "topics")
    assert "id UUID NOT NULL" in block
    assert "level_id UUID NOT NULL" in block
    assert "name VARCHAR(100) NOT NULL" in block
    assert "description TEXT" in block
    assert "description TEXT NOT NULL" not in block
    assert "order_index INTEGER NOT NULL" in block
    assert "theme_key VARCHAR(50) DEFAULT 'default' NOT NULL" in block


def test_upgrade_lessons_columns() -> None:
    sql = _render_offline_sql("upgrade")
    block = _extract_table_block(sql, "lessons")
    assert "id UUID NOT NULL" in block
    assert "topic_id UUID NOT NULL" in block
    assert "title VARCHAR(100) NOT NULL" in block
    assert "description TEXT" in block
    assert "description TEXT NOT NULL" not in block
    assert "order_index INTEGER NOT NULL" in block


def test_upgrade_progress_columns_and_defaults() -> None:
    sql = _render_offline_sql("upgrade")
    block = _extract_table_block(sql, "user_topic_progress")
    assert "user_id UUID NOT NULL" in block
    assert "topic_id UUID NOT NULL" in block
    assert "status VARCHAR(20) NOT NULL" in block
    assert "status VARCHAR(20) DEFAULT" not in block
    assert "stars INTEGER DEFAULT 0 NOT NULL" in block
    assert "updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL" in block


def test_upgrade_constraint_and_index_names_exact() -> None:
    sql = _render_offline_sql("upgrade")
    constraints = set(re.findall(r"CONSTRAINT\s+(\w+)", sql))
    indexes = set(re.findall(r"CREATE INDEX\s+(\w+)", sql))

    expected_constraints = {
        "pk_topics",
        "fk_topics_level_id_levels",
        "uq_topics_level_id_order_index",
        "ck_topics_order_index_positive",
        "pk_lessons",
        "fk_lessons_topic_id_topics",
        "uq_lessons_topic_id_order_index",
        "ck_lessons_order_index_positive",
        "pk_user_topic_progress",
        "fk_user_topic_progress_user_id_users",
        "fk_user_topic_progress_topic_id_topics",
        "ck_user_topic_progress_status_valid",
        "ck_user_topic_progress_stars_range",
    }
    expected_indexes = {"ix_user_topic_progress_topic_id"}

    assert constraints == expected_constraints
    assert indexes == expected_indexes
    for name in constraints:
        assert not name.startswith("ck_topics_ck_")
        assert not name.startswith("ck_lessons_ck_")
        assert not name.startswith("ck_user_topic_progress_ck_")


def test_upgrade_foreign_key_actions() -> None:
    sql = _render_offline_sql("upgrade")
    assert len(re.findall(r"ON DELETE RESTRICT", sql)) == 3
    assert len(re.findall(r"ON DELETE CASCADE", sql)) == 1
    assert (
        "CONSTRAINT fk_user_topic_progress_user_id_users "
        "FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE"
    ) in sql


def test_upgrade_primary_key_of_progress_is_composite() -> None:
    sql = _render_offline_sql("upgrade")
    block = _extract_table_block(sql, "user_topic_progress")
    assert "CONSTRAINT pk_user_topic_progress PRIMARY KEY (user_id, topic_id)" in block


def test_upgrade_check_expressions() -> None:
    sql = _render_offline_sql("upgrade")
    assert "CONSTRAINT ck_topics_order_index_positive CHECK (order_index >= 1)" in sql
    assert "CONSTRAINT ck_lessons_order_index_positive CHECK (order_index >= 1)" in sql
    assert (
        "CONSTRAINT ck_user_topic_progress_status_valid "
        "CHECK (status IN ('locked', 'unlocked', 'completed'))"
    ) in sql
    assert (
        "CONSTRAINT ck_user_topic_progress_stars_range "
        "CHECK (stars >= 0 AND stars <= 15)"
    ) in sql


def test_upgrade_has_no_destructive_or_data_statements() -> None:
    sql = _render_offline_sql("upgrade").upper()
    for kw in ("DROP ", "TRUNCATE ", "INSERT ", "UPDATE ", "ALTER TABLE"):
        assert kw not in sql
    assert re.search(r"(?<!ON )\bDELETE\b", sql) is None


# ---------------------------------------------------------------------------
# Downgrade tests
# ---------------------------------------------------------------------------


def test_downgrade_drops_in_reverse_order() -> None:
    sql = _render_offline_sql("downgrade")
    pos_idx = sql.index("DROP INDEX ix_user_topic_progress_topic_id")
    pos_progress = sql.index("DROP TABLE user_topic_progress")
    pos_lessons = sql.index("DROP TABLE lessons")
    pos_topics = sql.index("DROP TABLE topics")
    assert pos_idx < pos_progress < pos_lessons < pos_topics


def test_downgrade_has_no_cascade_keyword() -> None:
    sql = _render_offline_sql("downgrade")
    assert "CASCADE" not in sql.upper()


def test_downgrade_offline_skips_guard_queries() -> None:
    sql = _render_offline_sql("downgrade")
    assert "SELECT 1 FROM" not in sql.upper()


def test_upgrade_and_downgrade_touch_same_tables() -> None:
    up_sql = _render_offline_sql("upgrade")
    down_sql = _render_offline_sql("downgrade")
    created = set(re.findall(r"CREATE TABLE\s+(\w+)", up_sql))
    dropped = set(re.findall(r"DROP TABLE\s+(\w+)", down_sql))
    assert created == dropped == {"topics", "lessons", "user_topic_progress"}


# ---------------------------------------------------------------------------
# Guard tests
# ---------------------------------------------------------------------------


class _FakeResult:
    def __init__(self, row: tuple[int] | None) -> None:
        self._row = row

    def first(self) -> tuple[int] | None:
        return self._row


class _FakeBind:
    def __init__(self, non_empty_table: str | None) -> None:
        self._non_empty_table = non_empty_table

    def execute(self, statement: Any) -> _FakeResult:
        sql_text = str(statement)
        if self._non_empty_table is not None and f"FROM {self._non_empty_table} " in sql_text:
            return _FakeResult((1,))
        return _FakeResult(None)


class _FakeOnlineContext:
    as_sql = False


@pytest.mark.parametrize("non_empty_table", ["user_topic_progress", "lessons", "topics"])
def test_guard_raises_when_any_table_not_empty(
    monkeypatch: pytest.MonkeyPatch, non_empty_table: str
) -> None:
    module = _load_migration_module()
    monkeypatch.setattr(op, "get_context", lambda: _FakeOnlineContext())
    monkeypatch.setattr(op, "get_bind", lambda: _FakeBind(non_empty_table))

    with pytest.raises(RuntimeError) as exc_info:
        module.downgrade()

    assert non_empty_table in str(exc_info.value)


def test_guard_passes_when_all_tables_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_migration_module()
    dropped_indexes: list[tuple[str, str | None]] = []
    dropped_tables: list[str] = []

    monkeypatch.setattr(op, "get_context", lambda: _FakeOnlineContext())
    monkeypatch.setattr(op, "get_bind", lambda: _FakeBind(None))
    monkeypatch.setattr(op, "f", lambda name: name)
    monkeypatch.setattr(
        op,
        "drop_index",
        lambda name, table_name=None: dropped_indexes.append((name, table_name)),
    )
    monkeypatch.setattr(op, "drop_table", lambda name: dropped_tables.append(name))

    module.downgrade()

    assert dropped_indexes == [("ix_user_topic_progress_topic_id", "user_topic_progress")]
    assert dropped_tables == ["user_topic_progress", "lessons", "topics"]


def test_guard_statements_are_fixed_text() -> None:
    module = _load_migration_module()
    rendered = [(name, str(stmt)) for name, stmt in module._GUARD_STATEMENTS]
    assert rendered == [
        ("user_topic_progress", "SELECT 1 FROM user_topic_progress LIMIT 1"),
        ("lessons", "SELECT 1 FROM lessons LIMIT 1"),
        ("topics", "SELECT 1 FROM topics LIMIT 1"),
    ]


# ---------------------------------------------------------------------------
# Model parity tests
# ---------------------------------------------------------------------------


def test_migration_columns_match_models() -> None:
    sql = _render_offline_sql("upgrade")
    for model in (Topic, Lesson, UserTopicProgress):
        table = _table(model)
        sql_cols = _extract_table_columns(sql, table.name)
        model_cols = set(table.columns.keys())
        assert sql_cols == model_cols


def test_migration_constraint_names_match_models_ddl() -> None:
    up_sql = _render_offline_sql("upgrade")
    mig_constraints = set(re.findall(r"CONSTRAINT\s+(\w+)", up_sql))
    mig_indexes = set(re.findall(r"CREATE INDEX\s+(\w+)", up_sql))

    model_constraints: set[str] = set()
    model_indexes: set[str] = set()
    dialect = postgresql.dialect()

    for model in (Topic, Lesson, UserTopicProgress):
        table = _table(model)
        ddl = str(CreateTable(table).compile(dialect=dialect))
        model_constraints.update(re.findall(r"CONSTRAINT\s+(\w+)", ddl))
        for idx in table.indexes:
            idx_ddl = str(CreateIndex(idx).compile(dialect=dialect))
            model_indexes.update(re.findall(r"CREATE INDEX\s+(\w+)", idx_ddl))

    # This historical revision predates Vocabulary's referenced composite key.
    assert "uq_topics_id_level_id" in model_constraints
    assert mig_constraints == model_constraints - {"uq_topics_id_level_id"}
    assert mig_indexes == model_indexes


def test_migration_foreign_key_actions_match_models() -> None:
    up_sql = _render_offline_sql("upgrade")
    pattern = re.compile(
        r"CONSTRAINT\s+(fk_\w+)\s+FOREIGN KEY\([^)]+\)\s+REFERENCES\s+\w+\s*\([^)]+\)\s+ON DELETE\s+(\w+)"
    )
    mig_fks = dict(pattern.findall(up_sql))

    model_fks: dict[str, str] = {}
    for model in (Topic, Lesson, UserTopicProgress):
        table = _table(model)
        for col in table.columns:
            for fk in col.foreign_keys:
                assert fk.constraint is not None and fk.constraint.name is not None
                assert fk.ondelete is not None
                model_fks[str(fk.constraint.name)] = fk.ondelete

    assert mig_fks == model_fks


# ---------------------------------------------------------------------------
# Safety tests
# ---------------------------------------------------------------------------


def test_identifier_lengths_within_postgresql_limit() -> None:
    up_sql = _render_offline_sql("upgrade")
    identifiers: set[str] = set()
    identifiers.update(re.findall(r"CREATE TABLE\s+(\w+)", up_sql))
    identifiers.update(re.findall(r"CONSTRAINT\s+(\w+)", up_sql))
    identifiers.update(re.findall(r"CREATE INDEX\s+(\w+)", up_sql))
    for table_name in ("topics", "lessons", "user_topic_progress"):
        identifiers.update(_extract_table_columns(up_sql, table_name))

    assert len(identifiers) > 0
    for ident in identifiers:
        assert len(ident) <= 63


def test_migration_module_has_no_forbidden_constructs() -> None:
    source = _find_migration_path().read_text(encoding="utf-8")
    for forbidden in (
        "print(",
        "eval(",
        "exec(",
        "subprocess",
        "os.system",
        "from alembic import context",
    ):
        assert forbidden not in source

    assert re.search(r"DROP\b.*?\bCASCADE", source, flags=re.IGNORECASE | re.DOTALL) is None
    assert len(re.findall(r"CASCADE", source)) == 1
    assert 'ondelete="CASCADE"' in source
