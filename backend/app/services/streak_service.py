"""Learning streak transitions in Asia/Ho_Chi_Minh (contract 9.3)."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.models.user import User
from app.schemas.streak import StreakDto

# D-16: config.py does not expose a timezone variable; use module constant.
APP_TIMEZONE = "Asia/Ho_Chi_Minh"
_TZ = ZoneInfo(APP_TIMEZONE)


def today_vn(now: datetime | None = None) -> date:
    """Return the current calendar date in the Asia/Ho_Chi_Minh timezone.

    Args:
        now: An **aware** datetime.  When None, defaults to ``datetime.now(_TZ)``.

    Returns:
        The local date in the VN timezone.

    Raises:
        ValueError: If ``now`` is a naive datetime (no tzinfo).  This
            indicates a programming error — callers must always supply
            timezone-aware datetimes.
    """
    if now is None:
        now = datetime.now(_TZ)
    if now.tzinfo is None:
        raise ValueError(
            "today_vn() received a naive datetime; supply an aware datetime "
            "(e.g. datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))) or pass None."
        )
    return now.astimezone(_TZ).date()


def effective_streak(current: int, last: date | None, today: date) -> int:
    """Return the effective (display) streak for the read path.

    Contract 9.3 — when *reading* (/auth/me, /profile, /home, /progress):
    if ``lastLearningDate`` is ≥ 2 days before today → return 0 without
    touching the database.

    Args:
        current: The ``currentStreak`` stored in the DB.
        last:    The ``lastLearningDate`` stored in the DB (may be None).
        today:   The caller-supplied "today" date in VN timezone (use
                 ``today_vn()``).  Accepting it as a parameter allows tests
                 to fix time without monkeypatching.

    Returns:
        0 if ``last`` is None or ``(today - last).days >= 2``.
        ``current`` in all other cases (including ``last`` in the future,
        which can happen due to clock skew — safe to keep streak).
    """
    if last is None:
        return 0
    gap = (today - last).days
    if gap >= 2:
        return 0
    return current


def read_streak(user: User, *, now: datetime | None = None) -> StreakDto:
    """Read effective streak without changing the persisted learning date or count."""
    today = today_vn(now)
    return StreakDto(
        current=effective_streak(user.current_streak, user.last_learning_date, today),
        last_learning_date=user.last_learning_date,
        learned_today=user.last_learning_date == today,
    )


def touch(user: User, *, today: date | None = None) -> StreakDto:
    if today is None:
        today = today_vn()
    if user.last_learning_date != today:
        yesterday = user.last_learning_date is not None and (today - user.last_learning_date).days == 1
        user.current_streak = user.current_streak + 1 if yesterday else 1
        user.last_learning_date = today
    return StreakDto(current=user.current_streak, last_learning_date=today, learned_today=True)
