"""FSRS storage rules, relationships and repository on guarded scratch PostgreSQL."""
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from psycopg2 import errors
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ReviewLog, User, UserVocabularyProgress, Vocabulary
from app.repositories.review_log_repository import ReviewLogRepository
from app.services import fsrs_core
from app.services.fsrs_core import Rating
from tests import test_db_round_api as rounds
from tests.test_db_activity_question import _violation

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content

NOW = datetime(2026, 12, 20, 3, 4, 5, 678901, tzinfo=timezone.utc)
NAN, INF = float("nan"), float("inf")

FIRST = {"rating": 3, "elapsed_days": None, "stability_after": 2.3065, "difficulty_after": 2.118,
         "interval_after": 2, "algorithm": "fsrs", "params_version": "fsrs6-default"}
LATER = FIRST | {"elapsed_days": 2, "stability_before": 2.3065, "difficulty_before": 2.118, "predicted_r": 0.91}
SM2 = {"rating": 3, "elapsed_days": 4, "interval_after": 6, "algorithm": "sm2"}

VALID_PAIRS = [(None, None), (0.001, 10.0), (36500.0, 1.0)]
INVALID_PAIRS = [
    (5.0, None), (None, 5.0), (0.0, 5.0), (36500.1, 5.0), (5.0, 0.0), (5.0, 11.0),
    (NAN, 5.0), (INF, 5.0), (-INF, 5.0), (5.0, NAN), (5.0, INF), (5.0, -INF),
    (NAN, None), (None, NAN),
]


def log_values(c, values):
    return {"user_id": c.a.id, "vocabulary_id": c.words[0].id, "reviewed_at": NOW} | values


@pytest.fixture
def card(db, content):
    db.add(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=content.words[0].id,
                                  status="in_flashcard", is_in_flashcard=True))
    db.flush()
    return UserVocabularyProgress.user_id == content.a.id


@pytest.mark.parametrize("pair", VALID_PAIRS)
def test_card_accepts_complete_or_empty_state(db, content, card, pair):
    db.execute(update(UserVocabularyProgress).where(card).values(stability=pair[0], difficulty=pair[1]))
    db.expire_all()
    stored = db.get_one(UserVocabularyProgress, (content.a.id, content.words[0].id))
    assert (stored.stability, stored.difficulty) == pair


@pytest.mark.parametrize("pair", INVALID_PAIRS)
def test_card_rejects_partial_or_out_of_range_state(db, card, pair):
    _violation(db.connection(), update(UserVocabularyProgress).where(card).values(
        stability=pair[0], difficulty=pair[1],
    ), errors.CheckViolation, "ck_user_vocabulary_progress_memory_state_valid")


@pytest.mark.parametrize("pair", VALID_PAIRS[1:])
@pytest.mark.parametrize("side", ["before", "after"])
def test_log_accepts_state_bounds(db, content, side, pair):
    values = LATER | {f"stability_{side}": pair[0], f"difficulty_{side}": pair[1]}
    db.execute(insert(ReviewLog).values(**log_values(content, values)))


@pytest.mark.parametrize("pair", INVALID_PAIRS)
@pytest.mark.parametrize("side", ["before", "after"])
def test_log_rejects_partial_or_out_of_range_state(db, content, side, pair):
    # A base without predicted_r keeps the "before" pair CHECK as the only one that can fail.
    # "after" pairs lacking stability may also break the algorithm CHECK, so only the error class is asserted there.
    values = FIRST | {f"stability_{side}": pair[0], f"difficulty_{side}": pair[1]}
    name = None if side == "after" and pair[0] is None else f"ck_review_logs_state_{side}_valid"
    _violation(db.connection(), insert(ReviewLog).values(**log_values(content, values)), errors.CheckViolation, name)


@pytest.mark.parametrize("values", [
    pytest.param(FIRST, id="fsrs-first"),
    pytest.param(LATER, id="fsrs-later"),
    pytest.param(LATER | {"rating": 1, "interval_after": 0}, id="fsrs-again"),
    pytest.param(LATER | {"elapsed_days": 0, "predicted_r": 1.0}, id="fsrs-same-day"),
    pytest.param(SM2, id="sm2"),
    pytest.param(SM2 | {"elapsed_days": None, "interval_after": 1}, id="sm2-first"),
])
def test_valid_logs_are_stored(db, content, values):
    log = ReviewLog(**log_values(content, values))
    db.add(log)
    db.flush()
    db.expire_all()
    assert isinstance(log.id, UUID) and log.reviewed_at == NOW
    for name, value in values.items():
        assert getattr(log, name) == value


@pytest.mark.parametrize("base,change,constraint", [
    (FIRST, {"rating": 0}, "rating_range"),
    (FIRST, {"rating": 5}, "rating_range"),
    (LATER, {"elapsed_days": -1}, "elapsed_days_nonnegative"),
    (FIRST, {"interval_after": -1}, "interval_after_nonnegative"),
    (LATER, {"predicted_r": 0.0}, "predicted_r_range"),
    (LATER, {"predicted_r": 1.1}, "predicted_r_range"),
    (LATER, {"predicted_r": NAN}, "predicted_r_range"),
    (FIRST, {"stability_after": None, "difficulty_after": None}, "algorithm_fields_consistent"),
    (FIRST, {"params_version": None}, "algorithm_fields_consistent"),
    (SM2, {"stability_after": 2.0, "difficulty_after": 5.0}, "algorithm_fields_consistent"),
    (SM2, {"stability_before": 2.0, "difficulty_before": 5.0, "predicted_r": 0.9}, "algorithm_fields_consistent"),
    (SM2, {"params_version": "fsrs6-default"}, "algorithm_fields_consistent"),
    (SM2, {"difficulty_after": 5.0}, "state_after_valid"),
    (FIRST, {"algorithm": "sm18"}, "algorithm_fields_consistent"),
    (LATER, {"stability_before": None, "difficulty_before": None}, "predicted_r_has_prior_state"),
    (LATER, {"elapsed_days": None}, "predicted_r_has_prior_state"),
])
def test_invalid_logs_are_rejected(db, content, base, change, constraint):
    _violation(db.connection(), insert(ReviewLog).values(**log_values(content, base | change)),
               errors.CheckViolation, "ck_review_logs_" + constraint)


@pytest.mark.parametrize("field", [
    "user_id", "vocabulary_id", "rating", "reviewed_at", "interval_after", "algorithm",
])
def test_required_log_fields_have_no_database_default(db, content, field):
    values = log_values(content, FIRST)
    del values[field]
    _violation(db.connection(), insert(ReviewLog).values(**values), errors.NotNullViolation)


@pytest.mark.parametrize("field,constraint", [
    ("user_id", "fk_review_logs_user_id_users"),
    ("vocabulary_id", "fk_review_logs_vocabulary_id_vocabularies"),
])
def test_log_requires_existing_parents(db, content, field, constraint):
    _violation(db.connection(), insert(ReviewLog).values(**log_values(content, FIRST | {field: uuid4()})),
               errors.ForeignKeyViolation, constraint)


def test_real_fsrs_chain_round_trips_without_losing_precision(db, content, card):
    state, reviewed_at, expected = None, NOW, []
    for rating, days in ((Rating.GOOD, 0), (Rating.GOOD, 2), (Rating.AGAIN, 11), (Rating.GOOD, 1)):
        reviewed_at += timedelta(days=days)
        result = fsrs_core.review(state, days, rating)
        before = (state.stability, state.difficulty) if state else (None, None)
        after = (result.state.stability, result.state.difficulty)
        db.add(ReviewLog(
            user_id=content.a.id, vocabulary_id=content.words[0].id, rating=int(rating), reviewed_at=reviewed_at,
            elapsed_days=days if state else None, stability_before=before[0], difficulty_before=before[1],
            predicted_r=result.predicted_retrievability, stability_after=after[0], difficulty_after=after[1],
            interval_after=result.interval_days, algorithm="fsrs", params_version=fsrs_core.PARAMS_VERSION,
        ))
        db.execute(update(UserVocabularyProgress).where(card).values(stability=after[0], difficulty=after[1]))
        db.flush()
        expected.append((*before, result.predicted_retrievability, *after, result.interval_days))
        state = result.state
    db.expire_all()
    logs = db.scalars(select(ReviewLog).order_by(ReviewLog.reviewed_at)).all()
    assert [(log.stability_before, log.difficulty_before, log.predicted_r, log.stability_after,
             log.difficulty_after, log.interval_after) for log in logs] == expected
    assert logs[2].interval_after == 0
    stored = db.get_one(UserVocabularyProgress, (content.a.id, content.words[0].id))
    assert state is not None and (stored.stability, stored.difficulty) == (state.stability, state.difficulty)


def add_logs(db, c):
    """One log for (a, word 0), (b, word 0) and (a, word 1)."""
    logs = [ReviewLog(**log_values(c, FIRST | {"user_id": user.id, "vocabulary_id": word.id}))
            for user, word in ((c.a, c.words[0]), (c.b, c.words[0]), (c.a, c.words[1]))]
    db.add_all(logs)
    db.flush()
    return logs


@pytest.mark.parametrize("loaded", [False, True])
def test_deleting_user_cascades_only_their_logs(db, content, loaded):
    kept = add_logs(db, content)[1].id
    db.expunge_all()
    user = db.get_one(User, content.a.id)
    if loaded:
        assert len(user.review_logs) == 2
    db.delete(user)
    db.flush()
    db.expunge_all()
    assert db.scalars(select(ReviewLog.id)).all() == [kept]
    assert db.get(Vocabulary, content.words[0].id) is not None


@pytest.mark.parametrize("loaded", [False, True])
def test_deleting_reviewed_word_is_blocked(db, content, loaded):
    add_logs(db, content)
    db.commit()  # releases the savepoint only; the fixture still rolls everything back
    db.expunge_all()
    word = db.get_one(Vocabulary, content.words[0].id)
    if loaded:
        assert len(word.review_logs) == 2
    db.delete(word)
    with pytest.raises(IntegrityError) as caught:
        db.flush()
    assert isinstance(caught.value.orig, errors.ForeignKeyViolation)
    assert caught.value.orig.diag.constraint_name == "fk_review_logs_vocabulary_id_vocabularies"
    db.rollback()
    assert db.scalar(select(func.count()).select_from(ReviewLog)) == 3


def test_list_recent_orders_limits_and_isolates(db, content):
    c = content
    repository = ReviewLogRepository(db)
    # Pairs share one instant, so the id must break the tie.
    own = [ReviewLog(id=uuid4(), **log_values(c, FIRST | {"reviewed_at": NOW + timedelta(minutes=n // 2)}))
           for n in range(60)]
    db.add_all(own)
    add_logs(db, c)
    own.append(db.scalars(select(ReviewLog).where(
        ReviewLog.user_id == c.a.id, ReviewLog.vocabulary_id == c.words[0].id,
        ReviewLog.id.not_in([log.id for log in own]),
    )).one())
    expected = [log.id for log in sorted(own, key=lambda log: (log.reviewed_at, log.id), reverse=True)]

    def ids(**kwargs):
        return [log.id for log in repository.list_recent(c.a.id, c.words[0].id, **kwargs)]

    assert ids() == ids(limit=50) == ids(limit=1000) == expected[:50]
    assert ids(limit=7) == expected[:7]
    assert ids(limit=0) == ids(limit=-5) == expected[:1]
    assert {(log.user_id, log.vocabulary_id) for log in repository.list_recent(c.b.id, c.words[0].id)} == {
        (c.b.id, c.words[0].id),
    }
    assert repository.list_recent(c.b.id, c.words[1].id) == []


def test_add_leaves_the_transaction_to_the_caller(scratch_engine):
    count = select(func.count()).select_from(ReviewLog)
    with Session(scratch_engine) as session, Session(scratch_engine) as observer:
        c = rounds.make_content(session)
        log = ReviewLog(**log_values(c, FIRST))
        assert ReviewLogRepository(session).add(log) is log
        session.flush()
        assert session.scalar(count) == 1
        assert observer.scalar(count) == 0
        session.rollback()
        assert session.scalar(count) == 0
