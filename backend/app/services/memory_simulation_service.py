"""Replay a made-up review sequence with FSRS-6 and SM-2 side by side (contract 7.7).

Pure: no clock, settings, database or user data. Values are not rounded here.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import pairwise

from app.schemas.vocabulary import SrsRating
from app.services import fsrs_core
from app.services.flashcard_memory import curve_days
from app.services.fsrs_core import Rating
from app.services.spaced_repetition_service import SrsStateError, calculate_review

MAX_SEGMENT_POINTS = 31
MIN_LAST_SEGMENT_DAYS, MAX_LAST_SEGMENT_DAYS = 14, 365
# SM-2 needs dates. A fixed noon in Vietnam makes equal requests give equal results.
_SM2_START = datetime(2026, 1, 1, 5, tzinfo=timezone.utc)
_NEW_CARD_EASE = Decimal("2.5")


@dataclass(frozen=True, slots=True)
class RatedDay:
    day: int  # Days since the first review.
    rating: SrsRating


@dataclass(frozen=True, slots=True)
class FsrsStep:
    day: int
    rating: SrsRating
    predicted_r: float | None  # None for the first review.
    stability: float
    difficulty: float
    interval_days: int


@dataclass(frozen=True, slots=True)
class Sm2Step:
    """Ease and interval are None together once the schedule left the range of dates."""

    day: int
    rating: SrsRating
    ease_factor: Decimal | None
    interval_days: int | None


@dataclass(frozen=True, slots=True)
class CurveSegment:
    start_day: int
    end_day: int
    points: tuple[tuple[int, float], ...]  # (day, recall)


@dataclass(frozen=True, slots=True)
class Simulation:
    fsrs: tuple[FsrsStep, ...]
    segments: tuple[CurveSegment, ...]
    sm2: tuple[Sm2Step, ...]


def simulate(reviews: Sequence[RatedDay], target_retention: float) -> Simulation:
    """Rate a new card on the given days; needs at least one review, and days that never decrease."""
    fsrs = _replay_fsrs(reviews, target_retention)
    return Simulation(fsrs=fsrs, segments=_segments(fsrs), sm2=_replay_sm2(reviews))


def _replay_fsrs(reviews: Sequence[RatedDay], target_retention: float) -> tuple[FsrsStep, ...]:
    steps = []
    state, previous_day = None, reviews[0].day
    for item in reviews:
        outcome = fsrs_core.review(
            state, item.day - previous_day, Rating[item.rating.upper()], target_retention=target_retention,
        )
        state, previous_day = outcome.state, item.day
        steps.append(FsrsStep(
            day=item.day, rating=item.rating, predicted_r=outcome.predicted_retrievability,
            stability=state.stability, difficulty=state.difficulty, interval_days=outcome.interval_days,
        ))
    return tuple(steps)


def _segments(steps: tuple[FsrsStep, ...]) -> tuple[CurveSegment, ...]:
    # A pair on different days starts at the last review of its first day.
    segments = [_segment(step, after.day) for step, after in pairwise(steps) if after.day > step.day]
    last = steps[-1]
    length = min(MAX_LAST_SEGMENT_DAYS, max(MIN_LAST_SEGMENT_DAYS, 2 * last.interval_days))
    return (*segments, _segment(last, last.day + length))


def _segment(step: FsrsStep, end_day: int) -> CurveSegment:
    return CurveSegment(step.day, end_day, tuple(
        (step.day + days, fsrs_core.retrievability(days, step.stability))
        for days in curve_days(end_day - step.day, MAX_SEGMENT_POINTS)
    ))


def _replay_sm2(reviews: Sequence[RatedDay]) -> tuple[Sm2Step, ...]:
    steps: list[Sm2Step] = []
    count, interval, ease, last_reviewed_at = 0, 0, _NEW_CARD_EASE, None
    for index, item in enumerate(reviews):
        try:
            schedule = calculate_review(
                repetition_count=count, interval_days=interval, ease_factor=ease, rating=item.rating,
                reviewed_at=_SM2_START + timedelta(days=item.day), last_reviewed_at=last_reviewed_at,
            )
        except SrsStateError:
            # SM-2 has no longest interval, so a run of "easy" passes year 9999. Every later
            # review would start from this missing schedule, so the rest is missing too.
            steps += [Sm2Step(rest.day, rest.rating, None, None) for rest in reviews[index:]]
            break
        count, interval, ease = schedule.repetition_count, schedule.interval_days, schedule.ease_factor
        last_reviewed_at = schedule.last_reviewed_at
        steps.append(Sm2Step(item.day, item.rating, ease, interval))
    return tuple(steps)
