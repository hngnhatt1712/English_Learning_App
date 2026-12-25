r"""Vocabulary and migration verification on local scratch PostgreSQL only.

From backend, create the guarded scratch DB if absent, then run::

    ..\.venv\Scripts\python.exe -m tests.db_guard create-scratch
    $env:ELA_RUN_DB_TESTS = '1'
    ..\.venv\Scripts\python.exe -m pytest -q tests/test_db_vocabulary.py

Each run uses its own random schema, excludes public from search_path and drops
only that schema afterwards. No migration is run against the application DB.
"""
from __future__ import annotations

import json
import os
import uuid
import warnings
from collections.abc import Iterator
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from app.core.config import settings
from app.models import Level, Topic, Vocabulary
from psycopg2 import errors as pg_errors
from sqlalchemy import (
    create_engine,
    delete,
    insert,
    inspect,
    null,
    select,
    text,
    update,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError, SAWarning, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from tests import db_guard
from tests import test_db_level_progress as level_db
from tests.schema_history import metadata_at
from tests.test_db_activity_question import _snapshot_old_tables
from tests.test_migration_vocabulary import (
    PREVIOUS,
    REVISION,
    migration_config,
)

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

TOPIC_KEY = "uq_topics_id_level_id"
COMPOSITE_FK = "fk_vocabularies_topic_id_level_id_topics"


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    schema = f"vocabulary_{uuid.uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool)
    isolated_url = target.update_query_dict({"options": f"-csearch_path={schema}"})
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


def _snapshot(connection: Connection, names: list[str], *, omit_new_topic_key: bool = False) -> dict[str, Any]:
    snapshot = json.loads(_snapshot_old_tables(connection, names))
    if omit_new_topic_key:
        # The new referenced UNIQUE and its PostgreSQL-owned index are the only
        # intended changes to old tables; data and every other schema object must match.
        for kind in ("unique", "indexes"):
            snapshot["topics"][kind] = [item for item in snapshot["topics"][kind] if item["name"] != TOPIC_KEY]
    return snapshot


def test_migration_roundtrip_preserves_all_existing_content(scratch_engine: Engine) -> None:
    cfg = migration_config()
    with scratch_engine.begin() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        names = sorted(set(inspect(connection).get_table_names()) - {"alembic_version"})
        level_id, topic_id, lesson_id, activity_id, user_id = [uuid.uuid4() for _ in range(5)]
        connection.execute(insert(LEVELS).values(id=level_id, name="Sentinel", order_index=1))
        connection.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Chào", order_index=1))
        connection.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Sentinel", order_index=1))
        connection.execute(insert(ACTIVITIES).values(id=activity_id, lesson_id=lesson_id, round_number=1,
                                                   round_type="learn", title="Sentinel"))
        connection.execute(insert(QUESTIONS).values(type="learn_card", prompt="Chào", source="round",
                                                   activity_id=activity_id, payload={"vocabularyId": str(uuid.uuid4())}))
        connection.execute(insert(USERS).values(id=user_id, username="sentinel", email="sentinel@example.test",
                                               password_hash="test-only"))
        connection.execute(insert(TOPIC_PROGRESS).values(user_id=user_id, topic_id=topic_id,
                                                            status="completed", stars=12))
        before = _snapshot(connection, names)
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert set(inspect(connection).get_table_names()) == set(names) | {"alembic_version", "vocabularies"}
        assert _snapshot(connection, names, omit_new_topic_key=True) == before
        assert not compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}),
                                    metadata_at(REVISION))
    command.downgrade(cfg, PREVIOUS)
    with scratch_engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        assert set(inspect(connection).get_table_names()) == set(names) | {"alembic_version"}
        assert _snapshot(connection, names) == before
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert _snapshot(connection, names, omit_new_topic_key=True) == before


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


def _add_content(conn: Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    level_id, other_level_id, topic_id, other_topic_id = [uuid.uuid4() for _ in range(4)]
    conn.execute(insert(LEVELS), [
        {"id": level_id, "name": "Test", "order_index": 100},
        {"id": other_level_id, "name": "Other", "order_index": 200},
    ])
    conn.execute(insert(TOPICS), [
        {"id": topic_id, "level_id": level_id, "name": "Test", "order_index": 1},
        {"id": other_topic_id, "level_id": other_level_id, "name": "Other", "order_index": 1},
    ])
    return level_id, topic_id, other_level_id, other_topic_id


@pytest.fixture
def content(conn: Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    return _add_content(conn)


@pytest.fixture
def head_content(head_conn: Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    return _add_content(head_conn)


def _values(content, **overrides: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4(), "word": "Hello", "meaning": "Xin chào", "part_of_speech": "interjection",
            "phonetic": "/həˈləʊ/", "audio_url": "media/audio/hello.v1.mp3",
            "topic_id": content[1], "level_id": content[0], **overrides}


def _violation(conn: Connection, statement: Any, error: type[Exception], constraint: str | None = None) -> None:
    with pytest.raises(IntegrityError) as caught, conn.begin_nested():
        conn.execute(statement)
    assert isinstance(caught.value.orig, error)
    if constraint:
        diag = getattr(caught.value.orig, "diag", None)
        assert diag is not None and diag.constraint_name == constraint


def test_unicode_ipa_long_urls_and_internal_difficulty_roundtrip(head_conn: Connection, head_content) -> None:
    values = _values(head_content, word="  Chào Hello  " + "Từ" * 1000, meaning="Ý nghĩa tiếng Việt: " * 1000,
                     phonetic="/həˈləʊ/ /ŋɪə θɜː ʒ æ/", example="Xin chào! " * 1000,
                     image_url="https://example.test/ảnh?value=" + "a" * 10000,
                     audio_url="https://example.test/audio?value=" + "b" * 10000,
                     difficulty="Nhãn nội bộ chưa có thang đo")
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        vocabulary = Vocabulary(**values)
        session.add(vocabulary)
        session.flush()
        session.expire_all()
        stored = session.get(Vocabulary, values["id"])
        assert stored is not None
        for field, value in values.items():
            assert getattr(stored, field) == value


OPTIONAL_AT_CREATION = ("phonetic", "example", "image_url", "audio_url", "difficulty")


def test_create_revision_allows_historical_nulls(conn: Connection, content) -> None:
    values = _values(content)
    del values["phonetic"], values["audio_url"]
    conn.execute(insert(VOCABULARIES).values(**values))
    row = conn.execute(select(VOCABULARIES).where(VOCABULARIES.c.id == values["id"])).mappings().one()
    assert {name: row[name] for name in OPTIONAL_AT_CREATION} == dict.fromkeys(OPTIONAL_AT_CREATION)


def test_orm_generates_uuid_and_leaves_optional_fields_null(head_conn: Connection, head_content) -> None:
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        values = _values(head_content)
        del values["id"]
        vocabulary = Vocabulary(**values)
        session.add(vocabulary)
        session.flush()
        session.refresh(vocabulary)
        assert isinstance(vocabulary.id, uuid.UUID)
        # phonetic and audio_url became mandatory in a1c7e9d42b60.
        for name in ("example", "image_url", "difficulty"):
            assert getattr(vocabulary, name) is None


@pytest.mark.parametrize("column", ["id", "word", "meaning", "part_of_speech", "topic_id", "level_id"])
def test_required_columns_reject_null(conn: Connection, content, column) -> None:
    _violation(conn, insert(VOCABULARIES).values(**_values(content, **{column: null()})), pg_errors.NotNullViolation)


@pytest.mark.parametrize("part_of_speech", [
    "noun", "verb", "adjective", "adverb", "pronoun", "preposition",
    "conjunction", "interjection", "phrase", "other",
])
def test_all_parts_of_speech_store_lowercase(conn: Connection, content, part_of_speech) -> None:
    values = _values(content, part_of_speech=part_of_speech)
    conn.execute(insert(VOCABULARIES).values(**values))
    assert conn.scalar(text("SELECT part_of_speech FROM vocabularies WHERE id = :id"), {"id": values["id"]}) == part_of_speech


@pytest.mark.parametrize("value", ["NOUN", "unsupported", ""])
def test_part_of_speech_rejects_invalid_values(conn: Connection, content, value) -> None:
    _violation(conn, insert(VOCABULARIES).values(**_values(content, part_of_speech=value)),
               pg_errors.CheckViolation, "ck_vocabularies_part_of_speech_valid")


@pytest.mark.parametrize("missing", ["topic_id", "level_id"])
def test_missing_topic_or_level_rejected_by_database(conn: Connection, content, missing) -> None:
    _violation(conn, insert(VOCABULARIES).values(**_values(content, **{missing: uuid.uuid4()})), pg_errors.ForeignKeyViolation)


def test_existing_topic_with_wrong_level_is_rejected(conn: Connection, content) -> None:
    _violation(conn, insert(VOCABULARIES).values(**_values(content, level_id=content[2])),
               pg_errors.ForeignKeyViolation, COMPOSITE_FK)


def test_duplicate_words_within_and_across_topics_are_allowed(conn: Connection, content) -> None:
    conn.execute(insert(VOCABULARIES), [
        _values(content, word="Same"),
        _values(content, word="Same", meaning="Nghĩa khác", part_of_speech="noun"),
        _values(content, word="Same", topic_id=content[3], level_id=content[2]),
    ])
    assert len(conn.execute(select(VOCABULARIES.c.id).where(VOCABULARIES.c.word == "Same")).all()) == 3


def test_topic_relationship_is_the_only_writer_and_moves_both_keys(head_conn: Connection, head_content) -> None:
    with warnings.catch_warnings(), Session(head_conn, join_transaction_mode="create_savepoint") as session:
        warnings.simplefilter("error", SAWarning)
        topic = session.get(Topic, head_content[1])
        other_topic = session.get(Topic, head_content[3])
        assert topic is not None and other_topic is not None
        vocabulary = Vocabulary(word="Hello", meaning="Chào", part_of_speech="interjection", phonetic="/həˈləʊ/",
                                audio_url="media/audio/hello.v1.mp3", topic=topic)
        session.add(vocabulary)
        session.flush()
        assert (vocabulary.topic_id, vocabulary.level_id) == (head_content[1], head_content[0])
        assert vocabulary in topic.vocabularies and vocabulary in vocabulary.level.vocabularies
        vocabulary.topic = other_topic
        session.flush()
        session.expire_all()
        assert (vocabulary.topic_id, vocabulary.level_id) == (head_content[3], head_content[2])
        assert vocabulary.level.id == head_content[2]
        assert vocabulary in other_topic.vocabularies
        # Level is a derived navigation property, not another writer for level_id.
        other_level = session.get(Level, head_content[0])
        assert other_level is not None
        vocabulary.level = other_level
        session.flush()
        session.expire_all()
        assert vocabulary.level.id == head_content[2]


@pytest.mark.parametrize("target", ["vocabulary_topic", "vocabulary_level", "topic_level"])
def test_updates_cannot_break_topic_level_invariant(conn: Connection, content, target) -> None:
    values = _values(content)
    conn.execute(insert(VOCABULARIES).values(**values))
    statements = {
        "vocabulary_topic": update(VOCABULARIES).where(VOCABULARIES.c.id == values["id"]).values(topic_id=content[3]),
        "vocabulary_level": update(VOCABULARIES).where(VOCABULARIES.c.id == values["id"]).values(level_id=content[2]),
        # Avoid the pre-existing UNIQUE(level_id, order_index), so this assertion
        # specifically exercises the new composite reference from Vocabulary.
        "topic_level": update(TOPICS).where(TOPICS.c.id == content[1]).values(level_id=content[2], order_index=99),
    }
    _violation(conn, statements[target], pg_errors.ForeignKeyViolation, COMPOSITE_FK)


@pytest.mark.parametrize("parent", [Topic, Level])
@pytest.mark.parametrize("loaded", [False, True])
def test_parent_delete_is_restricted_for_loaded_and_unloaded_vocabulary(
    head_conn: Connection, head_content, parent: type[Topic | Level], loaded: bool,
) -> None:
    values = _values(head_content)
    head_conn.execute(insert(Vocabulary).values(**values))
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        instance = session.get(parent, head_content[1] if parent is Topic else head_content[0])
        assert instance is not None
        if loaded:
            assert [item.id for item in instance.vocabularies] == [values["id"]]
        with pytest.raises(IntegrityError) as caught:
            session.delete(instance)
            session.flush()
        assert isinstance(caught.value.orig, pg_errors.ForeignKeyViolation)
        session.rollback()
    assert head_conn.scalar(select(Vocabulary.id).where(Vocabulary.id == values["id"])) == values["id"]


def test_actual_database_keys_indexes_types_and_nullable(conn: Connection) -> None:
    inspector = inspect(conn)
    foreign_keys = {item["name"]: item for item in inspector.get_foreign_keys("vocabularies")}
    assert set(foreign_keys) == {COMPOSITE_FK, "fk_vocabularies_level_id_levels"}
    assert foreign_keys[COMPOSITE_FK]["constrained_columns"] == ["topic_id", "level_id"]
    assert foreign_keys[COMPOSITE_FK]["referred_columns"] == ["id", "level_id"]
    assert all(item.get("options", {}).get("ondelete") == "RESTRICT" for item in foreign_keys.values())
    assert {index["name"]: index["column_names"] for index in inspector.get_indexes("vocabularies")} == {
        "ix_vocabularies_topic_id_level_id": ["topic_id", "level_id"], "ix_vocabularies_level_id": ["level_id"],
    }
    assert not inspector.get_unique_constraints("vocabularies")
    assert {item["name"]: item["column_names"] for item in inspector.get_unique_constraints("topics")} == {
        "uq_topics_level_id_order_index": ["level_id", "order_index"], TOPIC_KEY: ["id", "level_id"],
    }
    columns = {item["name"]: item for item in inspector.get_columns("vocabularies")}
    assert columns["difficulty"]["nullable"] and str(columns["difficulty"]["type"]) == "TEXT"
    assert columns["difficulty"]["default"] is None


def test_nonempty_downgrade_preserves_entire_schema_and_rows(scratch_engine: Engine) -> None:
    command.upgrade(migration_config(), REVISION)
    level_id, topic_id, vocabulary_id = [uuid.uuid4() for _ in range(3)]
    with scratch_engine.begin() as connection:
        connection.execute(insert(LEVELS).values(id=level_id, name="Guard", order_index=300))
        connection.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Guard", order_index=1))
        connection.execute(insert(VOCABULARIES).values(id=vocabulary_id, topic_id=topic_id, level_id=level_id,
                                                      word="Giữ nguyên", meaning="Không mất dữ liệu", part_of_speech="phrase"))
        names = sorted(set(inspect(connection).get_table_names()) - {"alembic_version"})
        before = _snapshot(connection, names)
    try:
        with pytest.raises(RuntimeError, match="Refusing to drop non-empty table vocabularies"):
            command.downgrade(migration_config(), PREVIOUS)
        with scratch_engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            assert _snapshot(connection, names) == before
    finally:
        with scratch_engine.begin() as connection:
            connection.execute(delete(VOCABULARIES).where(VOCABULARIES.c.id == vocabulary_id))
            connection.execute(delete(TOPICS).where(TOPICS.c.id == topic_id))
            connection.execute(delete(LEVELS).where(LEVELS.c.id == level_id))
