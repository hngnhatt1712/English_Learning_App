"""Flashcard ratings on guarded, migrated scratch PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from app.models import User, UserVocabularyProgress
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.flashcard import FlashcardReviewRequest
from app.services import flashcard_service, round_service, streak_service
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests import db_guard
from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content
client = rounds.client
PATH = "/api/v1/flashcards/review"
NOW = datetime(2026, 11, 27, 17, tzinfo=timezone.utc)
TODAY = streak_service.today_vn(NOW)


@pytest.fixture(autouse=True)
def review_clock(monkeypatch):
    class Clock:
        @staticmethod
        def now(tz):
            return NOW.astimezone(tz)

    monkeypatch.setattr(flashcard_service, "datetime", Clock)


def rate(client, user, word_id, rating):
    return client.post(PATH, headers=rounds.headers(user), json={"vocabularyId": str(word_id), "rating": rating})


def test_c1_first_review_and_reschedule(db, client, content, monkeypatch, srs_sm2):
    class Clock(datetime):
        instant = NOW

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz)

    monkeypatch.setattr(round_service, "datetime", Clock)
    monkeypatch.setattr(flashcard_service, "datetime", Clock)
    revision = db.scalar(text("SELECT version_num FROM alembic_version"))
    assert revision == db_guard.alembic_head()
    print(f"PostgreSQL test {db.scalar(text('SHOW server_version'))}, revision {revision}")
    c = content
    headers = rounds.headers(c.a)
    word_id = c.words[0].id
    initial = rounds.success(rounds.action(client, c))
    assert initial == {"vocabularyId": str(word_id), "status": "in_flashcard", "isInFlashcard": True}
    library = rounds.success(client.get("/api/v1/flashcards", headers=headers))
    assert library["total"] == 1 and library["items"][0]["id"] == str(word_id)
    due = rounds.success(client.get(PATH, headers=headers))
    assert due["total"] == 1
    [card] = due["items"]
    assert card["vocabulary"]["id"] == str(word_id)
    assert card["lastReviewedAt"] is None
    assert card["nextReviewAt"] == library["items"][0]["addedAt"] == "2026-11-27T17:00:00Z"
    good = rounds.success(rate(client, c.a, word_id, "good"))
    assert (good["repetitionCount"], good["nextReviewAt"]) == (1, "2026-11-28T17:00:00Z")
    assert rounds.success(client.get(PATH, headers=headers))["total"] == 0

    again = rounds.success(rate(client, c.a, word_id, "again"))
    assert (again["repetitionCount"], again["nextReviewAt"], again["easeFactor"]) == (0, good["nextReviewAt"], 2.3)
    saved = rounds.saved_state(db, c)
    assert saved["last_reviewed"] == NOW and saved["added_to_flashcard_at"] == NOW
    assert rounds.success(rounds.action(client, c, action="skip"))["isInFlashcard"] is True
    assert rounds.saved_state(db, c) == saved
    library = rounds.success(client.get("/api/v1/flashcards", headers=headers))
    assert library["items"][0]["nextReviewAt"] == again["nextReviewAt"]
    monkeypatch.setattr(Clock, "instant", NOW + timedelta(days=1))
    [card] = rounds.success(client.get(PATH, headers=headers))["items"]
    assert card["lastReviewedAt"] == "2026-11-27T17:00:00Z" and card["nextReviewAt"] == again["nextReviewAt"]


def test_due_filter_and_stable_pages_on_postgresql(db, client, content):
    c = content
    earlier = NOW - timedelta(microseconds=1)
    for i, due_at in enumerate((NOW, NOW, earlier, NOW + timedelta(microseconds=1), None, earlier, earlier)):
        db.add(UserVocabularyProgress(
            user_id=c.b.id if i == 6 else c.a.id,
            vocabulary_id=c.words[i].id,
            next_review=due_at,
            is_in_flashcard=i != 5,
            status="skipped" if i == 5 else "in_flashcard",
        ))
    db.commit()

    headers = rounds.headers(c.a)
    ordered = [c.words[2].id, *sorted((c.words[0].id, c.words[1].id))]
    for page in range(1, 5):
        data = rounds.success(client.get(PATH, headers=headers, params={"page": page, "limit": 1}))
        assert (data["total"], data["page"], data["limit"], data["totalPages"]) == (3, page, 1, 3)
        assert [item["vocabulary"]["id"] for item in data["items"]] == [str(id_) for id_ in ordered[page - 1:page]]
    rounds.error(client.get(PATH, headers=headers, params={"limit": 101}), 422, "validation-error", "limit", "MAX_VALUE")
    rounds.error(client.get(PATH), 401, "unauthorized")


@pytest.mark.parametrize(("rating", "count", "days", "factor"), [
    ("again", 0, 1, "2.3"), ("hard", 2, 7, "2.35"),
    ("good", 3, 15, "2.5"), ("easy", 3, 20, "2.65"),
])
def test_persisted_rating_and_undo(db, client, content, srs_sm2, rating, count, days, factor):
    c = content
    rounds.success(rounds.action(client, c))
    initial = rounds.saved_state(db, c)
    row = db.get(UserVocabularyProgress, (c.a.id, c.words[0].id))
    row.status, row.repetition_count, row.interval = "review", 2, 6
    row.next_review = NOW + timedelta(days=1)
    c.a.last_learning_date = TODAY - timedelta(days=1)
    db.commit()
    result = rounds.success(rate(client, c.a, c.words[0].id, rating))
    saved = rounds.saved_state(db, c)
    status = "learning" if count < 2 else "review"
    due = NOW + timedelta(days=days)
    assert result == {
        "vocabularyId": str(c.words[0].id), "status": status, "repetitionCount": count,
        "intervalDays": days, "easeFactor": float(factor), "nextReviewAt": due.isoformat().replace("+00:00", "Z"),
        "streak": {"current": 5, "lastLearningDate": TODAY.isoformat(), "learnedToday": True},
        "memory": None, "memoryLevel": None,
    }
    assert saved == {
        "status": status, "is_in_flashcard": True, "repetition_count": count, "interval": days,
        "ease_factor": Decimal(factor), "last_reviewed": NOW, "next_review": due,
        "added_to_flashcard_at": initial["added_to_flashcard_at"],
    }
    assert (c.a.current_streak, c.a.last_learning_date) == (5, TODAY)
    if rating == "again":
        rounds.success(rounds.action(client, c, action="skip"))
        assert rounds.saved_state(db, c) == saved


def test_same_day_ratings_on_shared_vocabulary(db, content, client, srs_algorithm):
    c = content
    for user in (c.a, c.b):
        rounds.success(rounds.action(client, c, user=user))
    other_before = rounds.state(db, c, user=c.b)
    other_streak = (c.b.current_streak, c.b.last_learning_date)
    c.a.last_learning_date = TODAY - timedelta(days=1)
    db.commit()
    for count, days in {"sm2": [(1, 1), (2, 6)], "fsrs": [(1, 2), (2, 2)]}[srs_algorithm]:
        result = rounds.success(rate(client, c.a, c.words[0].id, "good"))
        assert (result["repetitionCount"], result["intervalDays"], result["streak"]["current"]) == (count, days, 5)
    assert rounds.state(db, c, user=c.b) == other_before
    assert (c.b.current_streak, c.b.last_learning_date) == other_streak


def test_missing_removed_foreign_and_invalid(db, content, client, srs_algorithm):
    c = content
    rounds.success(rounds.action(client, c))
    before = rounds.saved_state(db, c)
    for user, word in ((c.b, c.words[0].id), (c.a, uuid4()), (c.a, c.words[1].id)):
        rounds.error(rate(client, user, word, "easy"), 404, "not-found")
    rounds.error(rate(client, c.a, "bad-id", "good"), 422, "validation-error", "vocabularyId", "INVALID_FORMAT")
    rounds.error(rate(client, c.a, c.words[0].id, "other"), 422, "validation-error", "rating", "INVALID_ENUM")
    rounds.error(client.post(PATH, json={"vocabularyId": str(c.words[0].id), "rating": "again"}),
                 401, "unauthorized")
    assert rounds.saved_state(db, c) == before
    rounds.success(rounds.action(client, c, action="skip"))
    rounds.error(rate(client, c.a, c.words[0].id, "good"), 404, "not-found")
    assert rounds.state(db, c, user=c.b) is None


def test_failure_rolls_back_flushed_card_and_streak(db, client, content, monkeypatch, srs_algorithm):
    c = content
    rounds.success(rounds.action(client, c))
    before = rounds.saved_state(db, c)
    c.a.last_learning_date = TODAY - timedelta(days=1)
    db.commit()
    flushed = []

    def fail_commit():
        db.flush()
        flushed.append((rounds.saved_state(db, c)["last_reviewed"], c.a.current_streak))
        raise RuntimeError("simulated failure after flush")

    monkeypatch.setattr(db, "commit", fail_commit)
    rounds.error(rate(client, c.a, c.words[0].id, "again"), 500, "internal-error")
    assert flushed == [(NOW, 5)]
    assert rounds.saved_state(db, c) == before
    assert (c.a.current_streak, c.a.last_learning_date) == (4, TODAY - timedelta(days=1))


def test_two_concurrent_ratings_use_latest_schedule(scratch_engine, srs_algorithm):
    with Session(scratch_engine, expire_on_commit=False) as setup:
        c = rounds.make_content(setup)
        user_id, word_id = c.a.id, c.words[0].id
        c.a.last_learning_date = TODAY - timedelta(days=1)
        setup.add(UserVocabularyProgress(user_id=user_id, vocabulary_id=word_id,
                                         status="in_flashcard", is_in_flashcard=True, next_review=None))
        setup.commit()

    ready = Barrier(2)

    def review():
        with Session(scratch_engine) as session:
            user = session.get(User, user_id)
            assert user is not None
            ready.wait(timeout=15)
            request = FlashcardReviewRequest.model_validate({"vocabularyId": word_id, "rating": "good"})
            return flashcard_service.rate_flashcard(VocabularyRepository(session), user, request)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(review) for _ in range(2)]
        results = sorted((future.result(timeout=30) for future in futures), key=lambda r: r.repetition_count)
    first, second = {"sm2": (1, 6), "fsrs": (2, 2)}[srs_algorithm]
    assert [(r.repetition_count, r.interval_days, r.streak.current) for r in results] == [(1, first, 5), (2, second, 5)]
    with Session(scratch_engine) as session:
        card = session.get(UserVocabularyProgress, (user_id, word_id))
        assert card is not None
        assert (card.repetition_count, card.interval, card.status, card.last_reviewed) == (2, second, "review", NOW)
        assert card.next_review == NOW + timedelta(days=second)
        user = session.get(User, user_id)
        assert user is not None and user.current_streak == 5
