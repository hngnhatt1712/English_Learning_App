"""Real-database verification of the Topic/Lesson idempotent seed on the scratch PostgreSQL database.

Skipped unless ``ELA_RUN_DB_TESTS=1``. Only ever connects to ``<real>_scratch_t1`` (see ``tests/db_guard.py``).
The module migrates its own random schema. Every test runs inside an outer transaction + savepoint (``join_transaction_mode="create_savepoint"``)
that is always rolled back at the end of the test.
"""
from __future__ import annotations

import os
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("real-database tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from sqlalchemy import column, event, func, insert, select, table, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.seeds import content_seed
from app.seeds.content_data import LESSONS, LEVEL_ID_BY_ORDER, TOPICS
from app.seeds.content_seed import (
    LevelMissingError,
    SchemaNotAtHeadError,
    SeedConflictError,
    TableCounts,
    UnexpectedRowsError,
    run,
)
from tests import db_guard
from tests.scratch_schema import scratch_schema

users_t = table("users", column("id"), column("username"), column("email"), column("password_hash"))
device_tokens_t = table(
    "device_tokens",
    column("id"),
    column("user_id"),
    column("fcm_token"),
)
levels_t = table("levels", column("id"), column("name"), column("description"), column("order_index"))
topics_t = table(
    "topics",
    column("id"),
    column("level_id"),
    column("name"),
    column("description"),
    column("order_index"),
    column("theme_key"),
)
lessons_t = table(
    "lessons",
    column("id"),
    column("topic_id"),
    column("title"),
    column("description"),
    column("order_index"),
)

_SQL_COUNT_LEVELS = text("SELECT COUNT(*) FROM levels")
_SQL_COUNT_TOPICS = text("SELECT COUNT(*) FROM topics")
_SQL_COUNT_LESSONS = text("SELECT COUNT(*) FROM lessons")
_SQL_COUNT_USERS = text("SELECT COUNT(*) FROM users")
_SQL_COUNT_DEVICE_TOKENS = text("SELECT COUNT(*) FROM device_tokens")
_SQL_COUNT_USER_TOPIC_PROGRESS = text("SELECT COUNT(*) FROM user_topic_progress")

_SQL_SNAPSHOT_LEVELS = text(
    "SELECT id, name, description, order_index FROM levels ORDER BY order_index, id"
)
_SQL_SNAPSHOT_TOPICS = text(
    "SELECT id, level_id, name, description, order_index, theme_key "
    "FROM topics ORDER BY level_id, order_index, id"
)
_SQL_SNAPSHOT_LESSONS = text(
    "SELECT id, topic_id, title, description, order_index "
    "FROM lessons ORDER BY topic_id, order_index, id"
)
_SQL_TOPIC_BY_ID = text(
    "SELECT id, level_id, name, description, order_index, theme_key FROM topics WHERE id = :id"
)
_SQL_LESSON_BY_ID = text(
    "SELECT id, topic_id, title, description, order_index FROM lessons WHERE id = :id"
)
_SQL_UPDATE_TOPIC = text(
    "UPDATE topics SET name = :name, theme_key = :theme_key WHERE id = :id"
)
_SQL_DELETE_LESSON = text("DELETE FROM lessons WHERE id = :id")
_SQL_UPDATE_ALEMBIC_VERSION = text("UPDATE alembic_version SET version_num = :version_num")
_SQL_TOPICS_BY_LEVEL_GROUP = text(
    "SELECT level_id, COUNT(*) AS cnt, ARRAY_AGG(order_index ORDER BY order_index) AS orders "
    "FROM topics GROUP BY level_id ORDER BY level_id"
)
_SQL_LESSONS_BY_TOPIC_GROUP = text(
    "SELECT topic_id, COUNT(*) AS cnt, ARRAY_AGG(order_index ORDER BY order_index) AS orders "
    "FROM lessons GROUP BY topic_id ORDER BY topic_id"
)

_WRITE_VERB_RE = re.compile(r"^\s*(INSERT|UPDATE|DELETE|TRUNCATE|DROP)\b", re.IGNORECASE)
_DESTRUCTIVE_VERB_RE = re.compile(r"(?<!ON )\b(DELETE|TRUNCATE|DROP)\b", re.IGNORECASE)

EXPECTED_GOLDEN_TOPIC_IDS = frozenset(
    uuid.UUID(u)
    for u in (
        "b0000000-0000-4000-8000-000000000011",
        "b0000000-0000-4000-8000-000000000012",
        "b0000000-0000-4000-8000-000000000013",
        "b0000000-0000-4000-8000-000000000021",
        "b0000000-0000-4000-8000-000000000022",
        "b0000000-0000-4000-8000-000000000023",
        "b0000000-0000-4000-8000-000000000031",
        "b0000000-0000-4000-8000-000000000032",
        "b0000000-0000-4000-8000-000000000033",
    )
)
EXPECTED_GOLDEN_LESSON_IDS = frozenset(
    uuid.UUID(u)
    for u in (
        "c0000000-0000-4000-8000-000000000011",
        "c0000000-0000-4000-8000-000000000012",
        "c0000000-0000-4000-8000-000000000013",
        "c0000000-0000-4000-8000-000000000021",
        "c0000000-0000-4000-8000-000000000022",
        "c0000000-0000-4000-8000-000000000023",
        "c0000000-0000-4000-8000-000000000031",
        "c0000000-0000-4000-8000-000000000032",
        "c0000000-0000-4000-8000-000000000033",
    )
)
EXPECTED_THEME_KEYS = frozenset(
    {
        "family",
        "daily_life",
        "food",
        "travel",
        "work_study",
        "health",
        "entertainment",
        "technology",
        "environment",
    }
)

_SEED_SQL_HISTORY: list[str] = []


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    with scratch_schema("seed_content") as schema:
        assert schema.revision() == db_guard.alembic_head()
        with schema.engine.connect() as connection:
            for name in ("levels", *db_guard.NEW_TABLES):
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


def _insert_levels(session: Session, *, override_orders: dict[int, int] | None = None) -> None:
    """Insert the 3 prerequisite Level rows inside the test transaction (branch L-existing)."""
    rows = []
    for order_idx, level_id in sorted(LEVEL_ID_BY_ORDER.items()):
        actual_order = (
            override_orders[order_idx]
            if override_orders and order_idx in override_orders
            else order_idx
        )
        rows.append(
            {
                "id": level_id,
                "name": f"Test Level {order_idx}",
                "description": f"Synthetic level {order_idx} for scratch seed testing.",
                "order_index": actual_order,
            }
        )
    session.execute(insert(levels_t).values(rows))
    session.flush()


@contextmanager
def _capture_sql(conn: Connection, *, record_to_module_history: bool = True) -> Iterator[list[str]]:
    statements: list[str] = []

    def _listener(
        _conn: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: Any,
    ) -> None:
        statements.append(statement)
        if record_to_module_history:
            _SEED_SQL_HISTORY.append(statement)

    event.listen(conn, "before_cursor_execute", _listener)
    try:
        yield statements
    finally:
        event.remove(conn, "before_cursor_execute", _listener)


# ---------------------------------------------------------------------------
# Matrix G — 15 real-database seed verification tests on scratch
# ---------------------------------------------------------------------------


def test_db_seed_first_run_inserts_expected_rows(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn):
        report = run(session, apply=True)

    assert report.applied is True
    assert report.topic_counts == TableCounts(inserted=9, updated=0, unchanged=0)
    assert report.lesson_counts == TableCounts(inserted=9, updated=0, unchanged=0)

    assert session.execute(_SQL_COUNT_LEVELS).scalar_one() == 3
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 9
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 9


def test_db_seed_second_run_is_noop(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn):
        first_report = run(session, apply=True)
    assert first_report.applied is True

    snap_levels_before = list(session.execute(_SQL_SNAPSHOT_LEVELS))
    snap_topics_before = list(session.execute(_SQL_SNAPSHOT_TOPICS))
    snap_lessons_before = list(session.execute(_SQL_SNAPSHOT_LESSONS))

    with _capture_sql(conn) as second_sql:
        second_report = run(session, apply=True)

    assert second_report.applied is False
    assert second_report.topic_counts == TableCounts(inserted=0, updated=0, unchanged=9)
    assert second_report.lesson_counts == TableCounts(inserted=0, updated=0, unchanged=9)

    write_statements = [s for s in second_sql if _WRITE_VERB_RE.search(s)]
    assert write_statements == []

    assert list(session.execute(_SQL_SNAPSHOT_LEVELS)) == snap_levels_before
    assert list(session.execute(_SQL_SNAPSHOT_TOPICS)) == snap_topics_before
    assert list(session.execute(_SQL_SNAPSHOT_LESSONS)) == snap_lessons_before


def test_db_seed_restores_modified_topic(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn):
        run(session, apply=True)

    target_topic = TOPICS[0]
    session.execute(
        _SQL_UPDATE_TOPIC,
        {"id": target_topic.id, "name": "Tampered Name", "theme_key": "tampered_theme"},
    )
    session.commit()

    with _capture_sql(conn):
        report = run(session, apply=True)

    assert report.applied is True
    assert report.topic_counts == TableCounts(inserted=0, updated=1, unchanged=8)
    assert report.lesson_counts == TableCounts(inserted=0, updated=0, unchanged=9)

    row = session.execute(_SQL_TOPIC_BY_ID, {"id": target_topic.id}).one()
    assert row.name == target_topic.name
    assert row.theme_key == target_topic.theme_key
    assert row.description == target_topic.description
    assert row.order_index == target_topic.order_index


def test_db_seed_reinserts_deleted_lesson(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn):
        run(session, apply=True)

    target_lesson = LESSONS[0]
    session.execute(_SQL_DELETE_LESSON, {"id": target_lesson.id})
    session.commit()
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 8

    with _capture_sql(conn):
        report = run(session, apply=True)

    assert report.applied is True
    assert report.topic_counts == TableCounts(inserted=0, updated=0, unchanged=9)
    assert report.lesson_counts == TableCounts(inserted=1, updated=0, unchanged=8)

    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 9
    row = session.execute(_SQL_LESSON_BY_ID, {"id": target_lesson.id}).one()
    assert row.id == target_lesson.id
    assert row.title == target_lesson.title
    assert row.description == target_lesson.description
    assert row.order_index == target_lesson.order_index


def test_db_seed_conflicting_natural_key_aborts_atomically(
    conn: Connection, session: Session
) -> None:
    _insert_levels(session)
    rogue_topic_id = uuid.UUID("ffffffff-0000-4000-8000-000000000901")
    session.execute(
        insert(topics_t).values(
            id=rogue_topic_id,
            level_id=LEVEL_ID_BY_ORDER[1],
            name="Conflicting Topic",
            description="Collides on (level_id, order_index)",
            order_index=1,
            theme_key="default",
        )
    )
    session.commit()

    with _capture_sql(conn) as captured, pytest.raises(SeedConflictError):
        run(session, apply=True)

    write_statements = [s for s in captured if _WRITE_VERB_RE.search(s)]
    assert write_statements == []
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 1
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 0


def test_db_seed_unexpected_extra_topic_aborts(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    extra_topic_id = uuid.UUID("ffffffff-0000-4000-8000-000000000902")
    session.execute(
        insert(topics_t).values(
            id=extra_topic_id,
            level_id=LEVEL_ID_BY_ORDER[1],
            name="Unexpected Topic 4",
            description="Extra row not in seed",
            order_index=4,
            theme_key="default",
        )
    )
    session.commit()

    with _capture_sql(conn) as captured, pytest.raises(UnexpectedRowsError):
        run(session, apply=True)

    write_statements = [s for s in captured if _WRITE_VERB_RE.search(s)]
    assert write_statements == []
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 1
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 0


def test_db_seed_unexpected_extra_lesson_aborts(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    first_topic = TOPICS[0]
    session.execute(
        insert(topics_t).values(
            id=first_topic.id,
            level_id=LEVEL_ID_BY_ORDER[first_topic.level_order],
            name=first_topic.name,
            description=first_topic.description,
            order_index=first_topic.order_index,
            theme_key=first_topic.theme_key,
        )
    )
    extra_lesson_id = uuid.UUID("ffffffff-0000-4000-8000-000000000903")
    session.execute(
        insert(lessons_t).values(
            id=extra_lesson_id,
            topic_id=first_topic.id,
            title="Unexpected Second Lesson",
            description="Extra lesson row",
            order_index=2,
        )
    )
    session.commit()

    with _capture_sql(conn) as captured, pytest.raises(UnexpectedRowsError):
        run(session, apply=True)

    write_statements = [s for s in captured if _WRITE_VERB_RE.search(s)]
    assert write_statements == []
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 1
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 1


def test_db_seed_missing_level_aborts(conn: Connection, session: Session) -> None:
    with _capture_sql(conn) as captured, pytest.raises(LevelMissingError):
        run(session, apply=True)

    write_statements = [s for s in captured if _WRITE_VERB_RE.search(s)]
    assert write_statements == []
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 0
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 0


def test_db_seed_level_order_index_mismatch_aborts(conn: Connection, session: Session) -> None:
    _insert_levels(session, override_orders={3: 99})
    session.commit()

    with _capture_sql(conn) as captured, pytest.raises(LevelMissingError):
        run(session, apply=True)

    write_statements = [s for s in captured if _WRITE_VERB_RE.search(s)]
    assert write_statements == []
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 0
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 0


def test_db_seed_midway_failure_rolls_back_everything(
    conn: Connection, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _insert_levels(session)
    session.commit()

    def _boom_after_topics(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("simulated failure after topics executed")

    monkeypatch.setattr(content_seed, "build_lesson_upsert", _boom_after_topics)

    with (
        _capture_sql(conn),
        pytest.raises(RuntimeError, match="simulated failure after topics executed"),
    ):
        run(session, apply=True)

    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 0
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 0


def test_db_seed_db_matches_golden_ids_and_theme_keys(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn):
        run(session, apply=True)

    topic_rows = list(session.execute(_SQL_SNAPSHOT_TOPICS))
    lesson_rows = list(session.execute(_SQL_SNAPSHOT_LESSONS))

    topic_ids = {row.id for row in topic_rows}
    lesson_ids = {row.id for row in lesson_rows}
    theme_keys = {row.theme_key for row in topic_rows}

    assert topic_ids == EXPECTED_GOLDEN_TOPIC_IDS
    assert lesson_ids == EXPECTED_GOLDEN_LESSON_IDS
    assert len(topic_ids | lesson_ids) == 18
    assert theme_keys == EXPECTED_THEME_KEYS


def test_db_seed_post_conditions_hold_in_sql(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn):
        run(session, apply=True)

    topics_by_level = list(session.execute(_SQL_TOPICS_BY_LEVEL_GROUP))
    assert len(topics_by_level) == 3
    assert {row.level_id for row in topics_by_level} == set(LEVEL_ID_BY_ORDER.values())
    for row in topics_by_level:
        assert row.cnt == 3
        assert list(row.orders) == [1, 2, 3]

    lessons_by_topic = list(session.execute(_SQL_LESSONS_BY_TOPIC_GROUP))
    assert len(lessons_by_topic) == 9
    assert {row.topic_id for row in lessons_by_topic} == EXPECTED_GOLDEN_TOPIC_IDS
    for row in lessons_by_topic:
        assert row.cnt == 1
        assert list(row.orders) == [1]


def test_db_seed_does_not_touch_other_tables(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    dummy_user_id = uuid.UUID("ffffffff-0000-4000-8000-000000000904")
    dummy_token_id = uuid.UUID("ffffffff-0000-4000-8000-000000000905")
    session.execute(
        insert(users_t).values(
            id=dummy_user_id,
            username="seed_isolation_user",
            email="seed_isolation@example.test",
            password_hash="not-a-real-password-hash",
        )
    )
    session.execute(
        insert(device_tokens_t).values(
            id=dummy_token_id,
            user_id=dummy_user_id,
            fcm_token="fake-fcm-token-for-seed-test",
        )
    )
    session.commit()

    with _capture_sql(conn):
        run(session, apply=True)

    assert session.execute(_SQL_COUNT_USERS).scalar_one() == 1
    assert session.execute(_SQL_COUNT_DEVICE_TOKENS).scalar_one() == 1
    assert session.execute(_SQL_COUNT_USER_TOPIC_PROGRESS).scalar_one() == 0


def test_db_seed_refuses_when_schema_not_at_head(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    session.execute(_SQL_UPDATE_ALEMBIC_VERSION, {"version_num": "000000000000"})
    session.commit()

    with _capture_sql(conn) as captured, pytest.raises(SchemaNotAtHeadError):
        run(session, apply=True)

    write_statements = [s for s in captured if _WRITE_VERB_RE.search(s)]
    assert write_statements == []
    assert session.execute(_SQL_COUNT_TOPICS).scalar_one() == 0
    assert session.execute(_SQL_COUNT_LESSONS).scalar_one() == 0


def test_db_seed_never_emits_destructive_statements(conn: Connection, session: Session) -> None:
    _insert_levels(session)
    with _capture_sql(conn) as run_sql:
        run(session, apply=False)
        run(session, apply=True)
        run(session, apply=True)

    assert len(run_sql) > 0
    for stmt in [*run_sql, *_SEED_SQL_HISTORY]:
        assert _DESTRUCTIVE_VERB_RE.search(stmt) is None, f"Unexpected destructive SQL: {stmt}"
