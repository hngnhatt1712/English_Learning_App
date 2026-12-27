"""Plan one flashcard rating with FSRS-6 or SM-2, without touching the ORM (contract 9.4)."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Literal

from app.schemas.vocabulary import SrsRating, VocabularyStatus
from app.services import fsrs_core
from app.services.fsrs_core import MemoryState, Rating
from app.services.spaced_repetition_service import (
    SrsStateError,
    calculate_review,
    check_review_clock,
    due_midnight,
    next_ease_factor,
    next_repetition_count,
    validate_srs_values,
)

if TYPE_CHECKING:
    from app.models.progress import UserVocabularyProgress

SrsAlgorithm = Literal["fsrs", "sm2"]
MASTERED_STABILITY_DAYS = 21


@dataclass(frozen=True, slots=True)
class CardState:
    """The stored scheduling state of one card."""

    repetition_count: int
    interval_days: int
    ease_factor: Decimal
    last_reviewed_at: datetime | None
    stability: float | None
    difficulty: float | None

    @classmethod
    def from_progress(cls, row: "UserVocabularyProgress") -> "CardState":
        return cls(
            repetition_count=row.repetition_count, interval_days=row.interval, ease_factor=row.ease_factor,
            last_reviewed_at=row.last_reviewed, stability=row.stability, difficulty=row.difficulty,
        )


@dataclass(frozen=True, slots=True)
class ReviewPlan:
    """Every value one rating writes to the card and to its review log."""

    status: VocabularyStatus
    repetition_count: int
    interval_days: int
    ease_factor: Decimal
    last_reviewed_at: datetime
    next_review_at: datetime
    stability: float | None
    difficulty: float | None
    # Log only.
    rating: Rating
    elapsed_days: int | None
    stability_before: float | None
    difficulty_before: float | None
    predicted_r: float | None
    algorithm: SrsAlgorithm
    params_version: str | None


def plan_review(card: CardState, rating: SrsRating, now: datetime, algorithm: SrsAlgorithm) -> ReviewPlan:
    """Compute the whole result first, so a failure never leaves a half-updated card."""
    if algorithm == "fsrs":
        return _plan_fsrs(card, rating, now)
    return _plan_sm2(card, rating, now)


def current_memory_state(card: CardState) -> MemoryState | None:
    """Return the FSRS state to schedule from: stored, converted from SM-2, or None if never reviewed."""
    if (card.stability is None) != (card.difficulty is None):
        raise SrsStateError("Stability and difficulty must be stored together")
    if card.last_reviewed_at is None and card.stability is not None:
        raise SrsStateError("A card that was never reviewed cannot have a memory state")
    if card.last_reviewed_at is None:
        return None
    try:
        if card.stability is None or card.difficulty is None:
            return fsrs_core.state_from_sm2(card.ease_factor, card.interval_days)
        return MemoryState(card.stability, card.difficulty)
    except ValueError:
        raise SrsStateError("Stored memory state is invalid") from None


def fsrs_status(rating: Rating, stability: float, repetition_count: int) -> VocabularyStatus:
    # A forgotten word is never mastered, even if a same-day lapse leaves S >= 21 (G4).
    if rating == Rating.AGAIN:
        return "learning"
    if stability >= MASTERED_STABILITY_DAYS:
        return "mastered"
    return "review" if repetition_count >= 2 else "learning"


def _plan_fsrs(card: CardState, rating: SrsRating, now: datetime) -> ReviewPlan:
    check_review_clock(now, card.last_reviewed_at)
    validate_srs_values(card.repetition_count, card.interval_days, card.ease_factor)
    before = current_memory_state(card)
    elapsed_days = _elapsed_days(card.last_reviewed_at, now)
    grade = Rating[rating.upper()]
    try:
        outcome = fsrs_core.review(before, elapsed_days or 0, grade)
    except ValueError:
        raise SrsStateError("FSRS cannot schedule this card") from None

    repetition_count = next_repetition_count(card.repetition_count, rating)
    # FSRS ignores the ease; it is maintained only so SRS_ALGORITHM can go back to sm2 (G1).
    ease_factor = next_ease_factor(card.ease_factor, rating)
    validate_srs_values(repetition_count, outcome.interval_days, ease_factor)
    return ReviewPlan(
        status=fsrs_status(grade, outcome.state.stability, repetition_count),
        repetition_count=repetition_count,
        interval_days=outcome.interval_days,
        ease_factor=ease_factor,
        last_reviewed_at=now.astimezone(timezone.utc),
        next_review_at=due_midnight(now, outcome.interval_days),
        stability=outcome.state.stability,
        difficulty=outcome.state.difficulty,
        rating=grade,
        elapsed_days=elapsed_days,
        stability_before=before.stability if before else None,
        difficulty_before=before.difficulty if before else None,
        predicted_r=outcome.predicted_retrievability,
        algorithm="fsrs",
        params_version=fsrs_core.PARAMS_VERSION,
    )


def _plan_sm2(card: CardState, rating: SrsRating, now: datetime) -> ReviewPlan:
    schedule = calculate_review(
        repetition_count=card.repetition_count, interval_days=card.interval_days,
        ease_factor=card.ease_factor, rating=rating, reviewed_at=now,
        last_reviewed_at=card.last_reviewed_at,
    )
    return ReviewPlan(
        status=schedule.status,
        repetition_count=schedule.repetition_count,
        interval_days=schedule.interval_days,
        ease_factor=schedule.ease_factor,
        last_reviewed_at=schedule.last_reviewed_at,
        next_review_at=schedule.next_review_at,
        # The old memory state no longer matches this review; FSRS converts the card again (G2).
        stability=None,
        difficulty=None,
        rating=Rating[rating.upper()],
        elapsed_days=_elapsed_days(card.last_reviewed_at, now),
        stability_before=card.stability,
        difficulty_before=card.difficulty,
        predicted_r=None,
        algorithm="sm2",
        params_version=None,
    )


def _elapsed_days(last_reviewed_at: datetime | None, now: datetime) -> int | None:
    if last_reviewed_at is None:
        return None
    try:
        return fsrs_core.elapsed_calendar_days(last_reviewed_at, now)
    except (ValueError, OverflowError):
        raise SrsStateError("Review dates cannot be compared") from None
