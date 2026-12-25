r"""Real PostgreSQL vocabulary progress and migration verification.

From backend, create the guarded scratch DB, then set ELA_RUN_DB_TESTS=1 and run
pytest -q tests/test_db_vocabulary_progress.py. Only the fixture's random schema
in the validated local scratch database is migrated and removed.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from app.core.config import settings
from app.models import (
    User,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
    Vocabulary,
)
from app.models.progress import VOCABULARY_STATUS_VALUES
from psycopg2 import errors as pg_errors
from sqlalchemy import (
    DateTime,
    create_engine,
    delete,
    func,
    insert,
    inspect,
    literal_column,
    null,
    select,
    text,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from tests import db_guard
from tests.schema_history import metadata_at
from tests.test_db_activity_question import _snapshot_old_tables
from tests.test_db_round_progress import _user, _violation
from tests.test_db_level_progress import scratch_engine as level_scratch_engine
from tests.test_migration_vocabulary_progress import (
    PREVIOUS,
    REVISION,
    migration_config,
)

# Rows at old revisions go through that revision's own tables, never the current models.
_old = metadata_at(REVISION).tables
LEVELS = _old["levels"]
TOPICS = _old["topics"]
LESSONS = _old["lessons"]
TOPIC_PROGRESS = _old["user_topic_progress"]
ACTIVITIES = _old["activities"]
QUESTIONS = _old["questions"]
VOCABULARIES = _old["vocabularies"]
ROUND_PROGRESS = _old["user_round_progress"]
VOCABULARY_PROGRESS = _old["user_vocabulary_progress"]

@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    schema = f"vocabulary_progress_{uuid.uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool)
    isolated_url = target.update_query_dict({"options": f"-csearch_path={schema} -ctimezone=Asia/Ho_Chi_Minh"})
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


def _content(conn: Connection) -> dict[str, uuid.UUID]:
    user_id = _user(conn)
    level_id, topic_id, lesson_id, activity_id, vocabulary_id = [uuid.uuid4() for _ in range(5)]
    order_index = (conn.scalar(select(func.max(LEVELS.c.order_index))) or 0) + 1
    conn.execute(insert(LEVELS).values(id=level_id, name="Sentinel", order_index=order_index))
    conn.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Giữ nguyên", order_index=1))
    conn.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Sentinel", order_index=1))
    conn.execute(insert(ACTIVITIES).values(id=activity_id, lesson_id=lesson_id, round_number=1,
                                        round_type="learn", title="Sentinel"))
    conn.execute(insert(VOCABULARIES).values(id=vocabulary_id, word="Hello", meaning="Xin chào",
                                          phonetic="/həˈləʊ/", audio_url="media/audio/hello.v1.mp3",
                                          part_of_speech="interjection", topic_id=topic_id, level_id=level_id))
    return {"user_id": user_id, "vocabulary_id": vocabulary_id, "topic_id": topic_id,
            "level_id": level_id, "round_id": activity_id}


def test_migration_roundtrip_preserves_all_old_schema_and_data(scratch_engine: Engine) -> None:
    cfg = migration_config()
    with scratch_engine.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
        content = _content(conn)
        conn.execute(insert(QUESTIONS).values(type="learn_card", prompt="Chào", source="round",
                                            activity_id=content["round_id"],
                                            payload={"vocabularyId": str(content["vocabulary_id"])}))
        conn.execute(insert(TOPIC_PROGRESS).values(user_id=content["user_id"], topic_id=content["topic_id"],
                                                     status="unlocked", stars=4))
        conn.execute(insert(ROUND_PROGRESS).values(user_id=content["user_id"], round_id=content["round_id"],
                                                     status="completed", best_score=Decimal("80.0"), stars=2))
        before = _snapshot_old_tables(conn, names)
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert set(inspect(conn).get_table_names()) == set(names) | {"alembic_version", "user_vocabulary_progress"}
        assert _snapshot_old_tables(conn, names) == before
        assert conn.scalar(select(func.count()).select_from(VOCABULARY_PROGRESS)) == 0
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


# Tests using the current ORM models need the current head; only the migration
# tests stay pinned to REVISION, whose schema lacks every later column.
head_engine = level_scratch_engine


@pytest.fixture
def conn(head_engine: Engine) -> Iterator[Connection]:
    with head_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def content(conn: Connection) -> dict[str, uuid.UUID]:
    return _content(conn)


def _values(content: dict[str, uuid.UUID], **overrides: Any) -> dict[str, Any]:
    return {"user_id": content["user_id"], "vocabulary_id": content["vocabulary_id"], **overrides}


def test_server_and_orm_defaults_without_automatic_progress(conn: Connection, content) -> None:
    assert conn.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 0
    conn.execute(text("INSERT INTO user_vocabulary_progress (user_id, vocabulary_id) VALUES (:u, :v)"),
                 {"u": content["user_id"], "v": content["vocabulary_id"]})
    with Session(conn, join_transaction_mode="create_savepoint") as session:
        stored = session.get(UserVocabularyProgress, (content["user_id"], content["vocabulary_id"]))
        other = UserVocabularyProgress(user_id=_user(conn), vocabulary_id=content["vocabulary_id"])
        session.add(other)
        session.flush()
        session.refresh(other)
        for row in (stored, other):
            assert row is not None
            assert (row.status, row.is_in_flashcard, row.repetition_count, row.interval, row.ease_factor) == (
                "new", False, 0, 0, Decimal("2.5"),
            )
            assert (row.last_reviewed, row.next_review, row.added_to_flashcard_at) == (None, None, None)
            assert row.user.id == row.user_id and row.vocabulary.id == row.vocabulary_id
            assert row in row.user.vocabulary_progress and row in row.vocabulary.vocabulary_progress


@pytest.mark.parametrize("status", VOCABULARY_STATUS_VALUES)
def test_all_lowercase_statuses_and_learned_semantics(conn: Connection, content, status) -> None:
    flag = status not in {"new", "skipped"}
    conn.execute(insert(UserVocabularyProgress).values(**_values(content, status=status, is_in_flashcard=flag)))
    row = conn.execute(select(UserVocabularyProgress.__table__)).mappings().one()
    assert row["status"] == status and row["is_in_flashcard"] is flag
    # SKIPPED counts as learned despite not belonging to Flashcard.
    count = conn.scalar(select(func.count()).select_from(UserVocabularyProgress).where(UserVocabularyProgress.status != "new"))
    assert count == (0 if status == "new" else 1)


def test_composite_pk_only_restricts_duplicate_pair(conn: Connection, content) -> None:
    conn.execute(insert(UserVocabularyProgress).values(**_values(content)))
    _violation(conn, insert(UserVocabularyProgress).values(**_values(content)),
               pg_errors.UniqueViolation, "pk_user_vocabulary_progress")
    conn.execute(insert(UserVocabularyProgress).values(**_values(content, user_id=_user(conn))))
    other_vocab = uuid.uuid4()
    conn.execute(insert(Vocabulary).values(id=other_vocab, word="Hello", meaning="Chào", part_of_speech="interjection",
                                          phonetic="/həˈləʊ/", audio_url="media/audio/hello.v1.mp3",
                                          topic_id=content["topic_id"], level_id=content["level_id"]))
    conn.execute(insert(UserVocabularyProgress).values(**_values(content, vocabulary_id=other_vocab)))
    assert conn.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 3


@pytest.mark.parametrize("field", ["user_id", "vocabulary_id"])
def test_missing_fk_rejected(conn: Connection, content, field) -> None:
    _violation(conn, insert(UserVocabularyProgress).values(**_values(content, **{field: uuid.uuid4()})), pg_errors.ForeignKeyViolation)


@pytest.mark.parametrize("status", [s.upper() for s in VOCABULARY_STATUS_VALUES] + ["unknown"])
def test_invalid_status_rejected(conn: Connection, content, status) -> None:
    _violation(conn, insert(UserVocabularyProgress).values(**_values(content, status=status)),
               pg_errors.CheckViolation)


@pytest.mark.parametrize("field", ["user_id", "vocabulary_id", "status", "is_in_flashcard", "repetition_count", "interval", "ease_factor"])
def test_required_fields_reject_null(conn: Connection, content, field) -> None:
    _violation(conn, insert(UserVocabularyProgress).values(**_values(content, **{field: null()})), pg_errors.NotNullViolation)


@pytest.mark.parametrize("field", ["repetition_count", "interval"])
def test_negative_counters_rejected(conn: Connection, content, field) -> None:
    _violation(conn, insert(UserVocabularyProgress).values(**_values(content, **{field: -1})),
               pg_errors.CheckViolation, f"ck_user_vocabulary_progress_{field}_nonnegative")


@pytest.mark.parametrize("factor", [Decimal("1.3"), Decimal("2.5"), Decimal("2.512345678901234567890123456789"), Decimal("123456789012345678901234567890.123456789")])
def test_ease_factor_exact_decimal_without_small_precision_or_ceiling(conn: Connection, content, factor) -> None:
    conn.execute(insert(UserVocabularyProgress).values(**_values(content, ease_factor=factor)))
    stored = conn.scalar(select(UserVocabularyProgress.ease_factor))
    assert isinstance(stored, Decimal) and stored == factor


@pytest.mark.parametrize("factor", ["1.299", "0", "-1", "NaN", "Infinity", "-Infinity"])
def test_small_and_nonfinite_ease_factor_rejected(conn: Connection, content, factor) -> None:
    value = literal_column(f"'{factor}'::numeric")  # Fixed test cases, never user input.
    _violation(conn, insert(UserVocabularyProgress).values(**_values(content, ease_factor=value)),
               pg_errors.CheckViolation, "ck_user_vocabulary_progress_ease_factor_min_finite")


@pytest.mark.parametrize("status", VOCABULARY_STATUS_VALUES)
def test_status_flashcard_inconsistency_rejected(conn: Connection, content, status) -> None:
    _violation(conn, insert(UserVocabularyProgress).values(**_values(
        content, status=status, is_in_flashcard=status in {"new", "skipped"},
    )), pg_errors.CheckViolation, "ck_user_vocabulary_progress_status_flashcard_consistent")


def test_c1_storage_supports_add_skip_and_fresh_add_without_deleting_row(conn: Connection, content) -> None:
    first = datetime(2026, 10, 10, 7, 30, tzinfo=timezone(timedelta(hours=7)))
    conn.execute(insert(UserVocabularyProgress).values(**_values(
        content, status="in_flashcard", is_in_flashcard=True, next_review=first, added_to_flashcard_at=first,
    )))
    with Session(conn, join_transaction_mode="create_savepoint") as session:
        progress = session.get(UserVocabularyProgress, (content["user_id"], content["vocabulary_id"]))
        assert progress is not None and progress.next_review == progress.added_to_flashcard_at == first
        # Test fixtures set the C1 states explicitly; no action/Undo service exists here.
        progress.status, progress.is_in_flashcard = "skipped", False
        progress.repetition_count, progress.interval, progress.ease_factor = 0, 0, Decimal("2.5")
        progress.last_reviewed = progress.next_review = progress.added_to_flashcard_at = None
        session.flush()
        session.refresh(progress)
        assert progress.status == "skipped" and progress.next_review is progress.added_to_flashcard_at is None
        assert conn.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 1
        second = first + timedelta(days=2)
        progress.status, progress.is_in_flashcard = "in_flashcard", True
        progress.next_review = progress.added_to_flashcard_at = second
        session.flush()
        session.refresh(progress)
        assert progress.added_to_flashcard_at == second and progress.last_reviewed is None


def test_again_zero_repetition_preserves_history_and_timestamp_instants(conn: Connection, content) -> None:
    instant = datetime(2026, 10, 10, 7, 30, tzinfo=timezone(timedelta(hours=7)))
    conn.execute(insert(UserVocabularyProgress).values(**_values(
        content, status="learning", is_in_flashcard=True, repetition_count=0, interval=1,
        last_reviewed=instant, next_review=instant - timedelta(hours=1), added_to_flashcard_at=instant - timedelta(days=1),
    )))
    conn.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
    with Session(conn, join_transaction_mode="create_savepoint") as session:
        progress = session.get(UserVocabularyProgress, (content["user_id"], content["vocabulary_id"]))
        assert progress is not None and progress.repetition_count == 0
        for stored, expected in ((progress.last_reviewed, instant), (progress.next_review, instant - timedelta(hours=1)),
                                 (progress.added_to_flashcard_at, instant - timedelta(days=1))):
            assert stored is not None and stored.tzinfo is not None
            assert stored.astimezone(UTC) == expected.astimezone(UTC)
        progress.interval = 4
        session.flush()
        session.refresh(progress)
        assert progress.added_to_flashcard_at == instant - timedelta(days=1)
        assert progress.last_reviewed == instant and progress.status == "learning"


@pytest.mark.parametrize("parent", [User, Vocabulary])
@pytest.mark.parametrize("loaded", [False, True])
def test_parent_deletion_policies_loaded_and_unloaded(conn: Connection, content, parent, loaded) -> None:
    other_user = _user(conn)
    conn.execute(insert(UserVocabularyProgress), [_values(content), _values(content, user_id=other_user)])
    with Session(conn, join_transaction_mode="create_savepoint") as session:
        instance = session.get(parent, content["user_id"] if parent is User else content["vocabulary_id"])
        assert instance is not None
        if loaded:
            assert instance.vocabulary_progress
        if parent is Vocabulary:
            with pytest.raises(IntegrityError) as caught:
                session.delete(instance)
                session.flush()
            assert isinstance(caught.value.orig, pg_errors.ForeignKeyViolation)
            session.rollback()
            assert conn.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 2
        else:
            session.delete(instance)
            session.flush()
            assert conn.scalar(select(UserVocabularyProgress.user_id)) == other_user
            assert conn.scalar(select(Vocabulary.id).where(Vocabulary.id == content["vocabulary_id"])) == content["vocabulary_id"]


def test_progress_has_no_side_effects_on_content_streak_or_other_progress(conn: Connection, content) -> None:
    conn.execute(text("UPDATE users SET current_streak = 2, last_learning_date = '2026-10-10' WHERE id = :id"),
                 {"id": content["user_id"]})
    conn.execute(insert(UserTopicProgress).values(user_id=content["user_id"], topic_id=content["topic_id"], status="unlocked", stars=4))
    conn.execute(insert(UserRoundProgress).values(user_id=content["user_id"], round_id=content["round_id"], stars=2))
    names = ["users", "user_topic_progress", "user_round_progress", "vocabularies"]
    before = _snapshot_old_tables(conn, names)
    with Session(conn, join_transaction_mode="create_savepoint") as session:
        session.add(UserVocabularyProgress(**_values(content, status="skipped")))
        session.flush()
        assert _snapshot_old_tables(conn, names) == before


def test_actual_postgresql_catalog_defaults_checks_and_indexes(conn: Connection) -> None:
    inspector = inspect(conn)
    table = "user_vocabulary_progress"
    primary_key = inspector.get_pk_constraint(table)
    assert primary_key["constrained_columns"] == ["user_id", "vocabulary_id"]
    assert primary_key["name"] == "pk_user_vocabulary_progress"
    assert not inspector.get_unique_constraints(table)
    assert {i["name"]: i["column_names"] for i in inspector.get_indexes(table)} == {
        "ix_user_vocabulary_progress_vocabulary_id": ["vocabulary_id"],
    }
    fks = {f["constrained_columns"][0]: f for f in inspector.get_foreign_keys(table)}
    assert fks["user_id"]["referred_table"] == "users" and fks["user_id"].get("options", {}).get("ondelete") == "CASCADE"
    assert fks["vocabulary_id"]["referred_table"] == "vocabularies" and fks["vocabulary_id"].get("options", {}).get("ondelete") == "RESTRICT"
    assert len(inspector.get_check_constraints(table)) == 6
    columns = {c["name"]: c for c in inspector.get_columns(table)}
    assert str(columns["ease_factor"]["type"]) == "NUMERIC"
    assert columns["ease_factor"]["default"] == "2.5"
    assert columns["repetition_count"]["default"] == columns["interval"]["default"] == "0"
    assert columns["status"]["default"] == "'new'::character varying" and columns["is_in_flashcard"]["default"] == "false"
    for name in ("last_reviewed", "next_review", "added_to_flashcard_at"):
        column = columns[name]
        assert isinstance(column["type"], DateTime) and column["type"].timezone
        assert column["nullable"] and column["default"] is None


def test_nonempty_downgrade_refuses_before_schema_or_data_changes(scratch_engine: Engine) -> None:
    command.upgrade(migration_config(), REVISION)
    with scratch_engine.begin() as conn:
        content = _content(conn)
        conn.execute(insert(VOCABULARY_PROGRESS).values(**_values(content, status="skipped")))
        names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
        before = _snapshot_old_tables(conn, names)
    try:
        with pytest.raises(RuntimeError, match="Refusing to drop non-empty table user_vocabulary_progress"):
            command.downgrade(migration_config(), PREVIOUS)
        with scratch_engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            assert _snapshot_old_tables(conn, names) == before
    finally:
        with scratch_engine.begin() as conn:
            conn.execute(delete(VOCABULARY_PROGRESS).where(VOCABULARY_PROGRESS.c.user_id == content["user_id"]))

