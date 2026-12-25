"""POST /flashcards/review with FSRS, its logs and the screens that count due cards (guarded PostgreSQL)."""
import os
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.main import app
from app.models import ReviewLog, UserVocabularyProgress
from app.repositories.review_log_repository import ReviewLogRepository
from app.services import streak_service
from app.services.notification_facts_service import collect_notification_facts
from tests import test_db_round_api as rounds
from tests import test_db_srs_edges as edges

scratch_engine = edges.scratch_engine
db = edges.db
client = edges.client
content = edges.content
clock = edges.clock
card = edges.card
rate, safe_error = edges.rate, edges.safe_error
database_rows, success = edges.reads.database_rows, edges.reads.success

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = edges.NOW


def vn(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=VN)


def stored(db, c, word=0):
    db.expire_all()
    return db.get_one(UserVocabularyProgress, (c.a.id, c.words[word].id))


def logs(db, c, word=0):
    return list(db.scalars(select(ReviewLog).where(
        ReviewLog.user_id == c.a.id, ReviewLog.vocabulary_id == c.words[word].id,
    ).order_by(ReviewLog.reviewed_at)))


def close(value):
    return None if value is None else pytest.approx(value, abs=1e-3)


@pytest.fixture
def play(db, client, content, card, clock):
    def run(when, rating):
        clock["now"] = when
        return success(rate(client, content.a, card.vocabulary_id, rating))
    return run


# when, rating, elapsed, R before, S after, D after, interval, next review, status
REFERENCE = [
    (vn(2026, 12, 28, 20), "good", None, None, 2.3065, 2.1181, 2, vn(2026, 12, 30), "learning"),
    (vn(2026, 12, 30, 8), "good", 2, 0.9095, 10.9643, 2.1112, 11, vn(2027, 1, 10), "review"),
    (vn(2027, 1, 10, 23, 30), "again", 11, 0.8998, 1.5383, 7.3922, 0, vn(2027, 1, 10), "learning"),
    (vn(2027, 1, 10, 23, 50), "good", 0, 1.0, 1.5712, 7.3801, 2, vn(2027, 1, 12), "learning"),
    (vn(2027, 1, 12, 0, 10), "good", 2, 0.8826, 4.9318, 7.3679, 5, vn(2027, 1, 17), "review"),
]


def test_reference_sequence_on_card_and_logs(db, content, play, srs_fsrs):
    before = (None, None)
    for number, (when, rating, elapsed, recall, s, d, interval, due, status) in enumerate(REFERENCE, 1):
        result = play(when, rating)
        row = stored(db, content)
        assert (row.stability, row.difficulty) == (close(s), close(d))
        assert (row.interval, row.next_review, row.status, row.last_reviewed) == (interval, due, status, when)
        assert (result["intervalDays"], result["status"]) == (interval, status)
        assert datetime.fromisoformat(result["nextReviewAt"]) == due
        history = logs(db, content)
        assert len(history) == number
        log = history[-1]
        assert (log.stability_before, log.difficulty_before) == before
        assert (log.elapsed_days, log.predicted_r) == (elapsed, close(recall))
        before = (log.stability_after, log.difficulty_after)
        assert before == (row.stability, row.difficulty)
        assert (log.rating, log.reviewed_at, log.interval_after) == ({"again": 1, "good": 3}[rating], when, interval)
        assert (log.algorithm, log.params_version) == ("fsrs", "fsrs6-default")
    row = stored(db, content)
    assert row.repetition_count == 2 and row.ease_factor == Decimal("2.3")


def test_mastered_card_forgotten_the_same_day_is_learning(db, client, content, play, srs_fsrs):
    start = vn(2026, 12, 1, 9)
    for days in (0, 2, 13):
        play(start + timedelta(days=days), "good")
    row = stored(db, content)
    assert (row.stability, row.interval, row.status) == (close(46.2802), 46, "mastered")
    play(start + timedelta(days=59), "good")
    row = stored(db, content)
    assert (row.stability, row.interval, row.status) == (close(162.8622), 163, "mastered")
    counts = success(client.get("/api/v1/progress", headers=rounds.headers(content.a)))["vocabulary"]
    assert (counts["mastered"], counts["learning"]) == (1, 0)
    play(start + timedelta(days=59, hours=1), "again")
    row = stored(db, content)
    assert (row.stability, row.interval, row.status) == (close(41.3581), 0, "learning")
    counts = success(client.get("/api/v1/progress", headers=rounds.headers(content.a)))["vocabulary"]
    assert (counts["mastered"], counts["learning"], counts["dueToday"]) == (0, 1, 1)


@pytest.mark.parametrize("ease,interval,days,rating,before,after", [
    ("2.5", 6, 6, "good", (6.0, 7.2474, 0.9000), (15.0000, 7.2354, 15)),
    ("2.5", 6, 6, "again", (6.0, 7.2474, 0.9000), (1.0346, 9.0805, 0)),
    ("2.0", 20, 25, "good", (20.0, 7.9426, 0.8840), (43.3605, 7.9299, 43)),
    ("2.5", 1, 1, "good", (1.0, 8.2159, 0.9000), (2.5000, 8.2029, 3)),
])
def test_sm2_card_is_converted_once(db, content, card, play, srs_fsrs, ease, interval, days, rating, before, after):
    for row in (card, UserVocabularyProgress(user_id=content.a.id, vocabulary_id=content.words[1].id)):
        row.status, row.is_in_flashcard, row.repetition_count = "review", True, 2
        row.ease_factor, row.interval = Decimal(ease), interval
        row.last_reviewed, row.next_review = NOW - timedelta(days=days), NOW - timedelta(days=days - interval)
        db.add(row)
    db.commit()
    untouched = [r for r in database_rows(db)["user_vocabulary_progress"] if r["vocabulary_id"] == content.words[1].id]
    play(NOW, rating)
    row, [log] = stored(db, content), logs(db, content)
    assert (log.stability_before, log.difficulty_before, log.predicted_r) == tuple(map(close, before))
    assert (row.stability, row.difficulty, row.interval) == (close(after[0]), close(after[1]), after[2])
    assert log.elapsed_days == days
    first = (row.stability, row.difficulty)
    play(NOW + timedelta(days=1), "good")
    second = logs(db, content)[-1]
    assert (second.stability_before, second.difficulty_before) == first  # stored values, not a new conversion
    assert [r for r in database_rows(db)["user_vocabulary_progress"]
            if r["vocabulary_id"] == content.words[1].id] == untouched
    assert logs(db, content, 1) == []


def test_switching_algorithms_back_and_forth(db, client, content, card, play, monkeypatch, srs_fsrs):
    play(vn(2026, 12, 1, 9), "good")
    before = database_rows(db)
    monkeypatch.setattr(settings, "SRS_ALGORITHM", "sm2")
    success(client.get(edges.PATH, headers=rounds.headers(content.a)))
    assert database_rows(db) == before  # changing the flag alone writes nothing

    play(vn(2026, 12, 3, 9), "good")
    row = stored(db, content)
    assert (row.stability, row.difficulty, row.interval, row.repetition_count) == (None, None, 6, 2)
    log = logs(db, content)[-1]
    assert (log.algorithm, log.params_version, log.predicted_r) == ("sm2", None, None)
    assert (log.stability_before, log.difficulty_before) == (close(2.3065), close(2.1181))
    assert (log.stability_after, log.difficulty_after, log.elapsed_days, log.interval_after) == (None, None, 2, 6)

    monkeypatch.setattr(settings, "SRS_ALGORITHM", "fsrs")
    play(vn(2026, 12, 9, 9), "good")
    row, log = stored(db, content), logs(db, content)[-1]
    assert (log.stability_before, log.difficulty_before) == (6.0, close(7.2474))
    assert (row.stability, row.difficulty, row.interval) == (close(15.0), close(7.2354), 15)
    assert len(logs(db, content)) == 3


def test_sm2_again_is_due_tomorrow_and_logged(db, content, play, srs_sm2):
    play(NOW, "again")
    row, [log] = stored(db, content), logs(db, content)
    assert (row.interval, row.next_review, row.stability, row.difficulty) == (1, NOW + timedelta(days=1), None, None)
    assert (log.algorithm, log.rating, log.interval_after, log.elapsed_days) == ("sm2", 1, 1, None)
    assert (log.stability_before, log.difficulty_before, log.reviewed_at) == (None, None, NOW)


@pytest.mark.parametrize("phase", ["after_card", "after_log", "after_streak", "commit"])
def test_any_failure_leaves_card_log_and_streak_unchanged(db, client, content, card, monkeypatch, srs_algorithm, phase):
    before = database_rows(db)
    real_touch, reached = streak_service.touch, []

    def fail(*_args, **_kwargs):
        db.flush()  # The partial writes really reach PostgreSQL before the fault.
        reached.append((card.last_reviewed, db.scalar(select(func.count()).select_from(ReviewLog)),
                        content.a.current_streak))
        raise RuntimeError("injected fault")

    def touch_then_fail(user, **kwargs):
        real_touch(user, **kwargs)
        fail()

    owner, name, fault = {
        "after_card": (ReviewLogRepository, "add", fail),
        "after_log": (streak_service, "touch", fail),
        "after_streak": (streak_service, "touch", touch_then_fail),
        "commit": (db, "commit", fail),
    }[phase]
    monkeypatch.setattr(owner, name, fault)
    with TestClient(app, raise_server_exceptions=False) as failing:
        safe_error(rate(failing, content.a, card.vocabulary_id))
    logged = 0 if phase == "after_card" else 1
    assert reached == [(NOW, logged, 5 if phase in ("after_streak", "commit") else 4)]
    assert not db.dirty and not db.new
    assert database_rows(db) == before


@pytest.mark.parametrize("values", [
    pytest.param({"last_reviewed": NOW + timedelta(microseconds=1)}, id="clock-backwards"),
    pytest.param({"stability": 5.0, "difficulty": 5.0}, id="state-without-review"),
    pytest.param({"repetition_count": 2147483647}, id="count-overflow"),
])
def test_unusable_card_is_a_safe_error_without_writes(db, client, content, card, srs_fsrs, values):
    for name, value in values.items():
        setattr(card, name, value)
    db.commit()
    before = database_rows(db)
    safe_error(rate(client, content.a, card.vocabulary_id))
    assert database_rows(db) == before


def test_cards_outside_the_users_flashcards_are_not_logged(db, client, content, card, srs_algorithm):
    before = database_rows(db)
    for user, word in ((content.b, card.vocabulary_id), (content.a, content.words[1].id)):
        edges.reads.failure(rate(client, user, word), 404, "not-found")
    assert database_rows(db) == before and before["review_logs"] == []


def due_everywhere(db, client, user, now):
    auth = rounds.headers(user)
    queue = success(client.get(edges.PATH, headers=auth))["total"]
    home = success(client.get("/api/v1/home", headers=auth))["reviewCount"]
    progress = success(client.get("/api/v1/progress", headers=auth))["vocabulary"]["dueToday"]
    facts = collect_notification_facts(db, user.id, now=now)
    assert facts is not None and queue == home == progress == facts.due_count
    return queue


def test_forgotten_card_stays_due_on_every_screen_until_recalled(db, client, content, card, play, srs_fsrs):
    card.next_review = NOW
    db.commit()
    now = NOW + timedelta(hours=9)
    for rating, due in (("good", 0), ("again", 1), ("again", 1), ("hard", 0), ("again", 1), ("good", 0)):
        play(now, rating)
        assert due_everywhere(db, client, content.a, now) == due
        now += timedelta(minutes=5)
    assert len(logs(db, content)) == 6


@pytest.mark.parametrize("history", [[], ["good"], ["good", "again"]], ids=["new", "reviewed", "forgotten"])
def test_undo_skip_and_add_again_keep_only_reviewed_cards(db, client, content, clock, srs_fsrs, history):
    c = content
    success(rounds.action(client, c))
    for minute, rating in enumerate(history):
        clock["now"] = NOW + timedelta(minutes=minute)
        success(rate(client, c.a, c.words[0].id, rating))
    before = database_rows(db)
    kept = bool(history)
    assert success(rounds.action(client, c, action="skip"))["isInFlashcard"] is kept
    if kept:
        assert database_rows(db) == before
    else:
        row = stored(db, c)
        assert (row.status, row.stability, row.difficulty, row.next_review) == ("skipped", None, None, None)
    success(rounds.action(client, c))
    row = stored(db, c)
    if kept:
        assert database_rows(db) == before and row.stability is not None
        assert len(logs(db, c)) == len(history)
    else:
        assert (row.status, row.stability, row.difficulty) == ("in_flashcard", None, None)


@pytest.mark.parametrize("action,status", [("skip", "in_flashcard"), ("flashcard", "skipped")])
def test_resetting_a_card_clears_leftover_memory_state(db, client, content, action, status):
    in_flashcard = status == "in_flashcard"
    db.add(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=content.words[0].id, status=status,
                                  is_in_flashcard=in_flashcard, stability=5.0, difficulty=5.0))
    db.commit()
    success(rounds.action(client, content, action=action))
    row = stored(db, content)
    assert (row.stability, row.difficulty, row.is_in_flashcard) == (None, None, not in_flashcard)
