"""Approved 08B same-day reminder policy."""
from datetime import date
from zoneinfo import ZoneInfo

from app.services.notification_facts_service import (
    NotificationFacts,
    daily_learning_needed,
    review_content_available,
)
from app.services.notification_payload import (
    NotificationPayload,
    build_notification_payload,
)
from app.services.streak_service import APP_TIMEZONE

VN = ZoneInfo(APP_TIMEZONE)


def eligible_types(facts: NotificationFacts | None, day: date) -> tuple[str, ...]:
    if facts is None or facts.business_date != day or not facts.has_registered_device:
        return ()
    if facts.evaluated_at.astimezone(VN).strftime("%H:%M") < facts.reminder_time:
        return ()
    kinds = []
    if facts.daily_reminder_enabled and daily_learning_needed(facts):
        kinds.append("daily_reminder")
    if facts.review_reminder_enabled and review_content_available(facts):
        kinds.append("review_due")
    return tuple(kinds)


def reminder_payload(kind: str, due_count: int) -> NotificationPayload:
    if kind == "review_due":
        return build_notification_payload(kind, title="Đến giờ ôn từ!", body=f"Bạn có {due_count} từ cần ôn hôm nay.")
    return build_notification_payload(kind, title="Đến giờ học!", body="Hãy tiếp tục bài học hôm nay.")
