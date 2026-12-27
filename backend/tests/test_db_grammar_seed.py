"""Seed transaction/conflict tests in the existing guarded, isolated PostgreSQL fixture."""
import copy
import os
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import delete, event, func, insert, select, text, update
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.seeds.levels import LEVELS
from app.models import Activity, GrammarLesson, Lesson, Level, Question, QuizAnswer, QuizAttempt, Topic, User
from app.seeds import grammar_seed as seed
from app.seeds.grammar_content import LESSONS
from tests import db_guard
from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
DATA = seed.build_dataset()


@pytest.fixture
def target(scratch_engine, monkeypatch):
    db_guard.assert_scratch(scratch_engine.url)
    monkeypatch.setattr(db_guard.settings, "ENV", "test")  # The seed refuses any other environment.
    with scratch_engine.begin() as conn:
        assert conn.scalar(text("SELECT current_schema()" )).startswith("d22_")
        conn.execute(insert(Level), LEVELS)
    try:
        yield scratch_engine
    finally:
        # This fixture exclusively owns its random scratch schema. No application
        # database or public schema is used; the outer fixture drops the schema.
        with scratch_engine.begin() as conn:
            assert conn.scalar(text("SELECT current_schema()")).startswith("d22_")
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(delete(table))


def run(engine, **kwargs):
    with engine.connect() as conn:
        schema = conn.scalar(text("SELECT current_schema()"))
    with Session(engine) as session:
        return seed.run(session, confirm_database=engine.url.database, confirm_schema=schema,
                        emit=lambda _: None, **kwargs)


def counts(engine):
    with Session(engine) as session:
        return tuple(session.scalar(select(func.count()).select_from(model))
                     for model in (GrammarLesson, Question, QuizAttempt, QuizAnswer))


def snapshot(engine):
    with Session(engine) as session:
        return seed.protected_snapshot(session)


def existing_history(engine):
    with Session(engine) as session, session.begin():
        topic = Topic(level_id=LEVELS[0]["id"], name="Existing", order_index=1)
        user = User(username="existing", email="existing@example.test", password_hash="test-only")
        session.add_all([topic, user]); session.flush()
        lesson = Lesson(topic_id=topic.id, title="Existing Round", order_index=1)
        session.add(lesson); session.flush()
        activity = Activity(lesson_id=lesson.id, title="Recognition", round_number=2, round_type="recognition")
        session.add(activity); session.flush()
        payload = {"options": [{"id": "a", "text": "one"}, {"id": "b", "text": "two"}], "correctOptionId": "a"}
        round_question = Question(source="round", activity_id=activity.id, type="multiple_choice", prompt="Existing Round", payload=payload)
        quiz_question = Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Existing Quiz", payload=payload)
        session.add_all([round_question, quiz_question]); session.flush()
        attempt = QuizAttempt(user_id=user.id, kind="vocabulary_quiz", topic_id=topic.id,
                              total_questions=1, correct_count=1, score_percent=Decimal("100.0"),
                              completed_at=datetime.now(timezone.utc), answers=[QuizAnswer(
                                  question=quiz_question, is_correct=True, answer={"type": "multiple_choice", "optionId": "a"})])
        session.add(attempt)


def test_dry_run_does_not_write_any_rows(target):
    before = snapshot(target)
    report = run(target)
    assert report["insert_lessons"] == 6 and report["insert_questions"] == 90
    assert counts(target) == (0, 0, 0, 0) and snapshot(target) == before


def test_apply_and_second_apply_preserve_all_existing_content_and_history(target):
    existing_history(target)
    before = snapshot(target)
    first = run(target, apply=True)
    assert (first["insert_lessons"], first["insert_questions"], first["updated"]) == (6, 90, 0)
    assert counts(target) == (6, 92, 1, 1)
    with Session(target) as session:
        ids = set(session.scalars(select(Question.id)))
        grammar_rows = [dict(row) for row in session.execute(select(Question.__table__).where(Question.source == "grammar")).mappings()]
    second = run(target, apply=True)
    assert (second["insert_lessons"], second["insert_questions"], second["updated"]) == (0, 0, 0)
    assert (second["unchanged_lessons"], second["unchanged_questions"]) == (6, 90)
    assert snapshot(target) == before
    with Session(target) as session:
        assert set(session.scalars(select(Question.id))) == ids
        assert [dict(row) for row in session.execute(select(Question.__table__).where(Question.source == "grammar")).mappings()] == grammar_rows


@pytest.mark.parametrize("case", ["missing", "ambiguous"])
def test_missing_or_changed_level_mapping_cannot_write(target, case):
    with target.begin() as conn:
        statement = delete(Level).where(Level.id == LEVELS[2]["id"]) if case == "missing" else update(Level).where(Level.id == LEVELS[2]["id"]).values(name="Unknown")
        conn.execute(statement)
    with pytest.raises(seed.SeedError, match="Level UUID/name/order"):
        run(target, apply=True)
    assert counts(target) == (0, 0, 0, 0)


def test_invalid_payload_validation_rolls_back_without_partial_seed(target):
    spec = copy.deepcopy(LESSONS)
    spec[-1]["quiz"][-1]["payload"]["acceptedAnswers"] = []
    with pytest.raises(seed.SeedError):
        run(target, apply=True, spec=spec)
    assert counts(target) == (0, 0, 0, 0)


def test_write_failure_after_lesson_insert_rolls_back_all_seed_rows(target):
    def fail(_conn, _cursor, statement, _parameters, _context, _many):
        if statement.startswith("INSERT INTO questions"):
            raise RuntimeError("injected question write failure")
    event.listen(target, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError, match="injected"):
            run(target, apply=True)
    finally:
        event.remove(target, "before_cursor_execute", fail)
    assert counts(target) == (0, 0, 0, 0)


def test_post_write_validation_failure_rolls_back_all_seed_rows(target, monkeypatch):
    original = seed.protected_snapshot
    calls = 0
    def changed(session):
        nonlocal calls
        calls += 1
        result = original(session)
        return result if calls == 1 else result | {"injected": (1, "changed")}
    monkeypatch.setattr(seed, "protected_snapshot", changed)
    with pytest.raises(seed.SeedError, match="Protected content"):
        run(target, apply=True)
    assert counts(target) == (0, 0, 0, 0)


@pytest.mark.parametrize("has_history", [False, True])
def test_existing_question_drift_is_never_overwritten(target, has_history):
    run(target, apply=True)
    q = next(q for q in DATA.questions if q["purpose"] == "quiz")
    with Session(target) as session, session.begin():
        session.execute(update(Question).where(Question.id == q["id"]).values(prompt="Existing edited content"))
        if has_history:
            user = User(username="grammar-user", email="grammar-user@example.test", password_hash="test-only")
            session.add(user); session.flush()
            session.add(QuizAttempt(user_id=user.id, kind="grammar_quiz", grammar_lesson_id=q["grammar_lesson_id"],
                                    total_questions=1, correct_count=1, score_percent=Decimal("100.0"),
                                    completed_at=datetime.now(timezone.utc), answers=[QuizAnswer(
                                        question_id=q["id"], is_correct=True, answer={"type": q["type"], "optionId": q["payload"]["correctOptionId"]})]))
    before = snapshot(target)
    with pytest.raises(seed.SeedError, match=f"history_refs={int(has_history)}"):
        run(target, apply=True)
    assert snapshot(target) == before
    with Session(target) as session:
        assert session.get(Question, q["id"]).prompt == "Existing edited content"


@pytest.mark.parametrize("case", ["content", "other_id", "cross_entity"])
def test_lesson_conflict_and_cross_entity_uuid_collision_are_rejected(target, case):
    expected = DATA.lessons[0]
    with target.begin() as conn:
        if case == "cross_entity":
            conn.execute(insert(User).values(id=expected["id"], username="collision", email="collision@example.test", password_hash="test-only"))
        else:
            values = dict(expected)
            values.update(title="Existing content") if case == "content" else values.update(id=uuid4())
            conn.execute(insert(GrammarLesson).values(**values))
    with pytest.raises(seed.SeedError):
        run(target, apply=True)
    with Session(target) as session:
        assert session.scalar(select(func.count()).select_from(Question)) == 0


def test_unexpected_extra_question_cannot_change_fixed_set_silently(target):
    run(target, apply=True)
    extra = dict(DATA.questions[0], id=uuid4(), prompt="An existing extra question")
    with target.begin() as conn:
        conn.execute(insert(Question).values(**extra))
    with pytest.raises(seed.SeedError, match="Unexpected question"):
        run(target, apply=True)
    assert counts(target)[1] == 91


def test_apply_requires_explicit_matching_target_confirmation(target):
    with Session(target) as session, pytest.raises(seed.SeedError, match="confirm-database"):
        seed.run(session, apply=True, confirm_database="wrong", confirm_schema="public")
    assert counts(target) == (0, 0, 0, 0)
