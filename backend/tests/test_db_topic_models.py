"""Constraint behaviour of topics/lessons/user_topic_progress on a real PostgreSQL scratch database.

Skipped unless ``ELA_RUN_DB_TESTS=1``. Only ever connects to ``<real>_scratch_t1`` (see tests/db_guard.py).
The module migrates its own random schema; every test runs inside an outer transaction
that is always rolled back.
"""
from __future__ import annotations

import itertools
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("real-database tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from psycopg2 import errors as pg_errors
from sqlalchemy import column, delete, func, insert, select, table
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Delete, Insert

from app.models.progress import UserTopicProgress
from app.models.topic import Topic
from tests import db_guard
from tests.scratch_schema import scratch_schema

# Lightweight tables: no Python-side defaults, so omitted columns exercise server defaults.
users_t = table("users", column("id"), column("username"), column("email"), column("password_hash"))
levels_t = table("levels", column("id"), column("name"), column("order_index"))
topics_t = table(
    "topics", column("id"), column("level_id"), column("name"), column("order_index"), column("theme_key")
)
lessons_t = table("lessons", column("id"), column("topic_id"), column("title"), column("order_index"))
progress_t = table(
    "user_topic_progress",
    column("user_id"),
    column("topic_id"),
    column("status"),
    column("stars"),
    column("updated_at"),
)

_level_order = itertools.count(100)


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    with scratch_schema("topic_models") as schema:
        assert schema.revision() == db_guard.alembic_head()
        with schema.engine.connect() as connection:
            for name in db_guard.NEW_TABLES:
                assert connection.execute(select(func.count()).select_from(table(name))).scalar_one() == 0
        yield schema.engine


@pytest.fixture
def conn(scratch_engine: Engine) -> Iterator[Connection]:
    with scratch_engine.connect() as connection:
        outer = connection.begin()
        try:
            yield connection
        finally:
            outer.rollback()


@pytest.fixture
def session(conn: Connection) -> Iterator[Session]:
    with Session(bind=conn, join_transaction_mode="create_savepoint") as orm_session:
        yield orm_session


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_user(conn: Connection) -> uuid.UUID:
    user_id = uuid.uuid4()
    suffix = user_id.hex[:12]
    conn.execute(
        insert(users_t).values(
            id=user_id,
            username=f"user_{suffix}",
            email=f"user_{suffix}@example.test",
            password_hash="not-a-real-hash",
        )
    )
    return user_id


def _make_level(conn: Connection) -> uuid.UUID:
    level_id = uuid.uuid4()
    conn.execute(insert(levels_t).values(id=level_id, name="Test Level", order_index=next(_level_order)))
    return level_id


def _make_topic(conn: Connection, level_id: uuid.UUID, order_index: int = 1) -> uuid.UUID:
    topic_id = uuid.uuid4()
    conn.execute(insert(topics_t).values(id=topic_id, level_id=level_id, name="Test Topic", order_index=order_index))
    return topic_id


def _make_lesson(conn: Connection, topic_id: uuid.UUID, order_index: int = 1) -> uuid.UUID:
    lesson_id = uuid.uuid4()
    conn.execute(insert(lessons_t).values(id=lesson_id, topic_id=topic_id, title="Test Lesson", order_index=order_index))
    return lesson_id


def _expect_violation(
    conn: Connection,
    statement: Insert | Delete,
    error_cls: type[Exception],
    constraint: str | None = None,
    column_name: str | None = None,
) -> None:
    with pytest.raises(IntegrityError) as exc_info, conn.begin_nested():
        conn.execute(statement)
    orig = exc_info.value.orig
    assert isinstance(orig, error_cls)
    diag: Any = getattr(orig, "diag", None)
    assert diag is not None
    if constraint is not None:
        assert diag.constraint_name == constraint
    if column_name is not None:
        assert diag.column_name == column_name


def _ok(conn: Connection, statement: Insert) -> None:
    with conn.begin_nested():
        conn.execute(statement)


# ---------------------------------------------------------------------------
# topics
# ---------------------------------------------------------------------------


def test_db_topic_defaults_server_and_python(conn: Connection, session: Session) -> None:
    level_id = _make_level(conn)
    topic_id = _make_topic(conn, level_id, 1)
    theme = conn.execute(select(topics_t.c.theme_key).where(topics_t.c.id == topic_id)).scalar_one()
    assert theme == "default"

    orm_topic = Topic(level_id=level_id, name="ORM Topic", order_index=2)
    session.add(orm_topic)
    session.flush()
    session.refresh(orm_topic)
    assert orm_topic.theme_key == "default"
    assert isinstance(orm_topic.id, uuid.UUID)


def test_db_topic_unique_level_order(conn: Connection) -> None:
    level_id = _make_level(conn)
    _make_topic(conn, level_id, 1)
    stmt = insert(topics_t).values(id=uuid.uuid4(), level_id=level_id, name="Dup", order_index=1)
    _expect_violation(conn, stmt, pg_errors.UniqueViolation, "uq_topics_level_id_order_index")


def test_db_topic_order_index_check(conn: Connection) -> None:
    level_id = _make_level(conn)
    for bad in (0, -1):
        stmt = insert(topics_t).values(id=uuid.uuid4(), level_id=level_id, name="Bad", order_index=bad)
        _expect_violation(conn, stmt, pg_errors.CheckViolation, "ck_topics_order_index_positive")
    _ok(conn, insert(topics_t).values(id=uuid.uuid4(), level_id=level_id, name="Good", order_index=1))


def test_db_topic_requires_existing_level(conn: Connection) -> None:
    stmt = insert(topics_t).values(id=uuid.uuid4(), level_id=uuid.uuid4(), name="Orphan", order_index=1)
    _expect_violation(conn, stmt, pg_errors.ForeignKeyViolation, "fk_topics_level_id_levels")


def test_db_topic_not_null_columns(conn: Connection) -> None:
    level_id = _make_level(conn)
    base: dict[str, Any] = {"level_id": level_id, "name": "N", "order_index": 1, "theme_key": "food"}
    for col in ("name", "order_index", "theme_key"):
        values = {**base, "id": uuid.uuid4(), col: None}
        _expect_violation(conn, insert(topics_t).values(**values), pg_errors.NotNullViolation, column_name=col)


# ---------------------------------------------------------------------------
# lessons
# ---------------------------------------------------------------------------


def test_db_lesson_unique_topic_order(conn: Connection) -> None:
    topic_id = _make_topic(conn, _make_level(conn))
    _make_lesson(conn, topic_id, 1)
    stmt = insert(lessons_t).values(id=uuid.uuid4(), topic_id=topic_id, title="Dup", order_index=1)
    _expect_violation(conn, stmt, pg_errors.UniqueViolation, "uq_lessons_topic_id_order_index")


def test_db_lesson_order_index_check(conn: Connection) -> None:
    topic_id = _make_topic(conn, _make_level(conn))
    stmt = insert(lessons_t).values(id=uuid.uuid4(), topic_id=topic_id, title="Bad", order_index=0)
    _expect_violation(conn, stmt, pg_errors.CheckViolation, "ck_lessons_order_index_positive")


def test_db_lesson_requires_existing_topic(conn: Connection) -> None:
    stmt = insert(lessons_t).values(id=uuid.uuid4(), topic_id=uuid.uuid4(), title="Orphan", order_index=1)
    _expect_violation(conn, stmt, pg_errors.ForeignKeyViolation, "fk_lessons_topic_id_topics")


def test_db_lesson_allows_multiple_lessons_per_topic(conn: Connection) -> None:
    topic_id = _make_topic(conn, _make_level(conn))
    _make_lesson(conn, topic_id, 1)
    _make_lesson(conn, topic_id, 2)
    count = conn.execute(select(func.count()).select_from(lessons_t).where(lessons_t.c.topic_id == topic_id)).scalar_one()
    assert count == 2


# ---------------------------------------------------------------------------
# user_topic_progress
# ---------------------------------------------------------------------------


def test_db_progress_insert_defaults(conn: Connection) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    conn.execute(insert(progress_t).values(user_id=user_id, topic_id=topic_id, status="unlocked"))
    row = conn.execute(
        select(progress_t.c.stars, progress_t.c.updated_at).where(
            progress_t.c.user_id == user_id, progress_t.c.topic_id == topic_id
        )
    ).one()
    assert row.stars == 0
    assert row.updated_at is not None
    assert row.updated_at.tzinfo is not None


def test_db_progress_duplicate_primary_key(conn: Connection) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    conn.execute(insert(progress_t).values(user_id=user_id, topic_id=topic_id, status="locked"))
    stmt = insert(progress_t).values(user_id=user_id, topic_id=topic_id, status="unlocked")
    _expect_violation(conn, stmt, pg_errors.UniqueViolation, "pk_user_topic_progress")


def test_db_progress_status_check(conn: Connection) -> None:
    user_id = _make_user(conn)
    level_id = _make_level(conn)
    for index, status in enumerate(("locked", "unlocked", "completed"), start=1):
        topic_id = _make_topic(conn, level_id, index)
        _ok(conn, insert(progress_t).values(user_id=user_id, topic_id=topic_id, status=status))
    bad_topic = _make_topic(conn, level_id, 10)
    for bad in ("done", "", "LOCKED"):
        stmt = insert(progress_t).values(user_id=user_id, topic_id=bad_topic, status=bad)
        _expect_violation(conn, stmt, pg_errors.CheckViolation, "ck_user_topic_progress_status_valid")


def test_db_progress_stars_check(conn: Connection) -> None:
    user_id = _make_user(conn)
    level_id = _make_level(conn)
    for index, stars in enumerate((0, 15), start=1):
        topic_id = _make_topic(conn, level_id, index)
        _ok(conn, insert(progress_t).values(user_id=user_id, topic_id=topic_id, status="completed", stars=stars))
    bad_topic = _make_topic(conn, level_id, 10)
    for bad in (-1, 16):
        stmt = insert(progress_t).values(user_id=user_id, topic_id=bad_topic, status="completed", stars=bad)
        _expect_violation(conn, stmt, pg_errors.CheckViolation, "ck_user_topic_progress_stars_range")


def test_db_progress_status_is_required(conn: Connection) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    stmt = insert(progress_t).values(user_id=user_id, topic_id=topic_id)
    _expect_violation(conn, stmt, pg_errors.NotNullViolation, column_name="status")


def test_db_progress_requires_existing_user_and_topic(conn: Connection) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    stmt_user = insert(progress_t).values(user_id=uuid.uuid4(), topic_id=topic_id, status="locked")
    _expect_violation(conn, stmt_user, pg_errors.ForeignKeyViolation, "fk_user_topic_progress_user_id_users")
    stmt_topic = insert(progress_t).values(user_id=user_id, topic_id=uuid.uuid4(), status="locked")
    _expect_violation(conn, stmt_topic, pg_errors.ForeignKeyViolation, "fk_user_topic_progress_topic_id_topics")


# ---------------------------------------------------------------------------
# ON DELETE behaviour
# ---------------------------------------------------------------------------


def test_db_restrict_blocks_deleting_level_with_topics(conn: Connection) -> None:
    level_id = _make_level(conn)
    _make_topic(conn, level_id)
    stmt = delete(levels_t).where(levels_t.c.id == level_id)
    _expect_violation(conn, stmt, pg_errors.ForeignKeyViolation, "fk_topics_level_id_levels")


def test_db_restrict_blocks_deleting_topic_with_lessons(conn: Connection) -> None:
    topic_id = _make_topic(conn, _make_level(conn))
    _make_lesson(conn, topic_id)
    stmt = delete(topics_t).where(topics_t.c.id == topic_id)
    _expect_violation(conn, stmt, pg_errors.ForeignKeyViolation, "fk_lessons_topic_id_topics")


def test_db_restrict_blocks_deleting_topic_with_progress(conn: Connection) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    conn.execute(insert(progress_t).values(user_id=user_id, topic_id=topic_id, status="unlocked"))
    stmt = delete(topics_t).where(topics_t.c.id == topic_id)
    _expect_violation(conn, stmt, pg_errors.ForeignKeyViolation, "fk_user_topic_progress_topic_id_topics")


def test_db_cascade_deleting_user_removes_progress(conn: Connection) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    conn.execute(insert(progress_t).values(user_id=user_id, topic_id=topic_id, status="unlocked"))
    conn.execute(delete(users_t).where(users_t.c.id == user_id))
    remaining = conn.execute(
        select(func.count()).select_from(progress_t).where(progress_t.c.user_id == user_id)
    ).scalar_one()
    assert remaining == 0
    assert conn.execute(select(func.count()).select_from(topics_t).where(topics_t.c.id == topic_id)).scalar_one() == 1


def test_db_updated_at_onupdate_via_orm(conn: Connection, session: Session) -> None:
    user_id = _make_user(conn)
    topic_id = _make_topic(conn, _make_level(conn))
    old = datetime(2000, 1, 1, tzinfo=UTC)
    progress = UserTopicProgress(user_id=user_id, topic_id=topic_id, status="unlocked", stars=0, updated_at=old)
    session.add(progress)
    session.flush()
    session.refresh(progress)
    assert progress.updated_at == old

    progress.stars = 3
    session.flush()
    session.refresh(progress)
    assert progress.updated_at > old


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------


def _catalog(conn: Connection) -> db_guard.CatalogSnapshot:
    return db_guard.read_catalog(conn, conn.execute(select(func.current_schema())).scalar_one())


def test_db_catalog_constraint_names_exact(conn: Connection) -> None:
    snapshot = _catalog(conn)
    assert snapshot.constraint_names == set(db_guard.EXPECTED_CONSTRAINT_NAMES)


def test_db_catalog_column_defaults(conn: Connection) -> None:
    defaults = _catalog(conn).column_defaults
    theme_default = defaults[("topics", "theme_key")]
    assert theme_default is not None and theme_default.startswith("'default'")
    assert defaults[("user_topic_progress", "stars")] == "0"
    assert defaults[("user_topic_progress", "updated_at")] == "now()"
    assert defaults[("user_topic_progress", "status")] is None


def test_db_catalog_foreign_key_delete_rules(conn: Connection) -> None:
    rules = _catalog(conn).fk_delete_rules
    assert rules == {
        "fk_topics_level_id_levels": "RESTRICT",
        "fk_lessons_topic_id_topics": "RESTRICT",
        "fk_user_topic_progress_user_id_users": "CASCADE",
        "fk_user_topic_progress_topic_id_topics": "RESTRICT",
    }


def test_db_catalog_index_exists(conn: Connection) -> None:
    indexes = _catalog(conn).indexes
    assert "ix_user_topic_progress_topic_id" in indexes
    table_name, definition = indexes["ix_user_topic_progress_topic_id"]
    assert table_name == "user_topic_progress"
    assert "(topic_id)" in definition

