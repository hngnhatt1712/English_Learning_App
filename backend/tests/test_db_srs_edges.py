"""O16 preflight, rollback and lock ordering on guarded PostgreSQL, never dev DB."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from queue import Queue
from threading import Event, local
from time import monotonic
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import app
from app.models import ReviewLog, User, UserVocabularyProgress
from app.repositories.round_repository import RoundRepository
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.flashcard import FlashcardReviewRequest
from app.schemas.round import VocabularyActionRequest
from app.services import flashcard_service, home_service, round_service, streak_service
from app.services import learning_statistics_service as statistics
from tests import test_db_grammar_api as reads
from tests import test_db_level_progress as levels
from tests import test_db_round_api as rounds

scratch_engine = reads.scratch_engine
db = reads.db
client = reads.client
content = rounds.content
NOW = datetime(2026, 12, 1, 17, tzinfo=UTC)
TODAY = streak_service.today_vn(NOW)
PATH = "/api/v1/flashcards/review"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return state["now"] if tz is None else state["now"].astimezone(tz)

    for module in [flashcard_service, round_service, statistics, home_service, streak_service]:
        monkeypatch.setattr(module, "datetime", Clock)
    return state


@pytest.fixture
def card(db, content):
    row = UserVocabularyProgress(user_id=content.a.id, vocabulary_id=content.words[0].id,
                                  status="in_flashcard", is_in_flashcard=True)
    content.a.last_learning_date = TODAY - timedelta(days=1)
    db.add(row)
    db.commit()
    return row


def rate(client, user, word, rating="good"):
    return client.post(PATH, headers={**rounds.headers(user), "X-Request-Id": "srs-edge"},
                       json={"vocabularyId": str(word), "rating": rating})


def safe_error(response):
    reads.failure(response, 500, "internal-error")
    assert response.headers["X-Request-Id"] == "srs-edge"
    assert not any(value in response.text for value in ["Traceback", "Overflow", "INTEGER", "backwards", "fault", "NaN"])


@pytest.mark.parametrize("last", [None, NOW - timedelta(microseconds=1), NOW,
                                 NOW.astimezone(UTC).astimezone(streak_service._TZ)])
def test_null_equal_after_and_equal_instant_offset_are_valid(db, client, content, card, srs_sm2, last):
    card.last_reviewed = last
    db.commit()
    result = reads.success(rate(client, content.a, card.vocabulary_id))
    assert (result["repetitionCount"], result["intervalDays"], result["easeFactor"]) == (1, 1, 2.5)
    db.refresh(card)
    assert card.last_reviewed == NOW and card.next_review == NOW + timedelta(days=1)


def test_backwards_clock_is_safe_and_does_not_touch_any_row(db, client, content, card, monkeypatch, srs_algorithm):
    card.last_reviewed = NOW + timedelta(microseconds=1)
    card.next_review = NOW + timedelta(days=6)
    db.commit()
    before = reads.database_rows(db)
    touch = MagicMock(side_effect=AssertionError("Invalid clock must not touch streak"))
    monkeypatch.setattr(streak_service, "touch", touch)
    with levels.sql_log(db) as statements:
        safe_error(rate(client, content.a, card.vocabulary_id))
    assert not any(sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for sql in statements)
    touch.assert_not_called()
    assert not db.dirty and not db.new and reads.database_rows(db) == before


def test_repeated_ratings_at_one_timestamp_use_each_latest_state(db, client, content, card, srs_sm2):
    for rating, count, interval, ease in [("good", 1, 1, 2.5), ("good", 2, 6, 2.5),
                                          ("easy", 3, 20, 2.65), ("again", 0, 1, 2.45), ("hard", 0, 1, 2.3)]:
        result = reads.success(rate(client, content.a, card.vocabulary_id, rating))
        assert (result["repetitionCount"], result["intervalDays"], result["easeFactor"]) == (count, interval, ease)
        assert result["streak"] == {"current": 5, "lastLearningDate": TODAY.isoformat(), "learnedToday": True}
    db.refresh(card)
    assert card.last_reviewed == NOW and card.repetition_count == 0


@pytest.mark.parametrize("rating,count,interval,ease,now", [
    ("good", 2147483647, 1, "2.5", NOW), ("easy", 2147483647, 1, "2.5", NOW),
    ("hard", 2, 2147483647, "2.5", NOW), ("good", 2, 2147483647, "2.5", NOW),
    ("easy", 2, 2147483647, "2.5", NOW), ("good", 2, 1000000000, "1.3", NOW),
    ("good", 2, 3000000, "1.3", NOW), ("good", 0, 0, "1e309", NOW),
    ("good", 0, 0, "2.5", datetime(9999, 12, 31, tzinfo=UTC)),
])
def test_valid_stored_inputs_with_unrepresentable_predictions_roll_back(db, client, content, card, clock, monkeypatch,
                                                                      srs_sm2, rating, count, interval, ease, now):
    card.repetition_count, card.interval, card.ease_factor = count, interval, Decimal(ease)
    db.commit()  # All inputs satisfy the real schema. The prediction is what must fail.
    clock["now"] = now
    before = reads.database_rows(db)
    touch = MagicMock(side_effect=AssertionError("Overflow must be detected before streak"))
    monkeypatch.setattr(streak_service, "touch", touch)
    with levels.sql_log(db) as statements:
        safe_error(rate(client, content.a, card.vocabulary_id, rating))
    assert not any(sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for sql in statements)
    touch.assert_not_called()
    assert not db.dirty and not db.new and reads.database_rows(db) == before


@pytest.mark.parametrize("count,ease,rating,expected_count", [(2147483646, "1.3", "good", 2147483647),
                                                            (0, "1e308", "easy", 1)])
def test_large_representable_values_persist_without_caps(db, client, content, card, srs_sm2, count, ease, rating, expected_count):
    card.repetition_count, card.interval, card.ease_factor = count, 1, Decimal(ease)
    db.commit()
    result = reads.success(rate(client, content.a, card.vocabulary_id, rating))
    assert result["repetitionCount"] == expected_count and result["intervalDays"] == 1
    db.refresh(card)
    if ease == "1e308":
        assert card.ease_factor == Decimal("1" + "0" * 308 + ".15")
        assert result["easeFactor"] == 1e308


@pytest.mark.parametrize("ease", ["NaN", "Infinity", "-Infinity"])
def test_impossible_numeric_legacy_uses_a_boundary_double_without_disabling_checks(
    db, client, content, monkeypatch, srs_algorithm, ease,
):
    row = SimpleNamespace(repetition_count=0, interval=0, ease_factor=Decimal(ease), last_reviewed=None,
                          stability=None, difficulty=None)
    monkeypatch.setattr(VocabularyRepository, "lock_flashcard_for_review", lambda *_: row)
    before = reads.database_rows(db)
    safe_error(rate(client, content.a, content.words[0].id))
    assert reads.database_rows(db) == before and row.last_reviewed is None


@pytest.mark.parametrize("phase", ["before_touch", "after_touch", "flush", "commit"])
def test_faults_roll_back_actual_postgresql_srs_and_user_changes(
    db, client, content, card, monkeypatch, srs_algorithm, phase,
):
    before = reads.database_rows(db)
    original_touch, original_flush = streak_service.touch, db.flush
    reached = []

    def fail_touch(user, **kwargs):
        assert card.last_reviewed == NOW
        if phase == "after_touch":
            original_touch(user, **kwargs)
        original_flush()
        reached.append((card.last_reviewed, user.current_streak))
        raise RuntimeError("fault during touch")

    def fail_flush(*args, **kwargs):
        if inspect(card).dict.get("last_reviewed") == NOW:
            reached.append((card.last_reviewed, content.a.current_streak))
            card.interval = -1  # Real PostgreSQL CHECK failure, not a repository mock.
        return original_flush(*args, **kwargs)

    def fail_commit():
        original_flush()
        reached.append((card.last_reviewed, content.a.current_streak))
        raise RuntimeError("fault after flush before commit")

    if phase.endswith("touch"):
        monkeypatch.setattr(streak_service, "touch", fail_touch)
    elif phase == "flush":
        monkeypatch.setattr(db, "flush", fail_flush)
    else:
        monkeypatch.setattr(db, "commit", fail_commit)
    # Exercise the generic HTTP handler rather than TestClient re-raising the
    # injected persistence exception into pytest. Existing dependency/DB guards apply.
    with TestClient(app, raise_server_exceptions=False) as failure_client:
        safe_error(rate(failure_client, content.a, card.vocabulary_id))
    assert reached == [(NOW, 4 if phase == "before_touch" else 5)]
    assert not db.dirty and not db.new
    assert reads.database_rows(db) == before


def test_c1_review_due_parity_and_history_protection(db, client, content, clock, srs_sm2):
    user = content.a
    user.last_learning_date = TODAY - timedelta(days=1)
    db.commit()
    reads.success(rounds.action(client, content))

    def assert_views(expected_due):
        before = reads.database_rows(db)
        home = reads.success(client.get("/api/v1/home", headers=rounds.headers(user)))
        profile = reads.success(client.get("/api/v1/profile", headers=rounds.headers(user)))
        progress = reads.success(client.get("/api/v1/progress", headers=rounds.headers(user)))
        review = reads.success(client.get(PATH, headers=rounds.headers(user), params={"limit": 1}))
        assert home["reviewCount"] == progress["vocabulary"]["dueToday"] == review["total"] == expected_due
        assert home["flashcardCount"] == progress["vocabulary"]["inFlashcard"] == 1
        assert home["streak"]["current"] == profile["currentStreak"]
        assert reads.database_rows(db) == before

    assert_views(1)
    result = reads.success(rate(client, user, content.words[0].id))
    assert result["streak"]["current"] == 5
    assert_views(0)
    reads.success(rate(client, user, content.words[0].id, "again"))
    before_undo = rounds.saved_state(db, content)
    reads.success(rounds.action(client, content, action="skip"))
    reads.success(rounds.action(client, content, action="flashcard"))
    assert rounds.saved_state(db, content) == before_undo  # Includes last_reviewed with r=0.
    clock["now"] = NOW + timedelta(days=1)
    assert_views(1)
    assert reads.success(client.get(PATH, headers=rounds.headers(content.b)))["total"] == 0


def test_review_remains_due_when_the_existing_formula_returns_zero_interval(db, client, content, card, srs_sm2):
    # A legal legacy state: §9.4 good/r>=2 multiplies the stored interval,
    # while only hard has max(1,...). Do not invent a repair/minimum for good.
    card.status, card.repetition_count, card.interval = "review", 2, 0
    card.last_reviewed = NOW - timedelta(days=1)
    db.commit()
    result = reads.success(rate(client, content.a, card.vocabulary_id))
    assert result["repetitionCount"] == 3 and result["intervalDays"] == 0
    before = reads.database_rows(db)
    auth = rounds.headers(content.a)
    review = reads.success(client.get(PATH, headers=auth))
    home = reads.success(client.get("/api/v1/home", headers=auth))
    progress = reads.success(client.get("/api/v1/progress", headers=auth))
    assert review["total"] == home["reviewCount"] == progress["vocabulary"]["dueToday"] == 1
    assert reads.database_rows(db) == before


def test_schema_types_and_locked_read_then_single_clock(db, client, content, card, monkeypatch, srs_algorithm):
    catalog = db.execute(text("SELECT column_name, data_type, numeric_precision, numeric_scale "
                              "FROM information_schema.columns WHERE table_schema=current_schema() "
                              "AND table_name='user_vocabulary_progress'" )).mappings().all()
    columns = {row["column_name"]: row for row in catalog}
    assert columns["interval"]["data_type"] == columns["repetition_count"]["data_type"] == "integer"
    assert columns["interval"]["numeric_precision"] == 32
    assert columns["ease_factor"]["data_type"] == "numeric"
    assert columns["ease_factor"]["numeric_precision"] is None and columns["ease_factor"]["numeric_scale"] is None
    assert columns["last_reviewed"]["data_type"] == columns["next_review"]["data_type"] == "timestamp with time zone"
    clock = MagicMock(wraps=flashcard_service.datetime)
    monkeypatch.setattr(flashcard_service, "datetime", clock)
    with levels.sql_log(db) as statements:
        reads.success(rate(client, content.a, card.vocabulary_id))
    clock.now.assert_called_once_with(UTC)
    locks = [sql for sql in statements if "FOR UPDATE" in sql]
    assert len(locks) == 2 and "FROM users" in locks[0] and "FROM user_vocabulary_progress" in locks[1]


@pytest.mark.parametrize("second", ["equal_review", "backwards_review", "undo"])
def test_waiting_request_reloads_latest_state_without_lost_update(scratch_engine, monkeypatch, srs_algorithm, second):
    with Session(scratch_engine, expire_on_commit=False) as setup:
        c = rounds.make_content(setup)
        uid, wid, rid = c.a.id, c.words[0].id, c.rounds[0].id
        c.a.last_learning_date = TODAY - timedelta(days=1)
        setup.add(UserVocabularyProgress(user_id=uid, vocabulary_id=wid, status="in_flashcard", is_in_flashcard=True))
        setup.commit()

    instant = local()

    class ThreadClock:
        @staticmethod
        def now(tz):
            return instant.now.astimezone(tz)

    monkeypatch.setattr(flashcard_service, "datetime", ThreadClock)
    attempting, backend_ids = Event(), Queue()

    class WaitingRepository(VocabularyRepository):
        def lock_flashcard_for_review(self, user, vocabulary_id):
            attempting.set()
            return super().lock_flashcard_for_review(user, vocabulary_id)

        def get_or_create_locked(self, user_id, vocabulary_id):
            attempting.set()
            return super().get_or_create_locked(user_id, vocabulary_id)

    def waiting():
        with Session(scratch_engine) as session:
            user = session.get(User, uid)
            stale = session.get(UserVocabularyProgress, (uid, wid))
            assert stale.last_reviewed is None
            backend_ids.put(session.scalar(text("SELECT pg_backend_pid()")))
            instant.now = NOW
            repository = WaitingRepository(session)
            try:
                if second == "undo":
                    return round_service.RoundService(session, RoundRepository(session), repository).vocabulary_action(
                        user, rid, VocabularyActionRequest.model_validate({"vocabularyId": wid, "action": "skip"}))
                return flashcard_service.rate_flashcard(repository, user,
                    FlashcardReviewRequest.model_validate({"vocabularyId": wid, "rating": "good"}))
            except AppError as error:
                return error

    with Session(scratch_engine, expire_on_commit=False) as first:
        user = first.get(User, uid)
        repository = VocabularyRepository(first)
        repository.lock_flashcard_for_review(user, wid)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(waiting)
            future.add_done_callback(lambda _: attempting.set())
            try:
                assert attempting.wait(timeout=15)
                if future.done():
                    future.result()  # Surface fixture/worker errors before waiting for a backend PID.
                    pytest.fail("Second request completed before the expected lock wait")
                pid = backend_ids.get(timeout=15)
                # Observe an actual PostgreSQL lock wait; no arbitrary sleep-based ordering.
                with scratch_engine.connect() as observer:
                    deadline = monotonic() + 15
                    while not observer.scalar(text("SELECT EXISTS(SELECT 1 FROM pg_stat_activity "
                                                    "WHERE pid=:pid AND wait_event_type='Lock')"), {"pid": pid}):
                        assert monotonic() < deadline, "Second request did not wait on the held row lock"
                        observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                instant.now = NOW + timedelta(microseconds=1) if second == "backwards_review" else NOW
                result = flashcard_service.rate_flashcard(repository, user,
                    FlashcardReviewRequest.model_validate({"vocabularyId": wid,
                                                          "rating": "again" if second == "undo" else "good"}))
                other = future.result(timeout=30)
            finally:
                first.rollback()  # Also unblock the worker on an assertion failure.
        assert result.streak.current == 5
    with Session(scratch_engine) as session:
        row = session.get(UserVocabularyProgress, (uid, wid))
        user = session.get(User, uid)
        assert user.current_streak == 5 and user.last_learning_date == TODAY
        history = {log.elapsed_days: log for log in session.scalars(
            select(ReviewLog).where(ReviewLog.user_id == uid, ReviewLog.vocabulary_id == wid))}
        assert set(history) == ({None, 0} if second == "equal_review" else {None})  # One log per success.
        assert {log.algorithm for log in history.values()} == {srs_algorithm}
        if second == "equal_review":
            again_interval = {"fsrs": 2, "sm2": 6}[srs_algorithm]
            assert (other.repetition_count, row.repetition_count, row.interval) == (2, 2, again_interval)
            opening, following = history[None], history[0]
            assert (following.stability_before, following.difficulty_before) == (
                opening.stability_after, opening.difficulty_after)
            assert (following.stability_after, following.difficulty_after) == (row.stability, row.difficulty)
        elif second == "backwards_review":
            assert isinstance(other, AppError) and other.status_code == 500
            assert row.last_reviewed == NOW + timedelta(microseconds=1) and row.repetition_count == 1
        else:
            assert other.is_in_flashcard and row.is_in_flashcard
            assert row.repetition_count == 0 and row.last_reviewed == NOW
            assert row.interval == {"fsrs": 0, "sm2": 1}[srs_algorithm]
