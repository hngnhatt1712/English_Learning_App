"""Real PostgreSQL ALTER and Sprint 4 -> head chain acceptance.

Set ELA_RUN_DB_TESTS=1. Each test owns a random schema in db_guard's scratch DB.
Sprint 4 fixtures use reflected revision tables, never head metadata/create_all
or the content seed. Media strings are storage fixtures, not HTTP/file checks.
"""
from __future__ import annotations

import copy
import json
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.database.base import Base
from app.models import Topic, Vocabulary
from psycopg2 import errors as pg_errors
from sqlalchemy import (
    MetaData,
    Table,
    create_engine,
    event,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateIndex, CreateSchema, DropSchema

from tests import db_guard
from tests.schema_history import AUTH_VERSION, REMINDER_RETRY, metadata_at
from tests.test_db_activity_question import _snapshot_old_tables
from tests.test_migration_vocabulary import migration_config
from tests.test_migration_vocabulary_required_media import (
    PREVIOUS,
    REVISION,
    SPRINT4_CONTENT,
    SPRINT5_TABLES,
)


@dataclass
class Lab:
    engine: Engine
    config: Config


@pytest.fixture
def lab() -> Iterator[Lab]:
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    schema = f"vocabulary_required_{uuid.uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool)
    isolated = target.update_query_dict({"options": f"-csearch_path={schema} -ctimezone=UTC"})
    engine = create_engine(isolated, poolclass=NullPool)
    cfg = migration_config()
    created = False
    try:
        try:
            with admin.begin() as conn:
                assert conn.scalar(text("SELECT current_database()")) == target.database
                db_guard.assert_primary(conn)
                conn.execute(CreateSchema(schema))
                created = True
        except SQLAlchemyError as exc:
            pytest.fail("Scratch PostgreSQL unavailable: " + db_guard.scrub(str(exc), target), pytrace=False)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT current_schema()")) == schema
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(db_guard.settings, "DATABASE_URL", isolated.render_as_string(hide_password=False))
            yield Lab(engine, cfg)
    finally:
        engine.dispose()
        if created:
            with admin.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@dataclass
class OldContent:
    levels: list[uuid.UUID]
    topics: list[uuid.UUID]
    lessons: list[uuid.UUID]
    users: list[uuid.UUID]


def _table(conn: Connection, name: str) -> Table:
    # Reads/inserts only need this revision's columns; avoid recursively reflecting
    # every referenced table for each PK snapshot and constraint fixture.
    return Table(name, MetaData(), autoload_with=conn, resolve_fks=False)


def _sprint4_rows(conn: Connection) -> OldContent:
    """Revision-aware SQL fixtures: 3 Levels x 3 Topics x 1 Lesson, two users."""
    levels = [uuid.UUID(int=10 + n) for n in range(3)]
    topics = [uuid.UUID(int=100 + n) for n in range(9)]
    lessons = [uuid.UUID(int=200 + n) for n in range(9)]
    users = [uuid.UUID(int=1000 + n) for n in range(2)]
    conn.execute(_table(conn, "levels").insert(), [
        {"id": key, "name": f"Level {n + 1}", "order_index": n + 1} for n, key in enumerate(levels)
    ])
    conn.execute(_table(conn, "topics").insert(), [
        {"id": key, "level_id": levels[n // 3], "name": f"Chủ đề {n + 1}",
         "order_index": n % 3 + 1, "theme_key": "default"} for n, key in enumerate(topics)
    ])
    conn.execute(_table(conn, "lessons").insert(), [
        {"id": key, "topic_id": topics[n], "title": f"Bài học {n + 1}", "order_index": 1}
        for n, key in enumerate(lessons)
    ])
    conn.execute(_table(conn, "users").insert(), [
        {"id": key, "username": f"migration_user_{n}", "email": f"migration_{n}@example.test",
         "password_hash": "test-only", "selected_level_id": levels[n * 2], "current_streak": n + 2}
        for n, key in enumerate(users)
    ])
    conn.execute(_table(conn, "user_topic_progress").insert(), [
        {"user_id": users[0], "topic_id": topics[0], "status": "completed", "stars": 11},
        {"user_id": users[0], "topic_id": topics[6], "status": "locked", "stars": 0},
        {"user_id": users[1], "topic_id": topics[3], "status": "unlocked", "stars": 2},
    ])
    return OldContent(levels, topics, lessons, users)


def _prepare(lab: Lab, revision: str = PREVIOUS) -> OldContent:
    command.upgrade(lab.config, revision)
    with lab.engine.begin() as conn:
        return _sprint4_rows(conn)


def _snapshot(conn: Connection, names: list[str] | None = None):
    names = names if names is not None else sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
    state = json.loads(_snapshot_old_tables(conn, names))
    # Canonical row contents keyed by actual revision PK, including composite PKs.
    for name in names:
        table = _table(conn, name)
        primary_key = list(table.primary_key.columns)
        rows = conn.execute(select(table).order_by(*primary_key)).mappings()
        state[name]["data"] = {
            json.dumps([row[column.name] for column in primary_key], default=str):
                json.loads(json.dumps(dict(row), default=str)) for row in rows
        }
    return state


def _later_names(old_revision: str, new_revision: str) -> dict[str, set[str]]:
    """Per old table: columns, constraints and indexes that later revisions added or redefined."""
    def objects(table: Table) -> dict[str, str]:
        named = {str(item.name): "" for item in (*table.columns, *table.constraints)}
        return named | {str(index.name): str(CreateIndex(index).compile(dialect=postgresql.dialect()))
                        for index in table.indexes}

    new = metadata_at(new_revision).tables
    return {name: {key for key, _ in objects(new[name]).items() - objects(table).items()}
            for name, table in metadata_at(old_revision).tables.items()}


def _without(state, names: dict[str, set[str]]):
    """The snapshot minus exactly those objects; everything else must still match."""
    state = copy.deepcopy(state)
    for table, later in names.items():
        for kind in ("columns", "checks", "unique", "fks", "indexes"):
            state[table][kind] = [item for item in state[table][kind] if item["name"] not in later]
        state[table]["data"] = {key: {column: value for column, value in row.items() if column not in later}
                                for key, row in state[table]["data"].items()}
    return state


def _revision(conn: Connection) -> str:
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def _nullability(conn: Connection) -> dict[str, bool]:
    return {column["name"]: column["nullable"] for column in inspect(conn).get_columns("vocabularies")
            if column["name"] in {"phonetic", "audio_url"}}


def _vocabulary(conn: Connection, content: OldContent, **overrides: Any) -> uuid.UUID:
    values: dict[str, Any] = {"id": uuid.uuid4(), "topic_id": content.topics[0], "level_id": content.levels[0],
              "word": "apple", "meaning": "quả táo", "part_of_speech": "noun", "phonetic": "/ˈæp.əl/",
              "audio_url": "media/audio/apple.v1.mp3", "example": None, "image_url": None, **overrides}
    conn.execute(_table(conn, "vocabularies").insert().values(**values))
    return values["id"]


def _activity(conn: Connection, content: OldContent) -> uuid.UUID:
    key = uuid.uuid4()
    conn.execute(_table(conn, "activities").insert().values(
        id=key, lesson_id=content.lessons[0], title="Learn", round_number=1, round_type="learn",
    ))
    return key


@contextmanager
def _sql_trace() -> Iterator[list[str]]:
    statements: list[str] = []

    def record(_conn, _cursor, statement, _parameters, _context, _many):
        statements.append(statement)

    # Alembic creates its own Engine; listen at class level and always remove.
    event.listen(Engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def test_empty_vocabulary_upgrade_and_head_metadata_match(lab):
    _prepare(lab)
    command.upgrade(lab.config, "head")
    with lab.engine.connect() as conn:
        assert _revision(conn) == ScriptDirectory.from_config(lab.config).get_current_head()
        assert _nullability(conn) == {"phonetic": False, "audio_url": False}
        assert conn.scalar(select(func.count()).select_from(_table(conn, "vocabularies"))) == 0
        assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)


def test_valid_content_progress_and_all_other_schema_survive_alter_roundtrip(lab):
    content = _prepare(lab)
    with lab.engine.begin() as conn:
        vocabulary_id = _vocabulary(conn, content)
        activity_id = _activity(conn, content)
        conn.execute(_table(conn, "user_round_progress").insert().values(
            user_id=content.users[0], round_id=activity_id, status="completed", stars=3, attempts=2,
        ))
        conn.execute(_table(conn, "user_vocabulary_progress").insert().values(
            user_id=content.users[0], vocabulary_id=vocabulary_id,
        ))
        before = _snapshot(conn)
    command.upgrade(lab.config, REVISION)
    expected = copy.deepcopy(before)
    for column in expected["vocabularies"]["columns"]:
        if column["name"] in {"phonetic", "audio_url"}:
            column["nullable"] = False
    with lab.engine.connect() as conn:
        assert _snapshot(conn) == expected
        stored = conn.execute(select(_table(conn, "vocabularies"))).mappings().one()
        assert stored["id"] == vocabulary_id and stored["phonetic"] == "/ˈæp.əl/"
        assert stored["audio_url"] == "media/audio/apple.v1.mp3"
        assert stored["example"] is None and stored["image_url"] is None
    command.downgrade(lab.config, PREVIOUS)
    with lab.engine.connect() as conn:
        assert _revision(conn) == PREVIOUS
        assert _nullability(conn) == {"phonetic": True, "audio_url": True}
        assert _snapshot(conn) == before
    command.upgrade(lab.config, REVISION)
    with lab.engine.connect() as conn:
        assert _revision(conn) == REVISION and _snapshot(conn) == expected


@pytest.mark.parametrize("missing", [{"phonetic": None}, {"audio_url": None},
                                     {"phonetic": None, "audio_url": None}])
def test_null_preflight_refuses_before_mutation_and_rolls_back(lab, missing):
    content = _prepare(lab)
    with lab.engine.begin() as conn:
        vocabulary_id = _vocabulary(conn, content, **missing)
        before = _snapshot(conn)
    with _sql_trace() as statements, pytest.raises(RuntimeError, match="Supply real phonetic and audio media paths"):
        command.upgrade(lab.config, "head")
    assert not any(sql.lstrip().upper().startswith("ALTER TABLE") for sql in statements)
    with lab.engine.connect() as conn:
        assert _revision(conn) == PREVIOUS
        assert _nullability(conn) == {"phonetic": True, "audio_url": True}
        assert _snapshot(conn) == before
    # Explicit fixture correction uses actual content; migration never fills/deletes rows.
    with lab.engine.begin() as conn:
        vocabulary = _table(conn, "vocabularies")
        conn.execute(vocabulary.update().where(vocabulary.c.id == vocabulary_id).values(
            phonetic="/ˈæp.əl/", audio_url="media/audio/apple.v1.mp3",
        ))
    command.upgrade(lab.config, REVISION)
    with lab.engine.connect() as conn:
        assert _revision(conn) == REVISION
        assert conn.scalar(select(_table(conn, "vocabularies").c.id)) == vocabulary_id


def test_upgrade_second_alter_database_failure_rolls_back_first_alter(lab):
    content = _prepare(lab)
    with lab.engine.begin() as conn:
        _vocabulary(conn, content)
        before = _snapshot(conn)
    executed = []

    def fail_second_alter(_conn, _cursor, statement, parameters, _context, _many):
        if statement.startswith("ALTER TABLE vocabularies ALTER COLUMN"):
            executed.append(statement)
            if "audio_url SET NOT NULL" in statement:
                # Fault injection reaches PostgreSQL after the real first ALTER.
                return statement.replace("audio_url", "missing_test_column"), parameters
        return statement, parameters

    event.listen(Engine, "before_cursor_execute", fail_second_alter, retval=True)
    try:
        with pytest.raises(ProgrammingError) as caught:
            command.upgrade(lab.config, "head")
        assert isinstance(caught.value.orig, pg_errors.UndefinedColumn)
    finally:
        event.remove(Engine, "before_cursor_execute", fail_second_alter)
    assert len(executed) == 2 and "phonetic SET NOT NULL" in executed[0]
    with lab.engine.connect() as conn:
        assert _revision(conn) == PREVIOUS
        assert _nullability(conn) == {"phonetic": True, "audio_url": True}
        assert _snapshot(conn) == before
    command.upgrade(lab.config, REVISION)
    with lab.engine.connect() as conn:
        assert _revision(conn) == REVISION


@pytest.mark.parametrize("column", ["phonetic", "audio_url"])
def test_head_database_rejects_null(lab, column):
    content = _prepare(lab, REVISION)
    with lab.engine.begin() as conn:
        with pytest.raises(IntegrityError) as caught, conn.begin_nested():
            _vocabulary(conn, content, **{column: None})
        assert isinstance(caught.value.orig, pg_errors.NotNullViolation)
        assert caught.value.orig.diag.column_name == column


def test_head_does_not_invent_path_or_nonempty_constraints(lab):
    content = _prepare(lab, REVISION)
    with lab.engine.begin() as conn:
        _vocabulary(conn, content, phonetic="", audio_url="")
        key = _vocabulary(conn, content, audio_url="https://example.test/audio.mp3")
        vocabulary = _table(conn, "vocabularies")
        assert conn.scalar(select(vocabulary.c.audio_url).where(vocabulary.c.id == key)) == "https://example.test/audio.mp3"
        assert {c["name"] for c in inspect(conn).get_check_constraints("vocabularies")} == {
            "ck_vocabularies_part_of_speech_valid",
        }


@pytest.mark.parametrize("invalid", ["activity_lesson", "question_activity", "vocabulary_topic_level",
                                     "round_user", "round_activity", "vocabulary_progress_user",
                                     "vocabulary_progress_vocabulary"])
def test_head_foreign_keys_for_all_five_sprint5_tables(lab, invalid):
    content = _prepare(lab, REVISION)
    with lab.engine.begin() as conn:
        vocabulary_id, activity_id, absent = _vocabulary(conn, content), _activity(conn, content), uuid.uuid4()
        if invalid == "activity_lesson":
            table, values = "activities", {"id": uuid.uuid4(), "lesson_id": absent, "title": "Learn", "round_number": 1, "round_type": "learn"}
        elif invalid == "question_activity":
            table, values = "questions", {"id": uuid.uuid4(), "type": "learn_card", "prompt": "Learn", "source": "round",
                                           "activity_id": absent, "payload": {"vocabularyId": str(vocabulary_id)}}
        elif invalid == "vocabulary_topic_level":
            table, values = "vocabularies", {"id": uuid.uuid4(), "topic_id": content.topics[0], "level_id": content.levels[1],
                                              "word": "apple", "meaning": "quả táo", "part_of_speech": "noun",
                                              "phonetic": "/ˈæp.əl/", "audio_url": "media/audio/apple.v1.mp3"}
        elif invalid.startswith("round_"):
            table, values = "user_round_progress", {"user_id": absent if invalid == "round_user" else content.users[0],
                                                    "round_id": absent if invalid == "round_activity" else activity_id}
        else:
            table, values = "user_vocabulary_progress", {
                "user_id": absent if invalid == "vocabulary_progress_user" else content.users[0],
                "vocabulary_id": absent if invalid == "vocabulary_progress_vocabulary" else vocabulary_id,
            }
        with pytest.raises(IntegrityError) as caught, conn.begin_nested():
            conn.execute(_table(conn, table).insert().values(**values))
        assert isinstance(caught.value.orig, pg_errors.ForeignKeyViolation)


def test_head_topic_relationship_still_owns_both_association_keys(lab):
    content = _prepare(lab, "head")  # Uses the current ORM models.
    with lab.engine.connect() as conn, conn.begin(), Session(conn, join_transaction_mode="create_savepoint") as db:
        first, other = db.get(Topic, content.topics[0]), db.get(Topic, content.topics[3])
        assert first is not None and other is not None
        vocabulary = Vocabulary(word="apple", meaning="quả táo", part_of_speech="noun", phonetic="/ˈæp.əl/",
                                audio_url="media/audio/apple.v1.mp3", topic=first)
        db.add(vocabulary)
        db.flush()
        assert (vocabulary.topic_id, vocabulary.level_id) == (first.id, content.levels[0])
        vocabulary.topic = other
        db.flush()
        db.expire_all()
        assert (vocabulary.topic_id, vocabulary.level_id, vocabulary.level.id) == (
            other.id, content.levels[1], content.levels[1],
        )


def test_complete_chain_from_populated_sprint4_preserves_rows_relations_and_schema(lab):
    head = ScriptDirectory.from_config(lab.config).get_current_head()
    assert head is not None
    _prepare(lab, SPRINT4_CONTENT)
    with lab.engine.connect() as conn:
        assert _revision(conn) == SPRINT4_CONTENT
        before = _snapshot(conn)
        names = list(before)
        assert [len(before[name]["data"]) for name in ("levels", "topics", "lessons", "users", "user_topic_progress")] == [3, 9, 9, 2, 3]

    # REMINDER_RETRY is the newest revision that existing accounts may leave again.
    for _ in range(2):
        command.upgrade(lab.config, REMINDER_RETRY)
        later = _later_names(SPRINT4_CONTENT, REMINDER_RETRY)
        with lab.engine.connect() as conn:
            assert _revision(conn) == REMINDER_RETRY
            assert _without(_snapshot(conn, names), later) == _without(before, later)
        command.downgrade(lab.config, SPRINT4_CONTENT)
        with lab.engine.connect() as conn:
            assert _revision(conn) == SPRINT4_CONTENT
            assert not SPRINT5_TABLES & set(inspect(conn).get_table_names())
            assert _snapshot(conn) == before

    later = _later_names(SPRINT4_CONTENT, head)
    assert "uq_topics_id_level_id" in later["topics"] and later["users"] == {
        "auth_version", "ck_users_auth_version_nonnegative",
    }
    command.upgrade(lab.config, "head")
    with lab.engine.connect() as conn:
        assert _revision(conn) == head
        assert SPRINT5_TABLES <= set(inspect(conn).get_table_names())
        assert all(conn.scalar(select(func.count()).select_from(_table(conn, name))) == 0 for name in SPRINT5_TABLES)
        assert _nullability(conn) == {"phonetic": False, "audio_url": False}
        assert _without(_snapshot(conn, names), later) == _without(before, later)
        assert not compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        head_state = _snapshot(conn)
    with _sql_trace() as statements:
        command.upgrade(lab.config, "head")
    assert not any(sql.lstrip().upper().startswith(("ALTER ", "CREATE ", "DROP ")) for sql in statements)
    with lab.engine.connect() as conn:
        assert _snapshot(conn) == head_state
    # AUTH_VERSION deliberately refuses to be undone while accounts exist, so that
    # a revoked token cannot come back to life. The whole chain must roll back.
    with pytest.raises(DBAPIError, match="Refusing auth version downgrade"):
        command.downgrade(lab.config, SPRINT4_CONTENT)
    with lab.engine.connect() as conn:
        assert _revision(conn) == head
        assert _snapshot(conn) == head_state
    print(f"Sprint 4 34d4bbfb73c6 <-> {REMINDER_RETRY} (twice) -> {head}, downgrade past {AUTH_VERSION} refused: "
          "3 Levels/9 Topics/9 Lessons/2 Users/3 Topic progress rows preserved by PK; 5 Sprint 5 tables empty")


@pytest.mark.parametrize("blocked_table", ["vocabularies", "questions"])
def test_multirevision_downgrade_guard_rolls_back_all_prior_ddl(lab, blocked_table):
    content = _prepare(lab, REVISION)
    with lab.engine.begin() as conn:
        if blocked_table == "vocabularies":
            _vocabulary(conn, content)
        else:
            conn.execute(_table(conn, "questions").insert().values(
                id=uuid.uuid4(), type="multiple_choice", prompt="Apple?", source="vocabulary_quiz",
                topic_id=content.topics[0], payload={"options": [{"id": "o1", "text": "quả táo"}], "correctOptionId": "o1"},
            ))
        before = _snapshot(conn)
    with _sql_trace() as statements, pytest.raises(RuntimeError, match=f"non-empty table {blocked_table}"):
        command.downgrade(lab.config, SPRINT4_CONTENT)
    assert any("DROP TABLE user_vocabulary_progress" in sql for sql in statements)
    assert any("DROP TABLE user_round_progress" in sql for sql in statements)
    if blocked_table == "questions":
        assert any("DROP TABLE vocabularies" in sql for sql in statements)
    with lab.engine.connect() as conn:
        assert _revision(conn) == REVISION
        assert _nullability(conn) == {"phonetic": False, "audio_url": False}
        assert _snapshot(conn) == before
