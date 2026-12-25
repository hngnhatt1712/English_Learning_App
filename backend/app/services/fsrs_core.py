"""Pure FSRS-6 scheduling math (API contract 9.4.2-9.4.6).

No clock, randomness, I/O, database or HTTP knowledge: callers pass every input
and turn ``ValueError`` into their own error type.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import IntEnum
from math import exp, isfinite
from zoneinfo import ZoneInfo

DEFAULT_PARAMETERS: tuple[float, ...] = (
    0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001,
    1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629, 1.6483, 0.6014,
    1.8729, 0.5425, 0.0912, 0.0658, 0.1542,
)
PARAMS_VERSION = "fsrs6-default"
DEFAULT_TARGET_RETENTION = 0.9
DEFAULT_MAX_INTERVAL_DAYS = 365
MIN_STABILITY, MAX_STABILITY = 0.001, 36500.0
MIN_DIFFICULTY, MAX_DIFFICULTY = 1.0, 10.0
MIN_SM2_EASE = 1.3

# Same zone as streak_service.APP_TIMEZONE; importing that module would pull in
# the ORM models, so a test keeps the two values equal instead.
_LOCAL_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


class Rating(IntEnum):
    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True, slots=True)
class MemoryState:
    """Stability in days and difficulty from 1 to 10; always within the valid domain."""

    stability: float
    difficulty: float

    def __post_init__(self) -> None:
        _check_range("stability", self.stability, MIN_STABILITY, MAX_STABILITY)
        _check_range("difficulty", self.difficulty, MIN_DIFFICULTY, MAX_DIFFICULTY)


@dataclass(frozen=True, slots=True)
class ReviewOutcome:
    state: MemoryState
    predicted_retrievability: float | None  # None for the first review
    interval_days: int  # 0 for AGAIN: the card stays due today (decision F4)


def initial_state(rating: Rating, *, params: Sequence[float] = DEFAULT_PARAMETERS) -> MemoryState:
    """Return the memory state after the very first review."""
    w = _check_params(params)
    rating = _check_rating(rating)
    return _clamped_state(w[rating - 1], _initial_difficulty(rating, w))


def retrievability(
    elapsed_days: int, stability: float, *, params: Sequence[float] = DEFAULT_PARAMETERS,
) -> float:
    """Return the probability of recall after ``elapsed_days`` calendar days."""
    w = _check_params(params)
    _check_days("elapsed_days", elapsed_days, minimum=0)
    _check_range("stability", stability, MIN_STABILITY, MAX_STABILITY)
    decay, factor = _forgetting_curve(w)
    return (1 + factor * elapsed_days / stability) ** decay


def interval_for_stability(
    stability: float, *, target_retention: float = DEFAULT_TARGET_RETENTION,
    params: Sequence[float] = DEFAULT_PARAMETERS, max_interval_days: int = DEFAULT_MAX_INTERVAL_DAYS,
) -> int:
    """Return the plain FSRS interval, at least one day, whatever the rating was."""
    w = _check_params(params)
    _check_range("stability", stability, MIN_STABILITY, MAX_STABILITY)
    _check_schedule_options(target_retention, max_interval_days)
    decay, factor = _forgetting_curve(w)
    days = stability / factor * (target_retention ** (1 / decay) - 1)
    # round() is half-to-even on purpose, matching py-fsrs. ROUND_HALF_UP is SM-2 only.
    return min(max(round(days), 1), max_interval_days)


def next_state(
    state: MemoryState, elapsed_days: int, rating: Rating, *,
    params: Sequence[float] = DEFAULT_PARAMETERS,
) -> MemoryState:
    """Return the memory state after any review except the first one."""
    w = _check_params(params)
    rating = _check_rating(rating)
    _check_days("elapsed_days", elapsed_days, minimum=0)
    # Both updates read the difficulty from before this review.
    if elapsed_days == 0:
        stability = _same_day_stability(state, rating, w)
    else:
        recall = retrievability(elapsed_days, state.stability, params=w)
        if rating == Rating.AGAIN:
            stability = _forget_stability(state, recall, w)
        else:
            stability = _recall_stability(state, recall, rating, w)
    return _clamped_state(stability, _next_difficulty(state.difficulty, rating, w))


def review(
    state: MemoryState | None, elapsed_days: int, rating: Rating, *,
    target_retention: float = DEFAULT_TARGET_RETENTION, params: Sequence[float] = DEFAULT_PARAMETERS,
    max_interval_days: int = DEFAULT_MAX_INTERVAL_DAYS,
) -> ReviewOutcome:
    """Apply one rating. ``state=None`` means first review and requires ``elapsed_days=0``."""
    rating = _check_rating(rating)
    _check_days("elapsed_days", elapsed_days, minimum=0)
    if state is None:
        if elapsed_days != 0:
            raise ValueError("elapsed_days must be 0 for the first review")
        predicted = None
        updated = initial_state(rating, params=params)
    else:
        predicted = retrievability(elapsed_days, state.stability, params=params)
        updated = next_state(state, elapsed_days, rating, params=params)
    interval = interval_for_stability(
        updated.stability, target_retention=target_retention, params=params,
        max_interval_days=max_interval_days,
    )
    if rating == Rating.AGAIN:
        interval = 0
    return ReviewOutcome(state=updated, predicted_retrievability=predicted, interval_days=interval)


def preview_intervals(
    state: MemoryState | None, elapsed_days: int, *,
    target_retention: float = DEFAULT_TARGET_RETENTION, params: Sequence[float] = DEFAULT_PARAMETERS,
    max_interval_days: int = DEFAULT_MAX_INTERVAL_DAYS,
) -> dict[Rating, int]:
    """Return the interval each rating would give, computed by ``review`` itself."""
    return {
        rating: review(
            state, elapsed_days, rating, target_retention=target_retention,
            params=params, max_interval_days=max_interval_days,
        ).interval_days
        for rating in Rating
    }


def state_from_sm2(
    ease_factor: Decimal | float, interval_days: int, *,
    params: Sequence[float] = DEFAULT_PARAMETERS,
) -> MemoryState:
    """Convert an already reviewed SM-2 card, assuming 90% recall at its due date.

    Follows ``memory_state_from_sm2`` for FSRS-6 in fsrs-rs. Interval 0 has its own
    branch because the formula would give a meaningless minimum stability.
    """
    w = _check_params(params)
    ease = _check_ease(ease_factor)
    _check_days("interval_days", interval_days, minimum=0)
    if interval_days == 0:
        return initial_state(Rating.AGAIN, params=w)
    stability = _clamp(float(interval_days), MIN_STABILITY, MAX_STABILITY)
    growth = exp(w[8]) * stability ** -w[9] * (exp(0.1 * w[10]) - 1)
    return _clamped_state(stability, 11 - (ease - 1) / growth)


def elapsed_calendar_days(previous: datetime, current: datetime) -> int:
    """Count Vietnam calendar days between two aware instants, not 24-hour blocks."""
    if previous.utcoffset() is None or current.utcoffset() is None:
        raise ValueError("previous and current must be timezone-aware")
    if current.astimezone(timezone.utc) < previous.astimezone(timezone.utc):
        raise ValueError("current must not be earlier than previous")
    return (current.astimezone(_LOCAL_ZONE).date() - previous.astimezone(_LOCAL_ZONE).date()).days


def _forgetting_curve(w: Sequence[float]) -> tuple[float, float]:
    decay = -w[20]
    return decay, 0.9 ** (1 / decay) - 1


def _initial_difficulty(rating: Rating, w: Sequence[float]) -> float:
    """Return D0 unclamped, as mean reversion needs it."""
    return w[4] - exp(w[5] * (rating - 1)) + 1


def _next_difficulty(difficulty: float, rating: Rating, w: Sequence[float]) -> float:
    delta = -w[6] * (rating - 3)
    damped = difficulty + (10 - difficulty) * delta / 9
    return w[7] * _initial_difficulty(Rating.EASY, w) + (1 - w[7]) * damped


def _same_day_stability(state: MemoryState, rating: Rating, w: Sequence[float]) -> float:
    increase = exp(w[17] * (rating - 3 + w[18])) * state.stability ** -w[19]
    if rating != Rating.AGAIN:
        increase = max(increase, 1.0)
    return state.stability * increase


def _forget_stability(state: MemoryState, recall: float, w: Sequence[float]) -> float:
    long_term = (
        w[11] * state.difficulty ** -w[12] * ((state.stability + 1) ** w[13] - 1)
        * exp((1 - recall) * w[14])
    )
    short_term = state.stability / exp(w[17] * w[18])
    return min(long_term, short_term)


def _recall_stability(state: MemoryState, recall: float, rating: Rating, w: Sequence[float]) -> float:
    hard_penalty = w[15] if rating == Rating.HARD else 1.0
    easy_bonus = w[16] if rating == Rating.EASY else 1.0
    return state.stability * (
        1 + exp(w[8]) * (11 - state.difficulty) * state.stability ** -w[9]
        * (exp((1 - recall) * w[10]) - 1) * hard_penalty * easy_bonus
    )


def _clamp(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def _clamped_state(stability: float, difficulty: float) -> MemoryState:
    return MemoryState(
        stability=_clamp(stability, MIN_STABILITY, MAX_STABILITY),
        difficulty=_clamp(difficulty, MIN_DIFFICULTY, MAX_DIFFICULTY),
    )


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _check_params(params: Sequence[float]) -> Sequence[float]:
    if params is DEFAULT_PARAMETERS:
        return params
    if len(params) != len(DEFAULT_PARAMETERS) or not all(_is_finite_number(value) for value in params):
        raise ValueError(f"params must be {len(DEFAULT_PARAMETERS)} finite numbers")
    if params[20] <= 0:
        raise ValueError("params[20] (decay) must be positive")
    return params


def _check_rating(rating: int) -> Rating:
    if isinstance(rating, bool) or not isinstance(rating, int) or rating not in (1, 2, 3, 4):
        raise ValueError("rating must be 1, 2, 3 or 4")
    return Rating(rating)


def _check_range(name: str, value: float, low: float, high: float) -> None:
    if not _is_finite_number(value) or not low <= value <= high:
        raise ValueError(f"{name} must be a finite number between {low} and {high}")


def _check_days(name: str, value: int, *, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer of at least {minimum}")


def _check_schedule_options(target_retention: float, max_interval_days: int) -> None:
    if not _is_finite_number(target_retention) or not 0 < target_retention < 1:
        raise ValueError("target_retention must be between 0 and 1, exclusive")
    _check_days("max_interval_days", max_interval_days, minimum=1)


def _check_ease(ease_factor: Decimal | float) -> float:
    is_number = isinstance(ease_factor, (Decimal, int, float)) and not isinstance(ease_factor, bool)
    ease = float(ease_factor) if is_number else float("nan")
    if not isfinite(ease) or ease < MIN_SM2_EASE:
        raise ValueError(f"ease_factor must be finite and at least {MIN_SM2_EASE}")
    return ease
