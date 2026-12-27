"""Read-only memory state, level, interval preview and forgetting curve of flashcards (contract 9.4.5)."""
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from app.models.progress import UserVocabularyProgress
from app.models.review_log import ReviewLog
from app.schemas.flashcard import (
    IntervalPreviewDto,
    MemoryCurvePointDto,
    MemoryLevel,
    MemoryStateDto,
    ReviewHistoryItemDto,
)
from app.schemas.vocabulary import SrsRating
from app.services import fsrs_core
from app.services.fsrs_core import MemoryState
from app.services.review_scheduler import (
    CardState,
    ReviewPlan,
    SrsAlgorithm,
    current_memory_state,
    plan_review,
)
from app.services.spaced_repetition_service import SrsStateError

logger = logging.getLogger(__name__)

STRONG_RECALL = 0.9
FAIR_RECALL = 0.7
MIN_CURVE_DAYS, MAX_CURVE_DAYS = 14, 730
MAX_CURVE_POINTS = 61
_RATINGS: tuple[SrsRating, ...] = ("again", "hard", "good", "easy")  # Order of fsrs_core.Rating.


@dataclass(frozen=True, slots=True)
class CardMemory:
    """What the API shows about one card; every field is None when it cannot be computed."""

    state: MemoryState | None = None  # Unrounded, for the forgetting curve.
    memory: MemoryStateDto | None = None
    memory_level: MemoryLevel | None = None
    interval_preview: IntervalPreviewDto | None = None

    @property
    def retrievability(self) -> float | None:
        return self.memory.retrievability if self.memory else None


def read_card_memory(row: UserVocabularyProgress, now: datetime, algorithm: SrsAlgorithm) -> CardMemory:
    """Describe a stored card at ``now`` without writing; an unusable card gives empty values (H3)."""
    card = CardState.from_progress(row)
    now = _reading_time(card.last_reviewed_at, now)
    try:
        # The same planner as POST, so a preview always equals the interval of the next rating.
        plans = {rating: plan_review(card, rating, now, algorithm) for rating in _RATINGS}
        state = current_memory_state(card) if algorithm == "fsrs" else None
    except SrsStateError:
        logger.warning("Skipping memory values of a flashcard with unusable review state, vocabulary %s",
                       row.vocabulary_id)
        return CardMemory()

    preview = IntervalPreviewDto(**{rating: plan.interval_days for rating, plan in plans.items()})
    if algorithm == "sm2":
        return CardMemory(interval_preview=preview)
    recall = plans["again"].predicted_r  # Recall before the rating, so the same for all four plans.
    if state is None or recall is None:
        return CardMemory(memory_level="not_reviewed", interval_preview=preview)
    forgotten = _just_forgotten(card.stability, card.interval_days, card.repetition_count)
    return _reviewed_memory(state, recall, forgotten, preview)


def rated_card_memory(plan: ReviewPlan) -> CardMemory:
    """Describe the card right after ``plan`` was applied, when recall is 1 by definition."""
    if plan.stability is None or plan.difficulty is None:
        return CardMemory()
    forgotten = _just_forgotten(plan.stability, plan.interval_days, plan.repetition_count)
    return _reviewed_memory(MemoryState(plan.stability, plan.difficulty), 1.0, forgotten)


def elapsed_days(last_reviewed_at: datetime, now: datetime) -> int:
    """Count calendar days since the last review; 0 if the server clock moved backwards (G3)."""
    return fsrs_core.elapsed_calendar_days(last_reviewed_at, now) if now > last_reviewed_at else 0


def forgetting_curve(state: MemoryState, interval_days: int, elapsed: int) -> list[MemoryCurvePointDto]:
    return [
        MemoryCurvePointDto(day=day, retrievability=round_recall(fsrs_core.retrievability(day, state.stability)))
        for day in curve_days(min(MAX_CURVE_DAYS, max(MIN_CURVE_DAYS, 2 * interval_days, elapsed + 7)),
                              MAX_CURVE_POINTS)
    ]


def curve_days(length: int, max_points: int) -> list[int]:
    """Spread at most ``max_points`` strictly increasing days over 0..length, a length of at least 1."""
    count = min(max_points, length + 1)
    # Integer math keeps the days identical on every platform.
    return [(2 * i * length + count - 1) // (2 * (count - 1)) for i in range(count)]


def round_recall(recall: float) -> float:
    return round(recall, 4)


def review_history(logs: Sequence[ReviewLog]) -> list[ReviewHistoryItemDto]:
    return [
        ReviewHistoryItemDto(
            reviewed_at=log.reviewed_at, rating=_RATINGS[log.rating - 1], elapsed_days=log.elapsed_days,
            predicted_retrievability=None if log.predicted_r is None else round_recall(log.predicted_r),
            interval_days=log.interval_after,
        )
        for log in logs
    ]


def _reading_time(last_reviewed_at: datetime | None, now: datetime) -> datetime:
    # Naive values are left for plan_review to reject; comparing them here would raise TypeError.
    if last_reviewed_at is None or last_reviewed_at.utcoffset() is None:
        return now
    return max(now, last_reviewed_at)


def _reviewed_memory(
    state: MemoryState, recall: float, forgotten: bool, preview: IntervalPreviewDto | None = None,
) -> CardMemory:
    memory = MemoryStateDto(
        stability=round(state.stability, 2), difficulty=round(state.difficulty, 2),
        retrievability=round_recall(recall),
    )
    level = _memory_level(memory.retrievability, forgotten)
    return CardMemory(state=state, memory=memory, memory_level=level, interval_preview=preview)


def _just_forgotten(stability: float | None, interval_days: int, repetition_count: int) -> bool:
    """Tell whether the last rating of a reviewed card was "again" (H2)."""
    if stability is None:
        # SM-2 stores the same count for "again" and "hard"; the next FSRS rating settles it.
        return repetition_count == 0
    return interval_days == 0  # Under FSRS only "again" keeps the card due today (F4).


def _memory_level(shown_recall: float, forgotten: bool) -> MemoryLevel:
    """Grade a reviewed card by the rounded recall the client sees (H1)."""
    # Recall is back to 1 right after a lapse, so it cannot reveal a forgotten card by itself.
    if forgotten:
        return "forgetting"
    if shown_recall >= STRONG_RECALL:
        return "strong"
    return "fair" if shown_recall >= FAIR_RECALL else "forgetting"
