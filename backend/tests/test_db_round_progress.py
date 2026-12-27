r"""Real PostgreSQL constraints and migration tests for Round progress storage.

From backend, create the guarded scratch DB if absent, then run::

    ..\.venv\Scripts\python.exe -m tests.db_guard create-scratch
    $env:ELA_RUN_DB_TESTS = '1'
    ..\.venv\Scripts\python.exe -m pytest -q tests/test_db_round_progress.py

Only a random schema in the validated scratch database is migrated/dropped.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from app.core.config import settings
from app.models import Activity, User, UserRoundProgress, UserTopicProgress
from app.repositories.topic_repository import TopicRepository
from psycopg2 import errors as pg_errors
from sqlalchemy import create_engine, delete, func, insert, inspect, null, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from tests import db_guard
from tests import test_db_level_progress as level_db
from tests.schema_history import metadata_at
from tests.test_db_activity_question import _snapshot_old_tables
from tests.test_migration_round_progress import PREVIOUS, REVISION, migration_config

head_engine = level_db.scratch_engine
# Rows at old revisions go through that revision's own tables, never the current models.
_old = metadata_at(REVISION).tables
LEVELS = _old["levels"]
TOPICS = _old["topics"]
LESSONS = _old["lessons"]
USERS = _old["users"]
TOPIC_PROGRESS = _old["user_topic_progress"]
ACTIVITIES = _old["activities"]
QUESTIONS = _old["questions"]
VOCABULARIES = _old["vocabularies"]
ROUND_PROGRESS = _old["user_round_progress"]


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    schema = f"round_progress_{uuid.uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool)
    isolated_url = target.update_query_dict({"options": f"-csearch_path={schema} -ctimezone=UTC"})
    engine = create_engine(isolated_url, poolclass=NullPool)
    original_url = settings.DATABASE_URL
    created = False
    try:
        try:
            with admin.begin() as connection:
                assert connection.scalar(text("SELECT current_database()")) == target.database
                db_guard.assert_primary(connection)
                connection.execute(CreateSchema(schema))
                created = True
        except SQLAlchemyError as exc:
            pytest.fail("Scratch PostgreSQL unavailable: " + db_guard.scrub(str(exc), target), pytrace=False)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT current_schema()")) == schema
        object.__setattr__(settings, "DATABASE_URL", isolated_url.render_as_string(hide_password=False))
        command.upgrade(migration_config(), PREVIOUS)
        yield engine
    finally:
        object.__setattr__(settings, "DATABASE_URL", original_url)
        engine.dispose()
        if created:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def _user(conn: Connection, *, user_id: uuid.UUID | None = None) -> uuid.UUID:
    user_id = user_id or uuid.uuid4()
    conn.execute(insert(USERS).values(id=user_id, username=f"u_{user_id.hex}",
                                    email=f"{user_id.hex}@example.test", password_hash="test-only"))
    return user_id


def test_migration_roundtrip_preserves_all_old_schema_and_data(scratch_engine: Engine) -> None:
    cfg = migration_config()
    with scratch_engine.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
        level_id, topic_id, lesson_id, activity_id = [uuid.uuid4() for _ in range(4)]
        user_id = _user(conn)
        conn.execute(insert(LEVELS).values(id=level_id, name="Sentinel", order_index=1))
        conn.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Giữ nguyên", order_index=1))
        conn.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Sentinel", order_index=1))
        conn.execute(insert(ACTIVITIES).values(id=activity_id, lesson_id=lesson_id, round_number=1,
                                            round_type="learn", title="Sentinel"))
        conn.execute(insert(QUESTIONS).values(type="learn_card", prompt="Chào", source="round",
                                            activity_id=activity_id, payload={"vocabularyId": str(uuid.uuid4())}))
        conn.execute(insert(VOCABULARIES).values(word="Hello", meaning="Chào", part_of_speech="interjection",
                                              topic_id=topic_id, level_id=level_id))
        conn.execute(insert(TOPIC_PROGRESS).values(user_id=user_id, topic_id=topic_id, status="unlocked", stars=4))
        before = _snapshot_old_tables(conn, names)
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert set(inspect(conn).get_table_names()) == set(names) | {"alembic_version", "user_round_progress"}
        assert _snapshot_old_tables(conn, names) == before
        assert conn.scalar(select(func.count()).select_from(ROUND_PROGRESS)) == 0
        assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}),
                                    metadata_at(REVISION))
    command.downgrade(cfg, PREVIOUS)
    with scratch_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        assert set(inspect(conn).get_table_names()) == set(names) | {"alembic_version"}
        assert _snapshot_old_tables(conn, names) == before
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert _snapshot_old_tables(conn, names) == before


@pytest.fixture
def conn(scratch_engine: Engine) -> Iterator[Connection]:
    command.upgrade(migration_config(), REVISION)
    with scratch_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def head_conn(head_engine: Engine) -> Iterator[Connection]:
    """Current schema, for tests that go through the current ORM models."""
    with head_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


def _add_content(conn: Connection) -> dict[str, uuid.UUID]:
    level_id, topic_id, lesson_id, activity_id = [uuid.uuid4() for _ in range(4)]
    user_id = _user(conn)
    conn.execute(insert(LEVELS).values(id=level_id, name="Test", order_index=100))
    conn.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Test", order_index=1))
    conn.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Test", order_index=1))
    conn.execute(insert(ACTIVITIES).values(id=activity_id, lesson_id=lesson_id, round_number=1,
                                        round_type="learn", title="Test"))
    return {"user_id": user_id, "round_id": activity_id, "topic_id": topic_id,
            "level_id": level_id, "lesson_id": lesson_id}


@pytest.fixture
def content(conn: Connection) -> dict[str, uuid.UUID]:
    return _add_content(conn)


@pytest.fixture
def head_content(head_conn: Connection) -> dict[str, uuid.UUID]:
    return _add_content(head_conn)


def _values(content: dict[str, uuid.UUID], **overrides: Any) -> dict[str, Any]:
    return {"user_id": content["user_id"], "round_id": content["round_id"], **overrides}


def _violation(conn: Connection, statement: Any, error: type[Exception], constraint: str | None = None) -> None:
    with pytest.raises(IntegrityError) as caught, conn.begin_nested():
        conn.execute(statement)
    assert isinstance(caught.value.orig, error)
    if constraint:
        diag = getattr(caught.value.orig, "diag", None)
        assert diag is not None and diag.constraint_name == constraint


def test_defaults_from_server_and_orm_without_seeded_progress(head_conn: Connection, head_content) -> None:
    assert head_conn.scalar(select(func.count()).select_from(UserRoundProgress)) == 0
    # Text SQL omits all defaults so this checks the server rather than SQLAlchemy defaults.
    head_conn.execute(text("INSERT INTO user_round_progress (user_id, round_id) VALUES (:u, :r)"),
                 {"u": head_content["user_id"], "r": head_content["round_id"]})
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        stored = session.get(UserRoundProgress, (head_content["user_id"], head_content["round_id"]))
        assert stored is not None
        assert (stored.status, stored.stars, stored.attempts, stored.best_score, stored.completed_at) == (
            "locked", 0, 0, None, None,
        )
        assert stored.updated_at.tzinfo is not None and stored.updated_at.utcoffset() == timedelta(0)
        assert stored.updated_at == head_conn.scalar(text("SELECT CURRENT_TIMESTAMP"))
        other = UserRoundProgress(user_id=_user(head_conn), round_id=head_content["round_id"])
        session.add(other)
        session.flush()
        session.refresh(other)
        assert (other.status, other.stars, other.attempts, other.best_score, other.completed_at) == ("locked", 0, 0, None, None)
        assert other.user.id == other.user_id and other.activity.id == other.round_id
        assert other in other.user.round_progress and other in other.activity.round_progress


def test_pk_enforces_unique_pair_only(conn: Connection, content) -> None:
    conn.execute(insert(ROUND_PROGRESS).values(**_values(content)))
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content)), pg_errors.UniqueViolation, "pk_user_round_progress")
    other_user = _user(conn)
    conn.execute(insert(ROUND_PROGRESS).values(**_values(content, user_id=other_user)))
    other_round = uuid.uuid4()
    conn.execute(insert(ACTIVITIES).values(id=other_round, lesson_id=content["lesson_id"], round_number=2,
                                        round_type="recognition", title="Other"))
    conn.execute(insert(ROUND_PROGRESS).values(**_values(content, round_id=other_round)))
    assert conn.scalar(select(func.count()).select_from(ROUND_PROGRESS)) == 3


@pytest.mark.parametrize("field", ["user_id", "round_id"])
def test_foreign_keys_reject_unknown_user_or_activity(conn: Connection, content, field) -> None:
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content, **{field: uuid.uuid4()})), pg_errors.ForeignKeyViolation)


@pytest.mark.parametrize("status", ["locked", "unlocked", "completed"])
def test_status_stores_lowercase_without_completion_side_effects(conn: Connection, content, status) -> None:
    conn.execute(insert(ROUND_PROGRESS).values(**_values(content, status=status)))
    row = conn.execute(text("SELECT status, best_score, completed_at FROM user_round_progress")).one()
    assert tuple(row) == (status, None, None)


@pytest.mark.parametrize("status", ["LOCKED", "UNLOCKED", "COMPLETED", "in_progress", "failed", "passed"])
def test_invalid_status_rejected(conn: Connection, content, status) -> None:
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content, status=status)),
               pg_errors.CheckViolation, "ck_user_round_progress_status_valid")


@pytest.mark.parametrize("stars", [0, 3])
def test_star_boundaries_accepted(conn: Connection, content, stars) -> None:
    conn.execute(insert(ROUND_PROGRESS).values(**_values(content, stars=stars)))
    assert conn.scalar(select(ROUND_PROGRESS.c.stars)) == stars


@pytest.mark.parametrize("stars", [-1, 4])
def test_invalid_stars_rejected(conn: Connection, content, stars) -> None:
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content, stars=stars)),
               pg_errors.CheckViolation, "ck_user_round_progress_stars_range")


def test_negative_attempts_rejected(conn: Connection, content) -> None:
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content, attempts=-1)),
               pg_errors.CheckViolation, "ck_user_round_progress_attempts_nonnegative")


@pytest.mark.parametrize("score", [Decimal("0.0"), Decimal("69.9"), Decimal("70.0"), Decimal("80.0"), Decimal("100.0")])
def test_scores_roundtrip_as_exact_decimal(conn: Connection, content, score: Decimal) -> None:
    conn.execute(insert(ROUND_PROGRESS).values(**_values(content, best_score=score)))
    stored = conn.scalar(select(ROUND_PROGRESS.c.best_score))
    assert isinstance(stored, Decimal) and stored == score and stored.as_tuple().exponent == -1


@pytest.mark.parametrize("score", [Decimal("-0.1"), Decimal("100.1")])
def test_invalid_scores_rejected(conn: Connection, content, score: Decimal) -> None:
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content, best_score=score)),
               pg_errors.CheckViolation, "ck_user_round_progress_best_score_range")


@pytest.mark.parametrize("field", ["user_id", "round_id", "status", "stars", "attempts", "updated_at"])
def test_required_columns_reject_null(conn: Connection, content, field) -> None:
    _violation(conn, insert(ROUND_PROGRESS).values(**_values(content, **{field: null()})), pg_errors.NotNullViolation)


def test_timestamps_roundtrip_as_utc_and_completion_time_has_no_onupdate(head_conn: Connection, head_content) -> None:
    completed = datetime(2026, 10, 10, 7, 30, tzinfo=timezone(timedelta(hours=7)))
    head_conn.execute(insert(UserRoundProgress).values(**_values(head_content, status="completed", completed_at=completed)))
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        progress = session.get(UserRoundProgress, (head_content["user_id"], head_content["round_id"]))
        assert progress is not None and progress.completed_at is not None
        assert progress.completed_at == completed.astimezone(UTC)
        assert progress.completed_at.utcoffset() == timedelta(0)
        progress.attempts = 2
        session.flush()
        session.refresh(progress)
        assert progress.completed_at == completed.astimezone(UTC)


def test_orm_updated_at_uses_sqlalchemy_onupdate_without_sleep_or_db_trigger(head_conn: Connection, head_content) -> None:
    old = datetime(2000, 1, 1, tzinfo=UTC)
    head_conn.execute(insert(UserRoundProgress).values(**_values(head_content, updated_at=old)))
    head_conn.execute(text("UPDATE user_round_progress SET attempts = 1 WHERE user_id = :u AND round_id = :r"),
                 {"u": head_content["user_id"], "r": head_content["round_id"]})
    assert head_conn.scalar(select(UserRoundProgress.updated_at)) == old  # raw SQL has no automatic timestamp trigger
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        progress = session.get(UserRoundProgress, (head_content["user_id"], head_content["round_id"]))
        assert progress is not None
        progress.attempts = 2
        session.flush()
        session.refresh(progress)
        assert progress.updated_at > old
        assert progress.updated_at == head_conn.scalar(text("SELECT CURRENT_TIMESTAMP"))


@pytest.mark.parametrize("parent", [User, Activity])
@pytest.mark.parametrize("loaded", [False, True])
def test_parent_delete_policies_with_loaded_and_unloaded_children(
    head_conn: Connection, head_content, parent: type[User | Activity], loaded: bool,
) -> None:
    other_user = _user(head_conn)
    head_conn.execute(insert(UserRoundProgress), [_values(head_content), _values(head_content, user_id=other_user)])
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        instance = session.get(parent, head_content["user_id"] if parent is User else head_content["round_id"])
        assert instance is not None
        if loaded:
            assert instance.round_progress
        if parent is Activity:
            with pytest.raises(IntegrityError) as caught:
                session.delete(instance)
                session.flush()
            assert isinstance(caught.value.orig, pg_errors.ForeignKeyViolation)
            session.rollback()
        else:
            session.delete(instance)
            session.flush()
            assert head_conn.scalar(select(func.count()).select_from(UserRoundProgress).where(
                UserRoundProgress.user_id == head_content["user_id"],
            )) == 0
            assert head_conn.scalar(select(UserRoundProgress.user_id)) == other_user
            assert head_conn.scalar(select(Activity.id).where(Activity.id == head_content["round_id"])) == head_content["round_id"]


def test_progress_insert_updates_read_totals_without_mutating_topic_or_streak(head_conn: Connection, head_content) -> None:
    head_conn.execute(insert(UserTopicProgress).values(user_id=head_content["user_id"], topic_id=head_content["topic_id"], status="unlocked", stars=4))
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        user = session.get(User, head_content["user_id"])
        assert user is not None
        user.current_streak, user.last_learning_date = 2, date(2026, 10, 10)
        session.flush()
        # Full current-provider coverage lives in test_db_level_progress.
        before = TopicRepository(session).get_progress_totals_by_level(user.id)
        session.add(UserRoundProgress(**_values(head_content, status="completed", best_score=Decimal("100.0"), stars=3)))
        session.flush()
        session.expire_all()
        after = TopicRepository(session).get_progress_totals_by_level(user.id)
        # S7-BE-06 reads Round totals once available, while the stored Topic row stays unchanged.
        assert before[head_content["level_id"]].stars == 4
        assert after[head_content["level_id"]].stars == 3
        assert before[head_content["level_id"]].topics_completed == after[head_content["level_id"]].topics_completed == 0
        assert (user.current_streak, user.last_learning_date) == (2, date(2026, 10, 10))
        topic_progress = session.get(UserTopicProgress, (head_content["user_id"], head_content["topic_id"]))
        assert topic_progress is not None and (topic_progress.status, topic_progress.stars) == ("unlocked", 4)


def test_actual_schema_constraints_indexes_numeric_and_defaults(conn: Connection) -> None:
    inspector = inspect(conn)
    primary_key = inspector.get_pk_constraint("user_round_progress")
    assert primary_key["constrained_columns"] == ["user_id", "round_id"]
    assert primary_key["name"] == "pk_user_round_progress"
    assert not inspector.get_unique_constraints("user_round_progress")
    assert {item["name"]: item["column_names"] for item in inspector.get_indexes("user_round_progress")} == {
        "ix_user_round_progress_round_id": ["round_id"],
    }
    foreign_keys = {item["name"]: item for item in inspector.get_foreign_keys("user_round_progress")}
    assert foreign_keys["fk_user_round_progress_user_id_users"].get("options", {}).get("ondelete") == "CASCADE"
    assert foreign_keys["fk_user_round_progress_round_id_activities"]["referred_table"] == "activities"
    assert foreign_keys["fk_user_round_progress_round_id_activities"].get("options", {}).get("ondelete") == "RESTRICT"
    assert len(inspector.get_check_constraints("user_round_progress")) == 4
    columns = {item["name"]: item for item in inspector.get_columns("user_round_progress")}
    assert str(columns["best_score"]["type"]) == "NUMERIC(4, 1)" and columns["best_score"]["nullable"]
    assert columns["best_score"]["default"] is None
    assert columns["stars"]["default"] == columns["attempts"]["default"] == "0"
    assert columns["updated_at"]["default"] == "now()"


def test_nonempty_downgrade_is_rejected_before_schema_or_data_changes(scratch_engine: Engine) -> None:
    command.upgrade(migration_config(), REVISION)
    with scratch_engine.begin() as conn:
        user_id = _user(conn)
        activity_id = conn.execute(select(ACTIVITIES.c.id)).scalars().first()
        if activity_id is None:  # Also support running this test alone.
            level_id, topic_id, lesson_id, activity_id = [uuid.uuid4() for _ in range(4)]
            conn.execute(insert(LEVELS).values(id=level_id, name="Guard", order_index=300))
            conn.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Guard", order_index=1))
            conn.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Guard", order_index=1))
            conn.execute(insert(ACTIVITIES).values(id=activity_id, lesson_id=lesson_id, round_number=1, round_type="learn", title="Guard"))
        conn.execute(insert(ROUND_PROGRESS).values(user_id=user_id, round_id=activity_id, best_score=Decimal("80.0")))
        names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
        before = _snapshot_old_tables(conn, names)
    try:
        with pytest.raises(RuntimeError, match="Refusing to drop non-empty table user_round_progress"):
            command.downgrade(migration_config(), PREVIOUS)
        with scratch_engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            assert _snapshot_old_tables(conn, names) == before
    finally:
        with scratch_engine.begin() as conn:
            conn.execute(delete(ROUND_PROGRESS).where(ROUND_PROGRESS.c.user_id == user_id))
            conn.execute(delete(USERS).where(USERS.c.id == user_id))
