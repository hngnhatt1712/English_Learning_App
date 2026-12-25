"""The app's SM-2 for many cards at once, and its conversion to a probability (plan B5).

``calculate_review`` in ``app/services/spaced_repetition_service.py`` is the reference; tests
keep the two equal. SM-2 only gives an interval I. Every variant assumes 90% recall at t = I.
"""
from dataclasses import dataclass
from itertools import product

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize_scalar

from app.services.fsrs_core import DEFAULT_PARAMETERS
from research.fsrs.batch_model import BatchModel, FloatArray
from research.fsrs.dataset import BoolArray, IntArray, ReviewDataset
from research.fsrs.objective import summed_log_loss

MAX_INTERVAL = 36_500  # the app has no cap; without one the numbers would overflow here
START_EASE, MIN_EASE = 250, 130  # ease in hundredths, so every step is exact integer arithmetic
SCALE_RANGE = (0.01, 100.0)

_FORGETTING = BatchModel(DEFAULT_PARAMETERS)


@dataclass(frozen=True)
class Variant:
    curve: str  # "power": the FSRS-6 default curve with S = I; "exp": 0.9 ** (t / I)
    reviews: str  # "all": every review, like the app; "daily": only a card's first review of a day
    scaled: bool  # multiply I by one factor learned from the user's training reviews

    @property
    def name(self) -> str:
        return f"{self.curve}/{self.reviews}/{'scaled' if self.scaled else 'raw'}"


VARIANTS = tuple(
    Variant(curve, reviews, scaled)
    for scaled, reviews, curve in product((False, True), ("all", "daily"), ("power", "exp"))
)
APP_VARIANT = VARIANTS[0]


@dataclass(frozen=True, eq=False)
class Sm2Trace:
    """The SM-2 state after every review, in the dataset's shape. 0 on padding."""

    interval: IntArray
    ease: IntArray  # in hundredths
    capped: BoolArray  # the interval would have been longer than MAX_INTERVAL

    @staticmethod
    def before[Scalar: np.generic](values: NDArray[Scalar]) -> NDArray[Scalar]:
        """Shift by one: what was known before each review. 0 for the first."""
        shifted = np.zeros_like(values)
        shifted[:, 1:] = values[:, :-1]
        return shifted


def trace(dataset: ReviewDataset, *, daily: bool) -> Sm2Trace:
    shape = dataset.valid.shape
    interval, ease = np.zeros(shape, dtype=np.int64), np.zeros(shape, dtype=np.int64)
    capped = np.zeros(shape, dtype=np.bool_)
    now_i = np.zeros(shape[0], dtype=np.int64)
    now_ease = np.full(shape[0], START_EASE, dtype=np.int64)
    count, now_capped = np.zeros_like(now_i), np.zeros(shape[0], dtype=np.bool_)
    for position in range(shape[1]):
        present = dataset.valid[:, position]
        counted = present & (dataset.elapsed_days[:, position] >= 1) if daily and position else present
        cards = np.flatnonzero(counted)
        new_i, count[cards], now_ease[cards] = _step(
            now_i[cards], count[cards], now_ease[cards], dataset.rating[cards, position]
        )
        now_capped[cards] = new_i > MAX_INTERVAL
        now_i[cards] = np.minimum(new_i, MAX_INTERVAL)
        interval[present, position], ease[present, position] = now_i[present], now_ease[present]
        capped[present, position] = now_capped[present]
    return Sm2Trace(interval, ease, capped)


def _step(
    interval: IntArray, count: IntArray, ease: IntArray, rating: IntArray,
) -> tuple[IntArray, IntArray, IntArray]:
    """One review. Adding half the divisor before ``//`` is ROUND_HALF_UP for positive numbers."""
    again, hard, easy = rating == 1, rating == 2, rating == 4
    grown = np.where(easy, (interval * ease * 13 + 500) // 1000, (interval * ease + 50) // 100)
    passed = np.where(count == 0, 1, np.where(count == 1, 6, grown))
    new_interval = np.where(
        again, 1, np.where(hard, np.maximum(1, (interval * 12 + 5) // 10), passed)
    )
    new_count = np.where(again, 0, np.where(hard, count, count + 1))
    new_ease = np.maximum(MIN_EASE, ease + 15 * easy - 15 * hard - 20 * again)
    return new_interval, new_count, new_ease


def recall(curve: str, elapsed_days: IntArray, interval: IntArray, scale: float = 1.0) -> FloatArray:
    """Return the probability of remembering ``elapsed_days`` after a review that gave ``interval``."""
    due = interval.astype(np.float64) * scale
    if curve == "exp":
        return np.exp(np.log(0.9) * elapsed_days / due)
    if curve == "power":
        return _FORGETTING.recall(elapsed_days, due)
    raise ValueError(f"unknown forgetting curve: {curve}")


def fit_scale(curve: str, elapsed_days: IntArray, interval: IntArray, recalled: BoolArray) -> float:
    """Return the factor in SCALE_RANGE with the lowest log loss: a grid first, then a refinement."""
    def loss(log_scale: float) -> float:
        return float(summed_log_loss(recall(curve, elapsed_days, interval, np.exp(log_scale)), recalled))

    grid = np.linspace(np.log(SCALE_RANGE[0]), np.log(SCALE_RANGE[1]), 47)
    losses = [loss(value) for value in grid]
    best = int(np.argmin(losses))
    bounds = grid[max(best - 1, 0)], grid[min(best + 1, grid.size - 1)]
    refined = minimize_scalar(loss, bounds=bounds, method="bounded", options={"xatol": 1e-6})
    chosen = float(refined.x) if refined.fun < losses[best] else float(grid[best])
    return float(np.exp(chosen))


@dataclass(frozen=True, eq=False)
class Sm2Prediction:
    recall: FloatArray  # one value per scored test review, in the order of dataset[scored_test]
    scale: float
    capped: int  # scored test reviews whose interval was capped


def predict_all(dataset: ReviewDataset) -> dict[str, Sm2Prediction]:
    """Predict the test reviews with all eight variants. Only training labels shape the factor."""
    learn, test = dataset.scored_train, dataset.scored_test
    results = {}
    for reviews in ("all", "daily"):
        states = trace(dataset, daily=reviews == "daily")
        interval, capped = states.before(states.interval), states.before(states.capped)
        for variant in VARIANTS:
            if variant.reviews != reviews:
                continue
            scale = fit_scale(
                variant.curve, dataset.elapsed_days[learn], interval[learn], dataset.recalled[learn]
            ) if variant.scaled else 1.0
            results[variant.name] = Sm2Prediction(
                recall(variant.curve, dataset.elapsed_days[test], interval[test], scale), scale,
                int(capped[test].sum()),
            )
    return {variant.name: results[variant.name] for variant in VARIANTS}
