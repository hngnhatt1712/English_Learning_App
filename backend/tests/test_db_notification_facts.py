"""Migrated scratch PostgreSQL facts, parity and read-only/consistency boundaries."""
import json
import os
from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from app.database.base import Base
from app.models import (
    DeviceToken,
    NotificationSettings,
    Question,
    QuizAnswer,
    QuizAttempt,
    User,
    UserTopicProgress,
    UserVocabularyProgress,
)
from app.repositories.device_token_repository import DeviceTokenRepository
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.notification import DeviceTokenRequest
from app.services import (
    device_token_service,
    flashcard_service,
    learning_statistics_service,
    progress_service,
    streak_service,
)
from app.services import notification_facts_service as facts
from app.services.home_service import get_home
from app.services.logout_service import logout
from app.services.notification_service import NotificationService
from app.services.notification_settings_service import get_settings
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from tests import test_db_level_progress as guarded

scratch_engine = guarded.scratch_engine
db = guarded.db
content = guarded.content
NOW = datetime(2026, 12, 4, 17, tzinfo=UTC)


def collected(db, user, now=NOW):
    result = facts.collect_notification_facts(db, user.id, now=now)
    assert result is not None
    return result


def words(content):
    return [word for group in content.topics for topic in group for word in content.words[topic.id]]


@pytest.fixture
def cards(db, content):
    specs = [
        ("new", False, NOW - timedelta(days=1)),
        ("skipped", False, NOW - timedelta(days=1)),
        ("in_flashcard", True, NOW - timedelta(microseconds=1)),
        ("learning", True, NOW),
        ("review", True, NOW),
        ("mastered", True, NOW + timedelta(microseconds=1)),
        ("review", True, None),
        ("in_flashcard", True, NOW + timedelta(days=1)),
        ("learning", True, NOW - timedelta(days=5)),
    ]
    for word, (status, flag, due) in zip(words(content)[:len(specs)], specs, strict=True):
        db.add(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=word.id, status=status,
                                      is_in_flashcard=flag, next_review=due))
    db.add_all([UserVocabularyProgress(user_id=content.b.id, vocabulary_id=word.id,
                                       status="review", is_in_flashcard=True, next_review=NOW - timedelta(days=1))
                for word in words(content)[:7]])
    db.flush()


def snapshot(db):
    return {name: sorted(json.dumps(dict(row), default=str, sort_keys=True) for row in db.execute(select(table)).mappings())
            for name, table in Base.metadata.tables.items()}


def test_absent_settings_return_same_api_defaults_without_creating_rows(db, content):
    assert db.get(NotificationSettings, content.a.id) is None
    before = snapshot(db)
    with guarded.sql_log(db) as statements:
        result = collected(db, content.a)
    api = get_settings(db, content.a.id)
    assert (result.daily_reminder_enabled, result.reminder_time, result.review_reminder_enabled) == (
        api.daily_reminder_enabled, api.reminder_time, api.review_reminder_enabled) == (True, "20:00", True)
    assert not result.has_registered_device and result.due_count == 0
    assert db.get(NotificationSettings, content.a.id) is None and snapshot(db) == before
    assert len(statements) == 4 and all(sql.upper().startswith("SELECT") for sql in statements)
    assert "EXISTS" in statements[-1] and "fcm_token" not in statements[-1]


@pytest.mark.parametrize("daily,review", [(False, False), (False, True), (True, False), (True, True)])
def test_saved_flags_and_wall_clock_are_independent_data_and_user_scoped(db, content, daily, review):
    db.add_all([NotificationSettings(user_id=content.a.id, daily_reminder_enabled=daily, reminder_time="07:35", review_reminder_enabled=review),
                NotificationSettings(user_id=content.b.id, daily_reminder_enabled=not daily, reminder_time="23:59", review_reminder_enabled=not review)])
    db.flush()
    a, b = collected(db, content.a), collected(db, content.b)
    assert (a.daily_reminder_enabled, a.reminder_time, a.review_reminder_enabled) == (daily, "07:35", review)
    assert (b.daily_reminder_enabled, b.reminder_time, b.review_reminder_enabled) == (not daily, "23:59", not review)


@pytest.mark.parametrize("last", [None, date(2026, 12, 5), date(2026, 12, 4), date(2026, 11, 30), date(2026, 12, 6)])
def test_learning_dates_match_home_streak_without_resetting_historical_count(db, content, last):
    content.a.current_streak, content.a.last_learning_date = 9, last
    db.flush()
    before = snapshot(db)
    value = collected(db, content.a)
    assert value.learned_today == streak_service.read_streak(content.a, now=NOW).learned_today
    assert value.learned_today == get_home(db, content.a, now=NOW).streak.learned_today
    assert value.last_learning_date == last and snapshot(db) == before
    assert content.a.current_streak == 9


def test_midnight_in_vietnam_not_utc_and_timezone_equivalent_instants(db, content):
    content.a.last_learning_date = date(2026, 12, 4)
    db.flush()
    before = collected(db, content.a, NOW - timedelta(microseconds=1))
    after = collected(db, content.a, NOW)
    assert before.business_date == date(2026, 12, 4) and before.learned_today
    assert after.business_date == date(2026, 12, 5) and not after.learned_today
    assert after == collected(db, content.a, NOW.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")))


@pytest.mark.parametrize("delta,expected", [(-1, 2), (0, 4), (1, 5)])
def test_due_boundary_null_schedule_flag_status_and_other_users(db, content, cards, delta, expected):
    cutoff = NOW + timedelta(microseconds=delta)
    assert collected(db, content.a, cutoff).due_count == expected
    assert collected(db, content.b, cutoff).due_count == 7
    assert collected(db, content.a, cutoff.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))).due_count == expected


@pytest.mark.parametrize("status,flag,due,expected", [
    ("new", False, NOW, 0), ("skipped", False, NOW - timedelta(days=1), 0),
    ("in_flashcard", True, NOW, 1), ("learning", True, NOW, 1),
    ("review", True, NOW, 1), ("mastered", True, NOW, 1),
    ("review", True, None, 0), ("mastered", True, NOW + timedelta(microseconds=1), 0),
])
def test_due_uses_shared_predicate_not_review_status_alone(db, content, status, flag, due, expected):
    db.add(UserVocabularyProgress(user_id=content.a.id, vocabulary_id=words(content)[0].id,
                                  status=status, is_in_flashcard=flag, next_review=due))
    db.flush()
    assert collected(db, content.a).due_count == expected


@pytest.mark.parametrize("status,flag,sqlstate", [(None, True, "23502"), ("review", None, "23502"), ("skipped", True, "23514")])
def test_null_status_flag_and_inconsistent_legacy_state_are_db_rejected_not_reinterpreted(db, content, status, flag, sqlstate):
    with pytest.raises(IntegrityError) as caught, db.begin_nested():
        db.execute(insert(Base.metadata.tables["user_vocabulary_progress"]).values(
            user_id=content.a.id, vocabulary_id=words(content)[0].id,
            status=status, is_in_flashcard=flag, next_review=NOW,
        ))
    assert getattr(caught.value.orig, "pgcode", None) == sqlstate
    assert collected(db, content.a).due_count == 0


@pytest.mark.parametrize("count", [0, 1, 4])
def test_device_exists_is_owned_not_stale_and_does_not_multiply_due(db, content, cards, count):
    raw = "synthetic-private-token-"
    for user, total in [(content.a, count), (content.b, 2)]:
        db.add_all([DeviceToken(user_id=user.id, fcm_token=f"{raw}{user.id}-{n}", updated_at=datetime(2020, 1, 1, tzinfo=UTC)) for n in range(total)])
    db.flush()
    result = collected(db, content.a)
    assert result.has_registered_device is (count > 0) and result.due_count == 4
    assert collected(db, content.b).has_registered_device
    assert raw not in repr(result)


def test_transfer_and_owner_scoped_logout_change_presence(db, content):
    token = " synthetic-transfer-" + uuid4().hex + " "
    payload = DeviceTokenRequest(fcm_token=token, platform="android")
    device_token_service.register_device_token(db, content.a.id, payload)
    assert collected(db, content.a).has_registered_device and not collected(db, content.b).has_registered_device
    device_token_service.register_device_token(db, content.b.id, payload)
    assert not collected(db, content.a).has_registered_device and collected(db, content.b).has_registered_device
    logout(db, content.a.id, token)
    assert collected(db, content.b).has_registered_device
    logout(db, content.b.id, token)
    assert not collected(db, content.b).has_registered_device


def test_due_parity_with_real_home_progress_and_flashcard_counter_at_same_cutoff(db, content, cards, monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz is None else NOW.astimezone(tz)

    monkeypatch.setattr(learning_statistics_service, "datetime", FixedClock)
    monkeypatch.setattr(flashcard_service, "datetime", FixedClock)
    value = collected(db, content.a)
    home = get_home(db, content.a, now=NOW)
    progress = progress_service.ProgressService(db).get_progress(content.a)
    items, total = flashcard_service.list_due_flashcards(VocabularyRepository(db), content.a.id, page=1, limit=1)
    assert value.due_count == home.review_count == progress.vocabulary.due_today == total == 4
    assert len(items) == 1
    assert value.learned_today == home.streak.learned_today


def test_read_only_no_autoflush_commit_write_helper_or_send_and_all_rows_preserved(db, content, cards, monkeypatch):
    content.a.current_streak, content.a.last_learning_date = 8, date(2026, 12, 1)
    topic = content.topics[0][0]
    question = Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Existing",
                        payload={"options": [{"id": "a", "text": "one"}], "correctOptionId": "a"})
    db.add_all([NotificationSettings(user_id=content.a.id, daily_reminder_enabled=False, reminder_time="07:30"),
                DeviceToken(user_id=content.a.id, fcm_token="synthetic-private-token"),
                UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="unlocked", stars=4),
                QuizAttempt(user_id=content.a.id, kind="vocabulary_quiz", topic_id=topic.id, total_questions=1,
                            correct_count=1, score_percent=100, completed_at=NOW,
                            answers=[QuizAnswer(question=question, is_correct=True, answer={"type": "multiple_choice", "optionId": "a"})])])
    db.flush()
    before = snapshot(db)
    # Pending state belongs to the caller. Collector must not flush/discard it.
    content.b.username = "pending-user-name"
    pending = NotificationSettings(user_id=content.b.id, reminder_time="09:00")
    db.add(pending)
    forbidden = Mock(side_effect=AssertionError("Collector attempted a write or send"))
    with guarded.sql_log(db) as statements, monkeypatch.context() as patch:
        for method in ("flush", "commit", "rollback"):
            patch.setattr(db, method, forbidden)
        for owner, method in ((streak_service, "touch"), (flashcard_service, "rate_flashcard"),
                              (DeviceTokenRepository, "upsert"), (DeviceTokenRepository, "delete_by_user_and_token"),
                              (NotificationService, "send")):
            patch.setattr(owner, method, forbidden)
        value = collected(db, content.a)
        assert facts.daily_learning_needed(value) and facts.review_content_available(value)
    forbidden.assert_not_called()
    assert 3 <= len(statements) <= 4 and all(sql.upper().startswith("SELECT") for sql in statements)
    assert pending in db.new and content.b in db.dirty
    with db.no_autoflush:
        assert snapshot(db) == before


def test_missing_user_only_one_select_and_no_default_facts(db):
    with guarded.sql_log(db) as statements:
        assert facts.collect_notification_facts(db, uuid4(), now=NOW) is None
    assert len(statements) == 1 and statements[0].upper().startswith("SELECT")


def test_read_committed_can_mix_commits_despite_one_cutoff(scratch_engine, monkeypatch):
    uid = uuid4()
    with Session(scratch_engine) as setup, setup.begin():
        setup.add(User(id=uid, username="mvcc_" + uid.hex, email=uid.hex + "@example.test", password_hash="test-only"))
        setup.flush()
        setup.add(NotificationSettings(user_id=uid, daily_reminder_enabled=False, review_reminder_enabled=False))
    original = facts.get_settings

    def update_between_selects(db, user_id):
        with Session(scratch_engine) as writer, writer.begin():
            writer.execute(update(User).where(User.id == uid).values(last_learning_date=date(2026, 12, 5)))
            writer.execute(update(NotificationSettings).where(NotificationSettings.user_id == uid).values(review_reminder_enabled=True))
        return original(db, user_id)

    monkeypatch.setattr(facts, "get_settings", update_between_selects)
    with Session(scratch_engine) as reader:
        assert reader.connection().get_isolation_level() == "READ COMMITTED"
        value = facts.collect_notification_facts(reader, uid, now=NOW)
    assert value is not None and not value.learned_today and value.review_reminder_enabled
    with Session(scratch_engine) as observer:
        assert observer.scalar(select(User.last_learning_date).where(User.id == uid)) == value.business_date
