"""Seed transaction acceptance on a migrated, isolated PostgreSQL schema."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Activity, Question, User, UserRoundProgress
from app.seeds import content_seed, sprint5_seed, sprint6_seed
from app.seeds.content_seed import TableCounts
from app.services.round_content import scoring_units, stored_payload
from tests import test_db_level_progress as scratch
from tests.test_db_seed_content import _insert_levels

scratch_engine = scratch.scratch_engine
db = scratch.db


def seed_prerequisites(session: Session) -> None:
    _insert_levels(session)
    content_seed.run(session, apply=True)
    sprint5_seed.run(session, apply=True)
    session.commit()


@pytest.fixture(scope="module", autouse=True)
def legacy_seed(scratch_engine):
    with Session(scratch_engine) as session:
        seed_prerequisites(session)


def question_ids(db):
    return set(db.scalars(select(Question.id).join(Activity, Question.activity_id == Activity.id)
                          .where(Activity.round_number.in_([3, 4]))))


def test_apply_idempotent_preserves_progress_and_updates_at_same_uuid(db, monkeypatch):
    # An existing Activity's ID is authoritative even when it differs from the default UUID.
    lesson_id = sprint6_seed.LESSON_BY_KEY[sprint5_seed.TOPIC_KEYS["1.1"]].id
    alternate = uuid4()
    db.execute(update(Activity).where(Activity.lesson_id == lesson_id, Activity.round_number == 3).values(id=alternate))
    first_plan = sprint6_seed.run(db, apply=False)
    assert first_plan == {
        "activities_round3_4": TableCounts(unchanged=18),
        "questions_round3_4": TableCounts(inserted=90),
    }
    assert question_ids(db) == set()
    assert sprint6_seed.run(db, apply=True) == first_plan
    ids = question_ids(db)
    assert len(ids) == 90
    assert db.scalar(select(func.count()).select_from(Question).where(Question.activity_id == alternate)) == 2
    activities = db.scalars(select(Activity).order_by(Activity.lesson_id, Activity.round_number)).all()
    for activity in activities:
        if activity.round_number not in (3, 4, 5):
            continue
        questions = db.scalars(select(Question).where(Question.activity_id == activity.id)).all()
        expected = {3: (2, 10), 4: (8, 8), 5: (0, 0)}[activity.round_number]
        assert (len(questions), sum(scoring_units(stored_payload(q)) for q in questions)) == expected

    day = date(2026, 1, 10)
    timestamp = datetime(2026, 1, 10, 10, tzinfo=UTC)
    user = User(id=uuid4(), username="seed_check", email="seed_check@example.test",
                password_hash="test-only", current_streak=3, last_learning_date=day)
    db.add(user)
    db.flush()
    db.add(UserRoundProgress(user_id=user.id, round_id=alternate, attempts=4, best_score=Decimal("90.0"),
                             stars=2, status="completed", completed_at=timestamp))
    db.flush()
    key = (user.id, alternate)
    saved = db.get_one(UserRoundProgress, key)
    updated_at = saved.updated_at
    noop = {"activities_round3_4": TableCounts(unchanged=18), "questions_round3_4": TableCounts(unchanged=90)}
    with scratch.sql_log(db) as statements:
        assert sprint6_seed.run(db, apply=True) == noop
    assert all(not statement.split()[0].upper() in {"UPDATE", "INSERT", "DELETE"} for statement in statements)
    assert sprint6_seed.run(db, apply=False) == noop
    assert question_ids(db) == ids

    source = sprint6_seed.build_content()
    original = source.questions[0]
    new = replace(original, prompt="Connect each word to its meaning.")
    copied = replace(source, questions=(new, *source.questions[1:]))
    question_id = original.row(alternate)["id"]
    original_row = db.get_one(Question, question_id)
    assert original_row.prompt == original.prompt
    monkeypatch.setattr(sprint6_seed, "build_content", lambda _: copied)
    assert sprint6_seed.run(db, apply=True)["questions_round3_4"] == TableCounts(updated=1, unchanged=89)
    db.refresh(original_row)
    assert original_row.prompt == new.prompt and question_ids(db) == ids
    db.expire_all()
    saved = db.get_one(UserRoundProgress, key)
    assert (saved.attempts, saved.best_score, saved.stars, saved.status, saved.completed_at, saved.updated_at) == (
        4, Decimal("90.0"), 2, "completed", timestamp, updated_at,
    )
    assert (user.current_streak, user.last_learning_date) == (3, day)


def test_collision_blocks_all_writes(db):
    lesson_id = sprint6_seed.LESSON_BY_KEY[sprint5_seed.TOPIC_KEYS["1.1"]].id
    target = db.scalar(select(Activity.id).where(Activity.lesson_id == lesson_id, Activity.round_number == 3))
    original = sprint6_seed.build_content().questions[0]
    assert target is not None
    unknown = {**original.row(target), "id": uuid4()}
    db.add(Question(**unknown))
    db.flush()
    with pytest.raises(sprint6_seed.Sprint6SeedError, match=f"Topic 1.1, Round 3, Question {unknown['id']}"):
        sprint6_seed.run(db, apply=True)
    assert question_ids(db) == {unknown["id"]}


def test_failure_after_insert_rolls_back_entire_apply(scratch_engine, monkeypatch):
    plan = sprint6_seed._question_plan
    attempted_postcondition = False

    def fail_after_write(session, targets, questions):
        nonlocal attempted_postcondition
        if question_ids(session):
            attempted_postcondition = True
            assert len(question_ids(session)) == 90
            raise RuntimeError("Injected post-write failure")
        return plan(session, targets, questions)

    monkeypatch.setattr(sprint6_seed, "_question_plan", fail_after_write)
    with pytest.raises(RuntimeError, match="Injected post-write failure"), Session(scratch_engine) as session, session.begin():
        sprint6_seed.run(session, apply=True)
    assert attempted_postcondition
    with Session(scratch_engine) as session:
        assert question_ids(session) == set()
        assert session.scalar(select(func.count()).select_from(Question)) == 180
