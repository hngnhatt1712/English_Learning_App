"""Quiz history and migration acceptance on guarded scratch PostgreSQL."""
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from psycopg2 import errors
from pydantic import TypeAdapter
from sqlalchemy import delete, insert, inspect, select

from app.models import Question, QuizAnswer, QuizAttempt, Topic, User
from app.schemas.question import SubmitAnswerDto

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from tests import test_db_round_api as rounds
from tests.schema_history import metadata_at
from tests.scratch_schema import scratch_schema
from tests.test_db_activity_question import _snapshot_old_tables, _violation

scratch_engine = rounds.scratch_engine  # Current schema, for the ORM tests.
db = rounds.db
PREVIOUS = "a1c7e9d42b60"
REVISION = "b82c4d7a9e31"
# Rows at the Sprint 8 revision go through its own tables, never the current models.
TABLES = metadata_at(REVISION).tables
ATTEMPTS, ANSWERS = TABLES["quiz_attempts"], TABLES["quiz_answers"]
QUIZ_TABLES = {"quiz_attempts", "quiz_answers"}
COMPLETED_AT = datetime(2026, 11, 27, 10, 30, tzinfo=timezone(timedelta(hours=7)))


def quiz_content(session):
    content = rounds.make_content(session)
    questions = [
        Question(
            source="vocabulary_quiz", topic_id=content.topic.id, type="multiple_choice",
            prompt=f"Choose option {index + 1}",
            payload={"correctOptionId": "o1", "options": [{"id": "o1", "text": "Hello"}]},
        )
        for index in range(5)
    ]
    session.add_all(questions)
    session.flush()
    return content, [question.id for question in questions]


@dataclass
class OldContent:
    level_id: UUID
    topic_id: UUID
    round_id: UUID
    vocabulary_id: UUID
    user_id: UUID
    question_ids: list[UUID]


def old_quiz_content(conn):
    """The rows ``quiz_content`` provides, as they were stored before and at Sprint 8."""
    def add(name, /, **values):
        key = uuid4()
        conn.execute(insert(TABLES[name]).values(id=key, **values))
        return key

    level_id = add("levels", name="Level", order_index=1)
    topic_id = add("topics", level_id=level_id, name="Topic", order_index=1)
    lesson_id = add("lessons", topic_id=topic_id, title="Lesson", order_index=1)
    round_id = add("activities", lesson_id=lesson_id, round_number=1, round_type="learn", title="Learn")
    vocabulary_id = add("vocabularies", topic_id=topic_id, level_id=level_id, word="apple", meaning="quả táo",
                        part_of_speech="noun", phonetic="/ˈæp.əl/", audio_url="media/audio/apple.v1.mp3")
    user_id = add("users", username="learner", email="learner@example.test", password_hash="test-only",
                  selected_level_id=level_id, current_streak=4)
    add("questions", source="round", activity_id=round_id, type="learn_card", prompt="Learn",
        payload={"vocabularyId": str(vocabulary_id)})
    question_ids = [
        add("questions", source="vocabulary_quiz", topic_id=topic_id, type="multiple_choice",
            prompt=f"Choose option {index + 1}",
            payload={"correctOptionId": "o1", "options": [{"id": "o1", "text": "Hello"}]})
        for index in range(5)
    ]
    return OldContent(level_id, topic_id, round_id, vocabulary_id, user_id, question_ids)


def attempt_values(user_id, topic_id, **overrides):
    return {
        "user_id": user_id, "topic_id": topic_id, "kind": "vocabulary_quiz", "total_questions": 5,
        "correct_count": 5, "score_percent": Decimal("100.0"), "completed_at": COMPLETED_AT,
        **overrides,
    }


def test_upgrade_preserves_existing_tables_and_matches_metadata():
    with scratch_schema("quiz_history", PREVIOUS) as schema:
        assert schema.revision() == PREVIOUS
        with schema.engine.begin() as conn:
            old_tables = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
            assert not (QUIZ_TABLES | {"grammar_lessons"}) & set(old_tables)
            c = old_quiz_content(conn)
            conn.execute(insert(TABLES["user_topic_progress"]).values(
                user_id=c.user_id, topic_id=c.topic_id, status="unlocked", stars=4))
            conn.execute(insert(TABLES["user_round_progress"]).values(
                user_id=c.user_id, round_id=c.round_id, status="completed", stars=3))
            conn.execute(insert(TABLES["user_vocabulary_progress"]).values(
                user_id=c.user_id, vocabulary_id=c.vocabulary_id, status="skipped"))
            before = _snapshot_old_tables(conn, old_tables)

        schema.upgrade(REVISION)
        assert schema.revision() == REVISION
        with schema.engine.connect() as conn:
            assert set(inspect(conn).get_table_names()) == set(old_tables) | QUIZ_TABLES | {"alembic_version"}
            assert _snapshot_old_tables(conn, old_tables) == before
            context = MigrationContext.configure(conn, opts={"compare_type": True, "compare_server_default": True})
            assert not compare_metadata(context, metadata_at(REVISION))
        schema.downgrade(PREVIOUS)
        assert schema.revision() == PREVIOUS
        with schema.engine.connect() as conn:
            assert not QUIZ_TABLES & set(inspect(conn).get_table_names())
            assert _snapshot_old_tables(conn, old_tables) == before
        schema.upgrade(REVISION)
        assert schema.revision() == REVISION


def test_nonempty_history_refuses_downgrade():
    with scratch_schema("quiz_history", REVISION) as schema:
        with schema.engine.begin() as conn:
            c = old_quiz_content(conn)
            attempt_id = conn.scalar(insert(ATTEMPTS).values(**attempt_values(c.user_id, c.topic_id)).returning(ATTEMPTS.c.id))
            conn.execute(insert(ANSWERS), [
                {"attempt_id": attempt_id, "question_id": question_id, "is_correct": True,
                 "answer": {"type": "multiple_choice", "optionId": "o1"}} for question_id in c.question_ids
            ])
            names = sorted(set(inspect(conn).get_table_names()) - {"alembic_version"})
            before = _snapshot_old_tables(conn, names)
        with pytest.raises(RuntimeError, match="Refusing to drop non-empty quiz history"):
            schema.downgrade(PREVIOUS)
        assert schema.revision() == REVISION
        with schema.engine.connect() as conn:
            assert _snapshot_old_tables(conn, names) == before


def test_history_round_trip_with_retries(db):
    c, question_ids = quiz_content(db)
    user_id, topic_id = c.a.id, c.topic.id
    payload = TypeAdapter(SubmitAnswerDto).validate_python(
        {"type": "multiple_choice", "optionId": "o1"},
    ).model_dump(mode="json", by_alias=True)
    attempts = [
        QuizAttempt(
            **attempt_values(user_id, topic_id, score_percent=score, correct_count=correct),
            answers=[QuizAnswer(question_id=qid, is_correct=index < correct, answer=payload)
                     for index, qid in enumerate(question_ids)],
        )
        for score, correct in [(Decimal("100.0"), 5), (Decimal("80.0"), 4)]
    ]
    db.add_all(attempts)
    db.flush()
    first_id, retry_id = [attempt.id for attempt in attempts]
    assert first_id != retry_id

    db.expunge_all()  # Read everything back from the database.
    first = db.get(QuizAttempt, first_id)
    retry = db.get(QuizAttempt, retry_id)
    assert first.user.id == retry.user.id == user_id
    assert first.topic.id == retry.topic.id == topic_id
    assert first.completed_at == COMPLETED_AT and first.completed_at.utcoffset() is not None
    assert first.score_percent == Decimal("100.0") and first.score_percent.as_tuple().exponent == -1
    for attempt, expected_correct in ((first, 5), (retry, 4)):
        assert {answer.question.id for answer in attempt.answers} == set(question_ids)
        assert sum(answer.is_correct for answer in attempt.answers) == expected_correct
        assert all(answer.attempt is attempt and answer.answer == payload for answer in attempt.answers)
    assert {answer.id for answer in first.answers}.isdisjoint(answer.id for answer in retry.answers)

    db.expunge_all()
    db.execute(delete(User).where(User.id == user_id))
    assert not db.execute(select(QuizAttempt.id).where(QuizAttempt.id.in_([first_id, retry_id]))).first()
    assert not db.execute(select(QuizAnswer.id).where(QuizAnswer.attempt_id.in_([first_id, retry_id]))).first()


@pytest.fixture(scope="module")
def sprint8_engine():
    # These tests verify the original Sprint 8 CHECK, before Grammar widened it.
    with scratch_schema("quiz_history", REVISION) as schema:
        yield schema.engine


@pytest.fixture
def records(sprint8_engine):
    with sprint8_engine.connect() as conn, conn.begin() as txn:
        c = old_quiz_content(conn)
        yield conn, attempt_values(c.user_id, c.topic_id), c.question_ids[0]
        txn.rollback()


@pytest.mark.parametrize(("override", "constraint"), [
    ({"topic_id": None}, "kind_owner_match"),
    ({"grammar_lesson_id": uuid4()}, "kind_owner_match"),
    ({"kind": "grammar_quiz", "topic_id": None, "grammar_lesson_id": uuid4()}, "kind_owner_match"),
    ({"kind": "grammar_quiz"}, "kind_owner_match"),
    ({"kind": "round"}, "kind_owner_match"),
    ({"total_questions": 0, "correct_count": 0}, "total_questions_positive"),
    ({"correct_count": -1}, "correct_count_range"),
    ({"correct_count": 6}, "correct_count_range"),
    ({"score_percent": Decimal("-0.1")}, "score_percent_range"),
    ({"score_percent": Decimal("100.1")}, "score_percent_range"),
    ({"score_percent": Decimal("NaN")}, "score_percent_range"),
])
def test_rejects_invalid_attempt_fields(records, override, constraint):
    conn, data, _ = records
    _violation(conn, insert(ATTEMPTS).values(**(data | override)), errors.CheckViolation,
               f"ck_quiz_attempts_{constraint}")


@pytest.mark.parametrize(("missing", "parent"), [("user_id", "users"), ("topic_id", "topics")])
def test_attempt_requires_existing_owner_and_topic(records, missing, parent):
    conn, data, _ = records
    _violation(conn, insert(ATTEMPTS).values(**(data | {missing: uuid4()})), errors.ForeignKeyViolation,
               f"fk_quiz_attempts_{missing}_{parent}")


def test_answer_fk_uniqueness_and_json_shape(records):
    conn, data, question_id = records
    attempt_id = conn.scalar(insert(ATTEMPTS).values(**data).returning(ATTEMPTS.c.id))
    answer = {"attempt_id": attempt_id, "question_id": question_id,
              "is_correct": True, "answer": {"type": "multiple_choice", "optionId": "o1"}}
    for key, parent in (("attempt_id", "quiz_attempts"), ("question_id", "questions")):
        _violation(conn, insert(ANSWERS).values(**(answer | {key: uuid4()})), errors.ForeignKeyViolation,
                   f"fk_quiz_answers_{key}_{parent}")
    _violation(conn, insert(ANSWERS).values(**(answer | {"answer": []})), errors.CheckViolation,
               "ck_quiz_answers_answer_object")
    conn.execute(insert(ANSWERS).values(**answer))
    _violation(conn, insert(ANSWERS).values(**answer), errors.UniqueViolation,
               "uq_quiz_answers_attempt_id_question_id")


def test_referenced_content_restricted_and_attempt_delete_cascades(db):
    c, question_ids = quiz_content(db)
    question_id = question_ids[0]
    conn = db.connection()
    attempt_id = conn.scalar(insert(QuizAttempt).values(**attempt_values(c.a.id, c.topic.id)).returning(QuizAttempt.id))
    answer_id = conn.scalar(insert(QuizAnswer).values(
        attempt_id=attempt_id, question_id=question_id, is_correct=False,
        answer={"type": "multiple_choice", "optionId": "o2"},
    ).returning(QuizAnswer.id))
    _violation(conn, delete(Question).where(Question.id == question_id), errors.ForeignKeyViolation,
               "fk_quiz_answers_question_id_questions")
    # Use a Topic with only an attempt referencing it to isolate this FK.
    topic = Topic(name="Attempt-only topic", level_id=c.level.id, order_index=9)
    db.add(topic)
    db.flush()
    attempt = db.get(QuizAttempt, attempt_id)
    attempt.topic = topic
    db.flush()
    _violation(conn, delete(Topic).where(Topic.id == topic.id), errors.ForeignKeyViolation,
               "fk_quiz_attempts_topic_id_topics")
    assert attempt.answers[0].id == answer_id
    db.delete(attempt)
    db.flush()
    assert db.scalar(select(QuizAnswer.id).where(QuizAnswer.id == answer_id)) is None
