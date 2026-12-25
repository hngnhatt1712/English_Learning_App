"""Pure content signals and one-cutoff orchestration, without DB or SDK access."""
from contextlib import nullcontext
from dataclasses import FrozenInstanceError, fields, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from app.schemas.notification import NotificationSettingsDto
from app.services import notification_facts_service as facts
from app.services.streak_service import read_streak
from tests.factories import stored_user

NOW = datetime(2026, 12, 4, 17, tzinfo=UTC)


@pytest.fixture
def reader(monkeypatch):
    db = SimpleNamespace(no_autoflush=nullcontext())
    user = stored_user(current_streak=8)
    user_repo = Mock()
    user_repo.get_by_id.return_value = user
    monkeypatch.setattr(facts, "UserRepository", Mock(return_value=user_repo))
    settings = NotificationSettingsDto(daily_reminder_enabled=True, reminder_time="20:00", review_reminder_enabled=True)
    settings_read = Mock(return_value=settings)
    counts = Mock(return_value=SimpleNamespace(due_today=3))
    presence = Mock()
    presence.has_registered_device.return_value = True
    monkeypatch.setattr(facts, "get_settings", settings_read)
    monkeypatch.setattr(facts, "get_vocabulary_statistics", counts)
    monkeypatch.setattr(facts, "NotificationFactsRepository", Mock(return_value=presence))
    return SimpleNamespace(db=db, user=user, user_repo=user_repo, settings=settings, settings_read=settings_read,
                           counts=counts, presence=presence)


def collected(reader, **kwargs):
    result = facts.collect_notification_facts(reader.db, reader.user.id, **kwargs)
    assert result is not None
    return result


def test_default_clock_called_once_shared_aware_cutoff_and_no_midnight_drift(reader, monkeypatch):
    clock = Mock(wraps=datetime)
    clock.now.side_effect = [NOW - timedelta(microseconds=1), AssertionError("Second clock read")]
    monkeypatch.setattr(facts, "datetime", clock)
    real_streak, real_today = facts.read_streak, facts.today_vn
    streak, today = Mock(wraps=real_streak), Mock(wraps=real_today)
    monkeypatch.setattr(facts, "read_streak", streak)
    monkeypatch.setattr(facts, "today_vn", today)
    result = collected(reader)
    clock.now.assert_called_once_with(UTC)
    cutoff = result.evaluated_at
    assert result.business_date == date(2026, 12, 4)
    assert streak.call_args.kwargs["now"] is cutoff
    assert reader.counts.call_args.kwargs["now"] is cutoff
    assert today.call_args.args[0] is cutoff


@pytest.mark.parametrize("last", [None, date(2026, 12, 5), date(2026, 12, 4), date(2026, 11, 30), date(2026, 12, 6)])
def test_learning_signal_matches_existing_streak_read_including_future_date(reader, last):
    reader.user.last_learning_date = last
    before = (reader.user.current_streak, reader.user.last_learning_date)
    result = collected(reader, now=NOW)
    assert result.learned_today == read_streak(reader.user, now=NOW).learned_today
    assert result.last_learning_date == last
    assert (reader.user.current_streak, reader.user.last_learning_date) == before
    assert facts.daily_learning_needed(result) is (last != date(2026, 12, 5))


def test_vietnam_midnight_and_same_instant_in_other_zones(reader):
    reader.user.last_learning_date = date(2026, 12, 4)
    before = collected(reader, now=NOW - timedelta(microseconds=1))
    after = collected(reader, now=NOW)
    local = collected(reader, now=NOW.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")))
    west = collected(reader, now=NOW.astimezone(ZoneInfo("America/New_York")))
    assert before.learned_today and before.business_date == date(2026, 12, 4)
    assert not after.learned_today and after.business_date == date(2026, 12, 5)
    assert after == local == west and after.evaluated_at.tzinfo is UTC


class NoOffset(tzinfo):
    def utcoffset(self, dt):
        return None


@pytest.mark.parametrize("now", [NOW.replace(tzinfo=None), NOW.replace(tzinfo=NoOffset())])
def test_naive_or_nonaware_cutoff_rejected_before_any_query(reader, now):
    with pytest.raises(ValueError, match="aware"):
        collected(reader, now=now)
    reader.user_repo.get_by_id.assert_not_called()
    reader.settings_read.assert_not_called()
    reader.counts.assert_not_called()
    reader.presence.has_registered_device.assert_not_called()


def test_missing_user_produces_no_facts_or_content_decision(reader):
    reader.user_repo.get_by_id.return_value = None
    assert facts.collect_notification_facts(reader.db, uuid4(), now=NOW) is None
    reader.settings_read.assert_not_called()
    reader.counts.assert_not_called()
    reader.presence.has_registered_device.assert_not_called()


@pytest.mark.parametrize("learned,due", [(False, 0), (False, 3), (True, 0), (True, 3)])
@pytest.mark.parametrize("daily,review", [(False, False), (False, True), (True, False), (True, True)])
@pytest.mark.parametrize("device", [False, True])
def test_content_predicates_do_not_decide_switch_time_device_or_send_policy(reader, learned, due, daily, review, device):
    base = collected(reader, now=NOW)
    value = replace(base, learned_today=learned, due_count=due, has_registered_device=device,
                    daily_reminder_enabled=daily, review_reminder_enabled=review, reminder_time="23:59")
    assert facts.daily_learning_needed(value) is (not learned)
    assert facts.review_content_available(value) is (due > 0)
    assert not ({"eligible", "send_now", "daily_eligible", "review_eligible"} & {field.name for field in fields(value)})


def test_snapshot_is_frozen_contains_no_user_secret_or_token_and_settings_are_copied(reader):
    reader.user.username = "synthetic-private-username"
    reader.user.email = "private@example.test"
    reader.user.password_hash = "synthetic-password-hash"
    result = collected(reader, now=NOW)
    field_name = "due_count"
    with pytest.raises(FrozenInstanceError):
        setattr(result, field_name, 9)
    reader.settings.reminder_time = "07:30"
    assert result.reminder_time == "20:00"
    assert not any(secret in repr(result) for secret in (reader.user.username, reader.user.email, reader.user.password_hash))
    assert not any("token" in field.name or "credential" in field.name for field in fields(result))
