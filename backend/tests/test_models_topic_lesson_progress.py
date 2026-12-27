"""Introspection and PostgreSQL DDL tests for Topic, Lesson, and UserTopicProgress models."""
import re
import uuid

from sqlalchemy import (
    CheckConstraint,
    ColumnDefault,
    DateTime,
    DefaultClause,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    inspect,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models as models_pkg
from app.database.base import Base
from app.models.lesson import Lesson
from app.models.level import Level
from app.models.progress import (
    MAX_STARS_PER_TOPIC,
    TOPIC_STATUS_VALUES,
    UserTopicProgress,
)
from app.models.topic import DEFAULT_THEME_KEY, Topic
from app.models.user import User
from app.schemas.enums import ContentStatus


def _table(model: type[Base]) -> Table:
    tbl = model.__table__
    assert isinstance(tbl, Table)
    return tbl


def _compile_table_ddl(table: Table) -> str:
    return str(CreateTable(table).compile(dialect=postgresql.dialect()))


def _compile_index_ddl(index: Index) -> str:
    return str(CreateIndex(index).compile(dialect=postgresql.dialect()))


# ---------------------------------------------------------------------------
# Topic tests
# ---------------------------------------------------------------------------


def test_topic_table_name_and_columns() -> None:
    table = _table(Topic)
    assert table.name == "topics"
    assert set(table.columns.keys()) == {
        "id",
        "level_id",
        "name",
        "description",
        "order_index",
        "theme_key",
    }


def test_topic_column_types_and_nullability() -> None:
    cols = _table(Topic).columns
    assert isinstance(cols["id"].type, Uuid)
    assert cols["id"].nullable is False

    assert isinstance(cols["level_id"].type, Uuid)
    assert cols["level_id"].nullable is False

    assert isinstance(cols["name"].type, String)
    assert cols["name"].type.length == 100
    assert cols["name"].nullable is False

    assert isinstance(cols["description"].type, Text)
    assert cols["description"].nullable is True

    assert isinstance(cols["order_index"].type, Integer)
    assert cols["order_index"].nullable is False

    assert isinstance(cols["theme_key"].type, String)
    assert cols["theme_key"].type.length == 50
    assert cols["theme_key"].nullable is False


def test_topic_primary_key_is_uuid_with_python_default() -> None:
    table = _table(Topic)
    pk_cols = [c.name for c in table.primary_key.columns]
    assert pk_cols == ["id"]
    col_default = table.columns["id"].default
    assert isinstance(col_default, ColumnDefault)
    default_fn = col_default.arg
    generated = default_fn(None) if callable(default_fn) else default_fn
    assert isinstance(generated, uuid.UUID)


def test_topic_level_fk_restrict() -> None:
    fks = list(_table(Topic).columns["level_id"].foreign_keys)
    assert len(fks) == 1
    fk = fks[0]
    assert fk.target_fullname == "levels.id"
    assert fk.ondelete == "RESTRICT"
    assert fk.constraint is not None
    assert fk.constraint.name == "fk_topics_level_id_levels"


def test_topic_unique_level_order() -> None:
    uqs = [c for c in _table(Topic).constraints if isinstance(c, UniqueConstraint)]
    assert len(uqs) == 2  # Vocabulary also references UNIQUE(id, level_id).
    uq = next(c for c in uqs if c.name == "uq_topics_level_id_order_index")
    assert uq.name == "uq_topics_level_id_order_index"
    assert [c.name for c in uq.columns] == ["level_id", "order_index"]


def test_topic_order_index_check_in_ddl() -> None:
    ddl = _compile_table_ddl(_table(Topic))
    assert "CONSTRAINT ck_topics_order_index_positive CHECK (order_index >= 1)" in ddl
    assert "ck_topics_ck_" not in ddl


def test_topic_theme_key_defaults() -> None:
    assert DEFAULT_THEME_KEY == "default"
    col = _table(Topic).columns["theme_key"]
    assert isinstance(col.default, ColumnDefault)
    assert col.default.arg == "default"
    assert col.server_default is not None
    ddl = _compile_table_ddl(_table(Topic))
    assert "theme_key VARCHAR(50) DEFAULT 'default' NOT NULL" in ddl


def test_topic_ddl_postgresql() -> None:
    ddl = _compile_table_ddl(_table(Topic))
    assert "CREATE TABLE topics" in ddl
    assert "UUID NOT NULL" in ddl
    assert "ON DELETE RESTRICT" in ddl
    assert "VARCHAR(100)" in ddl
    assert "VARCHAR(50)" in ddl
    assert "TEXT" in ddl


# ---------------------------------------------------------------------------
# Lesson tests
# ---------------------------------------------------------------------------


def test_lesson_table_name_and_columns() -> None:
    table = _table(Lesson)
    assert table.name == "lessons"
    assert set(table.columns.keys()) == {
        "id",
        "topic_id",
        "title",
        "description",
        "order_index",
    }


def test_lesson_column_types_and_nullability() -> None:
    cols = _table(Lesson).columns
    assert isinstance(cols["id"].type, Uuid)
    assert cols["id"].nullable is False

    assert isinstance(cols["topic_id"].type, Uuid)
    assert cols["topic_id"].nullable is False

    assert isinstance(cols["title"].type, String)
    assert cols["title"].type.length == 100
    assert cols["title"].nullable is False

    assert isinstance(cols["description"].type, Text)
    assert cols["description"].nullable is True

    assert isinstance(cols["order_index"].type, Integer)
    assert cols["order_index"].nullable is False


def test_lesson_topic_fk_restrict() -> None:
    fks = list(_table(Lesson).columns["topic_id"].foreign_keys)
    assert len(fks) == 1
    fk = fks[0]
    assert fk.target_fullname == "topics.id"
    assert fk.ondelete == "RESTRICT"
    assert fk.constraint is not None
    assert fk.constraint.name == "fk_lessons_topic_id_topics"


def test_lesson_unique_topic_order() -> None:
    table = _table(Lesson)
    uqs = [c for c in table.constraints if isinstance(c, UniqueConstraint)]
    assert len(uqs) == 1
    uq = uqs[0]
    assert uq.name == "uq_lessons_topic_id_order_index"
    assert [c.name for c in uq.columns] == ["topic_id", "order_index"]
    assert table.columns["topic_id"].unique is not True


def test_lesson_order_index_check_in_ddl() -> None:
    ddl = _compile_table_ddl(_table(Lesson))
    assert "CONSTRAINT ck_lessons_order_index_positive CHECK (order_index >= 1)" in ddl
    assert "ck_lessons_ck_" not in ddl


def test_lesson_ddl_postgresql() -> None:
    ddl = _compile_table_ddl(_table(Lesson))
    assert "CREATE TABLE lessons" in ddl
    assert "ON DELETE RESTRICT" in ddl


# ---------------------------------------------------------------------------
# UserTopicProgress tests
# ---------------------------------------------------------------------------


def test_progress_table_name_and_columns() -> None:
    table = _table(UserTopicProgress)
    assert table.name == "user_topic_progress"
    assert set(table.columns.keys()) == {
        "user_id",
        "topic_id",
        "status",
        "stars",
        "updated_at",
    }
    assert "id" not in table.columns


def test_progress_composite_primary_key_order() -> None:
    table = _table(UserTopicProgress)
    pk_cols = [c.name for c in table.primary_key.columns]
    assert pk_cols == ["user_id", "topic_id"]
    ddl = _compile_table_ddl(table)
    assert "CONSTRAINT pk_user_topic_progress PRIMARY KEY (user_id, topic_id)" in ddl


def test_progress_foreign_keys_rules() -> None:
    cols = _table(UserTopicProgress).columns
    user_fks = list(cols["user_id"].foreign_keys)
    topic_fks = list(cols["topic_id"].foreign_keys)
    assert len(user_fks) == 1
    assert len(topic_fks) == 1

    user_fk = user_fks[0]
    assert user_fk.target_fullname == "users.id"
    assert user_fk.ondelete == "CASCADE"
    assert user_fk.constraint is not None
    assert user_fk.constraint.name == "fk_user_topic_progress_user_id_users"

    topic_fk = topic_fks[0]
    assert topic_fk.target_fullname == "topics.id"
    assert topic_fk.ondelete == "RESTRICT"
    assert topic_fk.constraint is not None
    assert topic_fk.constraint.name == "fk_user_topic_progress_topic_id_topics"


def test_progress_status_not_null_without_default() -> None:
    col = _table(UserTopicProgress).columns["status"]
    assert isinstance(col.type, String)
    assert col.type.length == 20
    assert col.nullable is False
    assert col.default is None
    assert col.server_default is None


def test_progress_status_check_matches_content_status() -> None:
    ddl = _compile_table_ddl(_table(UserTopicProgress))
    match = re.search(
        r"CONSTRAINT ck_user_topic_progress_status_valid CHECK \(status IN \(([^)]+)\)\)",
        ddl,
    )
    assert match is not None
    parsed_values = {v.strip().strip("'") for v in match.group(1).split(",")}
    expected_enum_values = {m.value for m in ContentStatus}
    assert parsed_values == expected_enum_values
    assert parsed_values == set(TOPIC_STATUS_VALUES)


def test_progress_stars_default_and_range_check() -> None:
    table = _table(UserTopicProgress)
    col = table.columns["stars"]
    assert isinstance(col.type, Integer)
    assert col.nullable is False
    assert isinstance(col.default, ColumnDefault)
    assert col.default.arg == 0
    assert col.server_default is not None
    ddl = _compile_table_ddl(table)
    assert "stars INTEGER DEFAULT 0 NOT NULL" in ddl
    assert "CONSTRAINT ck_user_topic_progress_stars_range CHECK (stars >= 0 AND stars <= 15)" in ddl


def test_progress_max_stars_constant_matches_check() -> None:
    assert MAX_STARS_PER_TOPIC == 15
    checks = [
        c
        for c in _table(UserTopicProgress).constraints
        if isinstance(c, CheckConstraint) and c.name == "ck_user_topic_progress_stars_range"
    ]
    assert len(checks) == 1
    assert str(MAX_STARS_PER_TOPIC) in str(checks[0].sqltext)


def test_progress_updated_at_timezone_default_onupdate() -> None:
    col = _table(UserTopicProgress).columns["updated_at"]
    assert isinstance(col.type, DateTime)
    assert col.type.timezone is True
    assert col.nullable is False
    assert isinstance(col.server_default, DefaultClause)
    assert "now()" in str(col.server_default.arg).lower()
    assert isinstance(col.onupdate, ColumnDefault)
    assert "now" in str(col.onupdate.arg).lower()


def test_progress_topic_id_index() -> None:
    indexes = list(_table(UserTopicProgress).indexes)
    assert len(indexes) == 1
    idx = indexes[0]
    assert idx.name == "ix_user_topic_progress_topic_id"
    assert [c.name for c in idx.columns] == ["topic_id"]
    idx_ddl = _compile_index_ddl(idx)
    assert "CREATE INDEX ix_user_topic_progress_topic_id ON user_topic_progress (topic_id)" in idx_ddl


def test_progress_ddl_postgresql() -> None:
    ddl = _compile_table_ddl(_table(UserTopicProgress))
    assert "CREATE TABLE user_topic_progress" in ddl
    assert "PRIMARY KEY (user_id, topic_id)" in ddl
    assert "ON DELETE CASCADE" in ddl
    assert "ON DELETE RESTRICT" in ddl
    assert "TIMESTAMP WITH TIME ZONE" in ddl


# ---------------------------------------------------------------------------
# Shared / Package / Metadata tests
# ---------------------------------------------------------------------------


def test_models_package_exports_new_models() -> None:
    expected = {"DeviceToken", "Lesson", "Level", "Topic", "User", "UserTopicProgress"}
    assert expected.issubset(set(models_pkg.__all__))
    for name in expected:
        assert hasattr(models_pkg, name)


def test_metadata_contains_new_tables() -> None:
    table_names = set(Base.metadata.tables.keys())
    assert {"topics", "lessons", "user_topic_progress"}.issubset(table_names)


def test_metadata_creation_order_respects_foreign_keys() -> None:
    order = [t.name for t in Base.metadata.sorted_tables]
    assert order.index("levels") < order.index("topics") < order.index("lessons")
    assert order.index("users") < order.index("user_topic_progress")
    assert order.index("topics") < order.index("user_topic_progress")


def test_content_relationships_extend_only_declared_owners() -> None:
    assert set(inspect(Topic).relationships.keys()) == {"questions", "vocabularies"}
    assert set(inspect(Lesson).relationships.keys()) == {"activities"}
    assert set(inspect(Level).relationships.keys()) == {"vocabularies", "grammar_lessons"}
    assert set(inspect(User).relationships.keys()) == {"round_progress", "vocabulary_progress", "review_logs"}
    for model in (UserTopicProgress,):
        assert len(inspect(model).relationships) == 0


def test_level_and_user_tables_are_unchanged() -> None:
    assert set(_table(Level).columns.keys()) == {
        "id",
        "name",
        "description",
        "order_index",
    }
    assert set(_table(User).columns.keys()) == {
        "id",
        "username",
        "email",
        "password_hash",
        "auth_version",  # S10-BE-10: revokes issued tokens, api-contract.md section 4.1.
        "password_changed_at",
        "selected_level_id",
        "current_streak",
        "last_learning_date",
        "created_at",
    }


def test_identifier_lengths_within_postgresql_limit() -> None:
    for model in (Topic, Lesson, UserTopicProgress):
        table = _table(model)
        assert len(table.name) <= 63
        for col in table.columns:
            assert len(col.name) <= 63
        for constraint in table.constraints:
            if constraint.name is not None:
                assert str(constraint.name) and len(str(constraint.name)) <= 63
        for idx in table.indexes:
            assert idx.name is not None and len(idx.name) <= 63


def test_models_repr_has_no_sensitive_data() -> None:
    topic = Topic(
        id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        level_id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
        name="Greetings",
        order_index=1,
    )
    lesson = Lesson(
        id=uuid.UUID("00000000-0000-0000-0000-000000000003"),
        topic_id=topic.id,
        title="Basic Greetings",
        order_index=1,
    )
    progress = UserTopicProgress(
        user_id=uuid.UUID("00000000-0000-0000-0000-000000000004"),
        topic_id=topic.id,
        status="unlocked",
        stars=3,
    )

    for obj in (topic, lesson, progress):
        rep = repr(obj)
        assert isinstance(rep, str) and len(rep) > 0
        for forbidden in ("password", "secret", "token", "@"):
            assert forbidden not in rep.lower()
