"""FSRS-6 for many cards at once (API contract 9.4.3).

``app/services/fsrs_core.py`` is the reference; tests keep the two equal. Loops run over the
position of a review in its card, never over cards.
"""
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from app.services.fsrs_core import (
    DEFAULT_PARAMETERS,
    MAX_DIFFICULTY,
    MAX_STABILITY,
    MIN_DIFFICULTY,
    MIN_STABILITY,
)
from research.fsrs.dataset import BoolArray, IntArray, ReviewDataset, length_groups

FloatArray = NDArray[np.float64]
Parameters = Sequence[float] | FloatArray

AGAIN = 1


class BatchModel:
    """The FSRS-6 formulas for one parameter set, or for several at once.

    Parameters of shape ``(21,)`` give results of shape ``(cards,)``; ``(sets, 21)`` gives
    ``(sets, cards)``. The last axis of every table is ``rating - 1``.
    Powers are written ``exp(y * log(x))``: the same value, at half the time of ``x ** y`` here.
    """

    def __init__(self, params: Parameters) -> None:
        values = np.array(params, dtype=np.float64)
        if (
            values.ndim not in (1, 2) or values.shape[-1] != len(DEFAULT_PARAMETERS)
            or not np.isfinite(values).all() or (values[..., 20] <= 0).any()
        ):
            raise ValueError(f"params must be {len(DEFAULT_PARAMETERS)} finite numbers with a positive decay")
        # w[i] keeps a trailing axis of length 1, which broadcasts over grades and over cards.
        w = np.moveaxis(values, -1, 0)[..., None]
        grades = np.arange(4)
        initial_difficulty = w[4] - np.exp(w[5] * grades) + 1
        self._w = w
        self._decay = -w[20]
        self._factor = 0.9 ** (1 / self._decay) - 1
        self._first_stability = np.clip(values[..., :4], MIN_STABILITY, MAX_STABILITY)
        self._first_difficulty = np.clip(initial_difficulty, MIN_DIFFICULTY, MAX_DIFFICULTY)
        # Mean reversion uses D0(4) before clamping.
        self._difficulty_pull = w[7] * initial_difficulty[..., 3:]
        self._difficulty_step = -w[6] * (grades - 2)
        self._same_day_growth = np.exp(w[17] * (grades - 2 + w[18]))
        self._same_day_floor = np.array([0.0, 1.0, 1.0, 1.0])
        self._recall_gain = np.exp(w[8]) * np.concatenate(
            [np.ones_like(w[15]), w[15], np.ones_like(w[15]), w[16]], axis=-1
        )
        self._forget_divisor = np.exp(w[17] * w[18])

    def first(self, rating: IntArray) -> tuple[FloatArray, FloatArray]:
        """Return S and D after the first review."""
        return self._first_stability[..., rating - 1], self._first_difficulty[..., rating - 1]

    def recall(self, elapsed_days: IntArray, stability: FloatArray) -> FloatArray:
        """Return R, the probability of remembering, just before a review."""
        return np.exp(self._decay * np.log(1 + self._factor * elapsed_days / stability))

    def after(
        self, stability: FloatArray, difficulty: FloatArray, recall: FloatArray,
        elapsed_days: IntArray, rating: IntArray,
    ) -> tuple[FloatArray, FloatArray]:
        """Return S and D after any later review. The new S uses the difficulty from before it."""
        w, grade, log_s = self._w, rating - 1, np.log(stability)
        same_day = stability * np.maximum(
            self._same_day_growth[..., grade] * np.exp(-w[19] * log_s), self._same_day_floor[grade]
        )
        forgotten = np.minimum(
            w[11] * np.exp((1 - recall) * w[14] - w[12] * np.log(difficulty))
            * (np.exp(w[13] * np.log(stability + 1)) - 1),
            stability / self._forget_divisor,
        )
        remembered = stability * (
            1 + self._recall_gain[..., grade] * (11 - difficulty) * np.exp(-w[9] * log_s)
            * (np.exp((1 - recall) * w[10]) - 1)
        )
        new_stability = np.where(
            elapsed_days == 0, same_day, np.where(rating == AGAIN, forgotten, remembered)
        )
        damped = difficulty + (10 - difficulty) * self._difficulty_step[..., grade] / 9
        new_difficulty = self._difficulty_pull + (1 - w[7]) * damped
        return (
            np.clip(new_stability, MIN_STABILITY, MAX_STABILITY),
            np.clip(new_difficulty, MIN_DIFFICULTY, MAX_DIFFICULTY),
        )


@dataclass(frozen=True, eq=False)
class MemoryTrace:
    """State around every review, in the dataset's shape. NaN on padding.

    The three "before" arrays are also NaN for the first review, which has no earlier state.
    """

    stability_before: FloatArray
    difficulty_before: FloatArray
    recall_before: FloatArray
    stability_after: FloatArray
    difficulty_after: FloatArray


def trace(dataset: ReviewDataset, params: Parameters) -> MemoryTrace:
    """Compute S, D and R around every review of every card."""
    model, valid = BatchModel(params), dataset.valid
    recall, stability, difficulty = (np.full(valid.shape, np.nan) for _ in range(3))
    for position in range(valid.shape[1]):
        days, rating = dataset.elapsed_days[:, position], dataset.rating[:, position]
        if position == 0:
            s, d = model.first(rating)
        else:
            s, d = stability[:, position - 1], difficulty[:, position - 1]
            recall[:, position] = r = model.recall(days, s)
            s, d = model.after(s, d, r, days, rating)
        stability[:, position], difficulty[:, position] = s, d
    for array in (recall, stability, difficulty):
        array[~valid] = np.nan
    return MemoryTrace(
        stability_before=_previous(stability, valid), difficulty_before=_previous(difficulty, valid),
        recall_before=recall, stability_after=stability, difficulty_after=difficulty,
    )


@dataclass(frozen=True, eq=False)
class _Group:
    """Cards of similar length. Arrays are (review position, card), one contiguous row per step."""

    elapsed_days: IntArray
    rating: IntArray
    # Per position: the cards whose R is wanted there, and where it goes in the output.
    wanted: list[tuple[IntArray, IntArray]]


class Predictor:
    """Predict R for a fixed set of reviews, again and again with different parameters.

    Everything that does not depend on the parameters is prepared once. A card is only computed
    up to its last wanted review, so nothing that happens later can influence the result.
    """

    def __init__(self, dataset: ReviewDataset, wanted: BoolArray, *, group_by_length: bool = True) -> None:
        if wanted.shape != dataset.valid.shape:
            raise ValueError("wanted must have the same shape as the dataset")
        if (wanted & ~dataset.valid).any() or wanted[:, :1].any():
            raise ValueError("wanted must not contain padding or a card's first review")
        self.size = int(wanted.sum())
        self.recalled: BoolArray = dataset.recalled[wanted]
        order = np.full(wanted.shape, -1, dtype=np.int64)
        order[wanted] = np.arange(self.size)
        used = np.where(wanted, np.arange(1, wanted.shape[1] + 1), 0).max(axis=1, initial=0)
        rows_by_group = length_groups(used) if group_by_length else [np.flatnonzero(used)]
        self._groups = [
            _Group(
                elapsed_days=_steps(dataset.elapsed_days, rows, used),
                rating=_steps(dataset.rating, rows, used),
                wanted=[(np.flatnonzero(step >= 0), step[step >= 0]) for step in _steps(order, rows, used)],
            )
            for rows in rows_by_group if rows.size
        ]

    def predict(self, params: Parameters) -> FloatArray:
        """Return R per wanted review, card by card. Grouping does not change the values.

        Several parameter sets give one row each.
        """
        model = BatchModel(params)
        output = np.empty((*np.shape(params)[:-1], self.size))
        for group in self._groups:
            s, d = model.first(group.rating[0])
            last = len(group.rating) - 1
            for position in range(1, last + 1):
                days, rating = group.elapsed_days[position], group.rating[position]
                r = model.recall(days, s)
                cards, targets = group.wanted[position]
                output[..., targets] = r[..., cards]
                if position < last:
                    s, d = model.after(s, d, r, days, rating)
        return output


def _steps(array: NDArray, rows: IntArray, used: IntArray) -> NDArray:
    return np.ascontiguousarray(array[rows, : used[rows].max()].T)


def _previous(after: FloatArray, valid: BoolArray) -> FloatArray:
    before = np.full_like(after, np.nan)
    before[:, 1:] = after[:, :-1]
    before[~valid] = np.nan
    return before
