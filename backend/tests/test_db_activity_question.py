r"""Real PostgreSQL verification in a disposable schema of the guarded scratch DB.

From backend (never point these tests at the application database)::

    $env:ELA_RUN_DB_TESTS = '1'
    ..\.venv\Scripts\python.exe -m pytest -q tests/test_db_activity_question.py

Requires the local ``<configured database>_scratch_t1`` database; create it with
``python -m tests.db_guard create-scratch`` if absent. No public-schema migration
or data is changed. Only the random schema created by this fixture is removed.
"""
from __future__ import annotations

import itertools
import json
import os
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from psycopg2 import errors as pg_errors
from sqlalchemy import (
    JSON,
    create_engine,
    delete,
    insert,
    inspect,
    literal_column,
    null,
    select,
    table,
    text,
    update,
)
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from app.core.config import settings
from app.models import Activity, Lesson, Question, Topic
from tests import db_guard
from tests import test_db_level_progress as level_db
from tests.schema_history import metadata_at
from tests.test_migration_activity_question import PREVIOUS, REVISION, migration_config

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
ROUND_TYPES = ("learn", "recognition", "matching", "application", "review")
PAYLOADS = [
    ("learn_card", {"vocabularyId": str(uuid.uuid4())}),
    ("multiple_choice", {"options": [{"id": "a", "text": "Xin chào"}], "correctOptionId": "a"}),
    ("picture_choice", {"options": [{"id": "a", "imageUrl": "https://example.test/a.png"}], "correctOptionId": "a"}),
    ("matching", {"left": [{"id": "l", "text": "hi"}], "right": [{"id": "r", "text": "chào"}],
                  "correctPairs": [{"leftId": "l", "rightId": "r"}]}),
    ("fill_blank", {"sentence": "She ___ home.", "wordBank": None, "acceptedAnswers": ["goes", "walks"]}),
    ("translate", {"sourceText": "Chào", "direction": "vi_to_en", "tokens": [{"id": "t", "text": "Hello"}],
                   "acceptedSequences": [["t"]]}),
    ("sentence_order", {"tokens": [{"id": "t", "text": "Hello"}], "acceptedSequences": [["t"]]}),
    ("sentence_correction", {"options": [{"id": "a", "text": "She goes."}], "correctOptionId": "a"}),
    ("sentence_completion", {"sentence": "She ___ home.", "options": [{"id": "a", "text": "goes"}],
                            "correctOptionId": "a"}),
]


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    schema = f"sprint5_{uuid.uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool)
    # This search_path excludes public; Alembic can only see this test's schema.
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
            # The fixture owns this exact random schema, including all migration test objects.
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def _snapshot_old_tables(connection: Connection, names: list[str]) -> str:
    inspector = inspect(connection)
    snapshot = {}
    for name in names:
        snapshot[name] = {
            "columns": inspector.get_columns(name),
            "pk": inspector.get_pk_constraint(name),
            "checks": inspector.get_check_constraints(name),
            "unique": inspector.get_unique_constraints(name),
            "fks": inspector.get_foreign_keys(name),
            "indexes": inspector.get_indexes(name),
            # Every column the database has now, not the ones a current model knows about.
            "data": sorted(
                json.dumps(dict(row), default=str, sort_keys=True)
                for row in connection.execute(select(literal_column("*")).select_from(table(name))).mappings()
            ),
        }
    return json.dumps(snapshot, default=str, sort_keys=True)


def test_migration_upgrade_downgrade_reupgrade_preserves_old_schema_and_data(scratch_engine: Engine) -> None:
    cfg = migration_config()
    with scratch_engine.begin() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        old_tables = sorted(set(inspect(connection).get_table_names()) - {"alembic_version"})
        level_id, topic_id, lesson_id, user_id = [uuid.uuid4() for _ in range(4)]
        connection.execute(insert(LEVELS).values(id=level_id, name="Sentinel", order_index=1))
        connection.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Sentinel", order_index=1))
        connection.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Sentinel", order_index=1))
        connection.execute(insert(USERS).values(id=user_id, username="sentinel", email="sentinel@example.test",
                                               password_hash="test-only"))
        connection.execute(insert(TOPIC_PROGRESS).values(user_id=user_id, topic_id=topic_id,
                                                            status="completed", stars=12))
        before = _snapshot_old_tables(connection, old_tables)
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert set(inspect(connection).get_table_names()) == set(old_tables) | {"alembic_version", "activities", "questions"}
        assert _snapshot_old_tables(connection, old_tables) == before
        assert not compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}),
                                    metadata_at(REVISION))
    command.downgrade(cfg, PREVIOUS)
    with scratch_engine.connect() as connection:
        assert set(inspect(connection).get_table_names()) == set(old_tables) | {"alembic_version"}
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == PREVIOUS
        assert _snapshot_old_tables(connection, old_tables) == before
    command.upgrade(cfg, REVISION)
    with scratch_engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
        assert _snapshot_old_tables(connection, old_tables) == before


@pytest.fixture
def conn(scratch_engine: Engine) -> Iterator[Connection]:
    # Tests selected individually still get a migrated, isolated schema.
    command.upgrade(migration_config(), REVISION)
    with scratch_engine.connect() as connection, connection.begin():
        try:
            yield connection
        finally:
            connection.rollback()


@pytest.fixture
def head_conn(head_engine: Engine) -> Iterator[Connection]:
    """Current schema, for tests that go through the current ORM models."""
    with head_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


def _add_content(conn: Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    level_id, topic_id, lesson_id = [uuid.uuid4() for _ in range(3)]
    conn.execute(insert(LEVELS).values(id=level_id, name="Test", order_index=100))
    conn.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Test", order_index=1))
    conn.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Test", order_index=1))
    return level_id, topic_id, lesson_id


@pytest.fixture
def content(conn: Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    return _add_content(conn)


@pytest.fixture
def head_content(head_conn: Connection) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    return _add_content(head_conn)


def _activity(conn: Connection, lesson_id: uuid.UUID, number: int = 1) -> uuid.UUID:
    return conn.execute(insert(ACTIVITIES).values(lesson_id=lesson_id, round_number=number,
                                               round_type=ROUND_TYPES[number - 1], title="Test").returning(ACTIVITIES.c.id)).scalar_one()


def _question_values(**overrides: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4(), "type": "multiple_choice", "prompt": "Choose",
            "payload": {"options": [], "correctOptionId": "a"}, "source": "round",
            "purpose": None, "activity_id": None, "topic_id": None, "grammar_lesson_id": None,
            **overrides}


def _violation(conn: Connection, statement: Any, error: type[Exception], constraint: str | None = None) -> None:
    with pytest.raises(IntegrityError) as caught, conn.begin_nested():
        conn.execute(statement)
    assert isinstance(caught.value.orig, error)
    if constraint:
        diag = getattr(caught.value.orig, "diag", None)
        assert diag is not None and diag.constraint_name == constraint


def test_activity_five_pairs_lowercase_and_relationships(head_conn: Connection, head_content) -> None:
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        lesson = session.get(Lesson, head_content[2])
        assert lesson is not None
        lesson.activities = [Activity(round_number=n, round_type=t, title=t) for n, t in reversed(list(enumerate(ROUND_TYPES, 1)))]
        session.flush()
        session.expire_all()
        assert [(a.round_number, a.round_type) for a in lesson.activities] == list(enumerate(ROUND_TYPES, 1))
        assert all(a.lesson is lesson and isinstance(a.id, uuid.UUID) for a in lesson.activities)
        assert list(head_conn.execute(text("SELECT round_type FROM activities ORDER BY round_number")).scalars()) == list(ROUND_TYPES)


@pytest.mark.parametrize("number,round_type", [
    (n, t) for n, t in itertools.product(range(1, 6), ROUND_TYPES) if ROUND_TYPES[n - 1] != t
] + [(0, "learn"), (6, "review"), (-1, "learn"), (1, "LEARN"), (1, "invalid")])
def test_activity_invalid_range_type_or_pair(conn: Connection, content, number, round_type) -> None:
    _violation(conn, insert(ACTIVITIES).values(lesson_id=content[2], round_number=number,
                                            round_type=round_type, title="Test"), pg_errors.CheckViolation)


def test_activity_unique_within_lesson_only_and_real_fk(conn: Connection, content) -> None:
    _activity(conn, content[2])
    _violation(conn, insert(ACTIVITIES).values(lesson_id=content[2], round_number=1, round_type="learn", title="Duplicate"),
               pg_errors.UniqueViolation, "uq_activities_lesson_id_round_number")
    other = uuid.uuid4()
    conn.execute(insert(LESSONS).values(id=other, topic_id=content[1], title="Other", order_index=2))
    _activity(conn, other)
    _violation(conn, insert(ACTIVITIES).values(lesson_id=uuid.uuid4(), round_number=1, round_type="learn", title="Missing"),
               pg_errors.ForeignKeyViolation, "fk_activities_lesson_id_lessons")


@pytest.mark.parametrize("column", ["lesson_id", "round_number", "round_type", "title"])
def test_activity_required_columns_reject_null(conn: Connection, content, column) -> None:
    values = {"lesson_id": content[2], "round_number": 1, "round_type": "learn", "title": "Test"}
    values[column] = null()
    _violation(conn, insert(ACTIVITIES).values(**values), pg_errors.NotNullViolation)


@pytest.mark.parametrize("question_type,payload", PAYLOADS)
def test_question_jsonb_roundtrip_all_types_and_lowercase(head_conn: Connection, head_content, question_type, payload) -> None:
    activity_id = _activity(head_conn, head_content[2])
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        question = Question(**_question_values(type=question_type, payload=payload, activity_id=activity_id,
                                               explanation="Giải thích", image_url="https://example.test/i.png",
                                               audio_url="https://example.test/a.mp3"))
        session.add(question)
        session.flush()
        session.expire_all()
        stored = session.get(Question, question.id)
        assert stored is not None and stored.activity is not None
        assert stored.payload == payload
        assert stored.type == question_type and stored.source == "round" and stored.purpose is None
        assert stored.explanation == "Giải thích"
        assert stored.image_url == "https://example.test/i.png" and stored.audio_url == "https://example.test/a.mp3"
        assert stored.activity.id == activity_id
        assert stored in stored.activity.questions
        assert head_conn.scalar(text("SELECT type FROM questions WHERE id = :id"), {"id": stored.id}) == question_type


@pytest.mark.parametrize("source,mask,purpose", list(itertools.product(
    ("round", "vocabulary_quiz", "grammar"), range(8), (None, "practice", "quiz"),
)))
def test_question_source_owner_purpose_matrix(conn: Connection, content, source, mask, purpose) -> None:
    activity_id = _activity(conn, content[2])
    values = _question_values(source=source, purpose=purpose,
                              activity_id=activity_id if mask & 1 else None,
                              topic_id=content[1] if mask & 2 else None,
                              grammar_lesson_id=uuid.uuid4() if mask & 4 else None)
    valid = ((source == "round" and mask == 1 and purpose is None)
             or (source == "vocabulary_quiz" and mask == 2 and purpose is None)
             or (source == "grammar" and mask == 4 and purpose in ("practice", "quiz")))
    statement = insert(QUESTIONS).values(**values)
    if valid:
        conn.execute(statement)
        row = conn.execute(text("SELECT source, purpose FROM questions WHERE id = :id"), {"id": values["id"]}).one()
        assert tuple(row) == (source, purpose)
    else:
        _violation(conn, statement, pg_errors.CheckViolation, "ck_questions_source_owner_match")


@pytest.mark.parametrize("overrides", [
    {"type": "MULTIPLE_CHOICE"}, {"type": "invalid"}, {"source": "ROUND"}, {"source": "invalid"},
    {"source": "grammar", "activity_id": None, "grammar_lesson_id": uuid.uuid4(), "purpose": "invalid"},
    {"source": "grammar", "activity_id": None, "grammar_lesson_id": uuid.uuid4(), "purpose": "PRACTICE"},
    {"purpose": "practice"}, {"payload": []}, {"payload": "text"}, {"payload": 1}, {"payload": JSON.NULL},
])
def test_question_invalid_enum_and_nonobject_payload(conn: Connection, content, overrides) -> None:
    values = _question_values(activity_id=_activity(conn, content[2]))
    values.update(overrides)
    _violation(conn, insert(QUESTIONS).values(**values), pg_errors.CheckViolation)


@pytest.mark.parametrize("column", ["type", "source", "prompt", "payload"])
def test_question_required_columns_reject_null(conn: Connection, content, column) -> None:
    values = _question_values(activity_id=_activity(conn, content[2]))
    values[column] = null()
    _violation(conn, insert(QUESTIONS).values(**values), pg_errors.NotNullViolation)


def test_question_python_none_payload_is_sql_null(conn: Connection, content) -> None:
    values = _question_values(activity_id=_activity(conn, content[2]), payload=None)
    _violation(conn, insert(QUESTIONS).values(**values), pg_errors.NotNullViolation)


@pytest.mark.parametrize("source,fk,constraint", [
    ("round", "activity_id", "fk_questions_activity_id_activities"),
    ("vocabulary_quiz", "topic_id", "fk_questions_topic_id_topics"),
])
def test_question_foreign_keys_are_enforced(conn: Connection, source, fk, constraint) -> None:
    _violation(conn, insert(QUESTIONS).values(**_question_values(source=source, **{fk: uuid.uuid4()})),
               pg_errors.ForeignKeyViolation, constraint)


def test_checks_also_apply_on_update(conn: Connection, content) -> None:
    activity_id = _activity(conn, content[2])
    values = _question_values(activity_id=activity_id)
    conn.execute(insert(QUESTIONS).values(**values))
    _violation(conn, update(QUESTIONS).where(QUESTIONS.c.id == values["id"]).values(purpose="quiz"), pg_errors.CheckViolation)
    _violation(conn, update(ACTIVITIES).where(ACTIVITIES.c.id == activity_id).values(round_type="review"), pg_errors.CheckViolation)


@pytest.mark.parametrize("parent", [Lesson, Activity, Topic])
@pytest.mark.parametrize("loaded", [False, True])
def test_orm_parent_delete_restricts_without_deleting_or_nulling_children(
    head_conn: Connection, head_content, parent: type[Lesson | Activity | Topic], loaded: bool,
) -> None:
    activity_id = _activity(head_conn, head_content[2])
    source = "vocabulary_quiz" if parent is Topic else "round"
    topic_id = uuid.uuid4()
    if parent is Topic:
        # No Lesson on this Topic: its Question must be the FK blocking deletion.
        head_conn.execute(insert(Topic).values(id=topic_id, level_id=head_content[0], name="Quiz only", order_index=2))
    head_conn.execute(insert(Question).values(**_question_values(source=source,
                 activity_id=None if parent is Topic else activity_id,
                 topic_id=topic_id if parent is Topic else None)))
    parent_id = {Lesson: head_content[2], Activity: activity_id, Topic: topic_id}[parent]
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        instance = session.get(parent, parent_id)
        assert instance is not None
        if loaded:
            assert list(instance.activities if isinstance(instance, Lesson) else instance.questions)
        with pytest.raises(IntegrityError) as caught:
            session.delete(instance)
            session.flush()
        assert isinstance(caught.value.orig, pg_errors.ForeignKeyViolation)
        assert caught.value.orig.diag.constraint_name == {
            Lesson: "fk_activities_lesson_id_lessons",
            Activity: "fk_questions_activity_id_activities",
            Topic: "fk_questions_topic_id_topics",
        }[parent]
        session.rollback()
    assert head_conn.scalar(select(Question.id)) is not None


def test_topic_question_relationship(head_conn: Connection, head_content) -> None:
    values = _question_values(source="vocabulary_quiz", topic_id=head_content[1])
    head_conn.execute(insert(Question).values(**values))
    with Session(head_conn, join_transaction_mode="create_savepoint") as session:
        question = session.get(Question, values["id"])
        assert question is not None and question.topic is not None
        assert question.topic.id == head_content[1] and question in question.topic.questions
        assert question.activity is None


def test_db_indexes_and_deferred_grammar_fk(conn: Connection) -> None:
    inspector = inspect(conn)
    assert {index["name"] for index in inspector.get_indexes("questions")} == {
        "ix_questions_activity_id", "ix_questions_topic_id", "ix_questions_grammar_lesson_id",
    }
    assert {tuple(fk["constrained_columns"]) for fk in inspector.get_foreign_keys("questions")} == {
        ("activity_id",), ("topic_id",),
    }


@pytest.mark.parametrize("with_question", [False, True])
def test_online_downgrade_guard_preserves_nonempty_tables(scratch_engine: Engine, with_question) -> None:
    command.upgrade(migration_config(), REVISION)
    level_id, topic_id, lesson_id, activity_id, question_id = [uuid.uuid4() for _ in range(5)]
    with scratch_engine.begin() as connection:
        connection.execute(insert(LEVELS).values(id=level_id, name="Guard", order_index=200))
        connection.execute(insert(TOPICS).values(id=topic_id, level_id=level_id, name="Guard", order_index=1))
        connection.execute(insert(LESSONS).values(id=lesson_id, topic_id=topic_id, title="Guard", order_index=1))
        connection.execute(insert(ACTIVITIES).values(id=activity_id, lesson_id=lesson_id, round_number=1,
                                                   round_type="learn", title="Guard"))
        if with_question:
            connection.execute(insert(QUESTIONS).values(**_question_values(id=question_id, activity_id=activity_id)))
    try:
        with pytest.raises(RuntimeError, match="Refusing to drop non-empty table"):
            command.downgrade(migration_config(), PREVIOUS)
        with scratch_engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == REVISION
            assert connection.scalar(select(ACTIVITIES.c.id).where(ACTIVITIES.c.id == activity_id)) == activity_id
    finally:
        with scratch_engine.begin() as connection:
            connection.execute(delete(QUESTIONS).where(QUESTIONS.c.id == question_id))
            connection.execute(delete(ACTIVITIES).where(ACTIVITIES.c.id == activity_id))
            connection.execute(delete(LESSONS).where(LESSONS.c.id == lesson_id))
            connection.execute(delete(TOPICS).where(TOPICS.c.id == topic_id))
            connection.execute(delete(LEVELS).where(LEVELS.c.id == level_id))
