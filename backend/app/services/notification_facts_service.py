"""Read facts for one user; content signals are not a send-now decision."""
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.repositories.notification_facts_repository import NotificationFactsRepository
from app.repositories.user_repository import UserRepository
from app.services.learning_statistics_service import get_vocabulary_statistics
from app.services.notification_settings_service import get_settings
from app.services.streak_service import read_streak, today_vn


@dataclass(frozen=True, slots=True)
class NotificationFacts:
    user_id: UUID
    evaluated_at: datetime
    business_date: date
    last_learning_date: date | None
    learned_today: bool
    daily_reminder_enabled: bool
    reminder_time: str
    review_reminder_enabled: bool
    due_count: int
    has_registered_device: bool


def collect_notification_facts(
    db: Session, user_id: UUID, *, now: datetime | None = None,
) -> NotificationFacts | None:
    """Return facts, or None for a missing user; never flush/commit/write.

    The caller owns the Session/transaction. A single cutoff is not a shared
    MVCC snapshot: READ COMMITTED statements may observe intervening commits,
    and existing ORM identities follow the caller's Session caching semantics.
    Use a fresh read Session for fresh persisted user/settings observations.
    """
    cutoff = now if now is not None else datetime.now(UTC)
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("Notification facts require an aware cutoff")
    cutoff = cutoff.astimezone(UTC)
    business_date = today_vn(cutoff)
    # Read helpers use ORM queries. Prevent accidental writes of caller-pending
    # objects, without refreshing/discarding or changing their state/isolation.
    with db.no_autoflush:
        user = UserRepository(db).get_by_id(user_id)
        if user is None:
            return None
        streak = read_streak(user, now=cutoff)
        settings = get_settings(db, user_id)
        statistics = get_vocabulary_statistics(db, user_id, now=cutoff)
        has_device = NotificationFactsRepository(db).has_registered_device(user_id)
        return NotificationFacts(
            user_id=user.id, evaluated_at=cutoff, business_date=business_date,
            last_learning_date=streak.last_learning_date, learned_today=streak.learned_today,
            daily_reminder_enabled=settings.daily_reminder_enabled,
            reminder_time=settings.reminder_time, review_reminder_enabled=settings.review_reminder_enabled,
            due_count=statistics.due_today, has_registered_device=has_device,
        )


def daily_learning_needed(facts: NotificationFacts) -> bool:
    """Content only: not learned today; no flags, time, devices or frequency policy."""
    return not facts.learned_today


def review_content_available(facts: NotificationFacts) -> bool:
    """Content only: at least one card satisfies the shared due predicate."""
    return facts.due_count > 0
