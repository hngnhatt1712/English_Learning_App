"""Flashcard scheduling according to API contract §9.4."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, DecimalException, localcontext
from math import isfinite
from zoneinfo import ZoneInfo

from app.schemas.vocabulary import SrsRating, VocabularyStatus
from app.services.streak_service import APP_TIMEZONE

_LOCAL_ZONE = ZoneInfo(APP_TIMEZONE)
_MIN_EASE = Decimal("1.3")
# Both counters are PostgreSQL INTEGER in UserVocabularyProgress; this is a
# storage boundary, not a product cap on the interval or number of reviews.
_INTEGER_MAX = (1 << 31) - 1
# PostgreSQL unconstrained NUMERIC implementation limits (not typmod/product caps).
_NUMERIC_INTEGER_DIGITS = 131072
_NUMERIC_SCALE = 16383


class SrsStateError(ValueError):
    """Server-side SRS state cannot be used, stored or returned safely."""


def _validate_values(count: int, interval: int, ease: Decimal) -> None:
    if any(type(value) is not int or not 0 <= value <= _INTEGER_MAX for value in (count, interval)):
        raise SrsStateError("SRS counters exceed PostgreSQL INTEGER storage")
    if not isinstance(ease, Decimal) or not ease.is_finite() or ease < _MIN_EASE:
        raise SrsStateError("SRS ease must be finite and at least 1.3")
    scale = max(0, len(ease.as_tuple().digits) - ease.adjusted() - 1)
    if ease.adjusted() + 1 > _NUMERIC_INTEGER_DIGITS or scale > _NUMERIC_SCALE:
        raise SrsStateError("SRS ease exceeds PostgreSQL NUMERIC storage")
    # NUMERIC is unconstrained in the model. The public DTO uses float, so a
    # Decimal that would become Infinity cannot be returned as a JSON number.
    if not isfinite(float(ease)):
        raise SrsStateError("SRS ease cannot be represented by the response DTO")


@dataclass(frozen=True)
class ReviewSchedule:
    repetition_count: int
    interval_days: int
    ease_factor: Decimal
    status: VocabularyStatus
    last_reviewed_at: datetime
    next_review_at: datetime


def _round_days(days: Decimal) -> int:
    return int(days.to_integral_value(rounding=ROUND_HALF_UP))


def calculate_review(
    *,
    repetition_count: int,
    interval_days: int,
    ease_factor: Decimal,
    rating: SrsRating,
    reviewed_at: datetime,
    last_reviewed_at: datetime | None = None,
) -> ReviewSchedule:
    """Preflight one rating from the locked card's latest state, without mutations."""
    try:
        if reviewed_at.utcoffset() is None:
            raise SrsStateError("reviewed_at must be timezone-aware")
        if last_reviewed_at is not None:
            if last_reviewed_at.utcoffset() is None:
                raise SrsStateError("last_reviewed_at must be timezone-aware")
            if reviewed_at.astimezone(timezone.utc) < last_reviewed_at.astimezone(timezone.utc):
                raise SrsStateError("SRS review clock moved backwards")
        _validate_values(repetition_count, interval_days, ease_factor)
        # Keep EF +/- 0.15 exact even for large NUMERIC values. Precision covers
        # its integer/fractional digits, INTEGER multiplication and fixed factors.
        integer_digits = max(1, ease_factor.adjusted() + 1)
        scale = max(0, len(ease_factor.as_tuple().digits) - ease_factor.adjusted() - 1)
        with localcontext() as context:
            context.prec = integer_digits + max(2, scale) + len(str(_INTEGER_MAX)) + 4
            return _calculate_review(
                repetition_count=repetition_count, interval_days=interval_days,
                ease_factor=ease_factor, rating=rating, reviewed_at=reviewed_at,
            )
    except (DecimalException, OverflowError):
        raise SrsStateError("SRS calculation exceeds representation limits") from None


def _calculate_review(
    *, repetition_count: int, interval_days: int, ease_factor: Decimal,
    rating: SrsRating, reviewed_at: datetime,
) -> ReviewSchedule:
    """The existing §9.4 formulas; representability is checked before scheduling."""
    if reviewed_at.utcoffset() is None:
        raise ValueError("reviewed_at must be timezone-aware")

    if rating == "again":
        interval_days = 1
        repetition_count = 0
        ease_factor = max(_MIN_EASE, ease_factor - Decimal("0.2"))
    elif rating == "hard":
        interval_days = max(1, _round_days(interval_days * Decimal("1.2")))
        ease_factor = max(_MIN_EASE, ease_factor - Decimal("0.15"))
    elif rating in ("good", "easy"):
        if repetition_count == 0:
            interval_days = 1
        elif repetition_count == 1:
            interval_days = 6
        else:
            days = interval_days * ease_factor
            if rating == "easy":
                days *= Decimal("1.3")
            interval_days = _round_days(days)
        repetition_count += 1
        if rating == "easy":
            ease_factor += Decimal("0.15")
    else:
        raise ValueError("Unknown flashcard rating")

    status: VocabularyStatus = "learning"
    if interval_days >= 21:
        status = "mastered"
    elif repetition_count >= 2:
        status = "review"

    _validate_values(repetition_count, interval_days, ease_factor)
    due_date = reviewed_at.astimezone(_LOCAL_ZONE).date() + timedelta(days=interval_days)
    midnight = datetime.combine(due_date, time.min, tzinfo=_LOCAL_ZONE)
    return ReviewSchedule(
        repetition_count=repetition_count,
        interval_days=interval_days,
        ease_factor=ease_factor,
        status=status,
        last_reviewed_at=reviewed_at.astimezone(timezone.utc),
        next_review_at=midnight.astimezone(timezone.utc),
    )
