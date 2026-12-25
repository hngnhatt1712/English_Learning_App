"""Review histories as padded arrays, with chronological train and test masks."""
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

IntArray = NDArray[np.int64]
BoolArray = NDArray[np.bool_]

DEFAULT_TRAIN_FRACTION = 0.8
# Padding must be legal input, so the model can run over it without special cases.
PAD_DAYS, PAD_RATING = 0, 3


@dataclass(frozen=True, eq=False)
class ReviewDataset:
    """One learner's reviews. Every array has the shape (cards, longest card).

    ``train`` and ``test`` say on which side of the split a review falls. They may contain
    reviews that are never scored; use ``scored_train`` and ``scored_test`` for the loss.
    """

    elapsed_days: IntArray  # calendar days since the card's previous review, 0 for the first
    rating: IntArray  # 1 Again, 2 Hard, 3 Good, 4 Easy
    valid: BoolArray  # False on padding
    train: BoolArray
    test: BoolArray

    def __post_init__(self) -> None:
        for name in ("elapsed_days", "rating"):
            array = np.asarray(getattr(self, name))
            if array.dtype.kind not in "iu":
                raise ValueError(f"{name} must hold integers, got {array.dtype}")
            _freeze(self, name, array.astype(np.int64))
        for name in ("valid", "train", "test"):
            array = np.asarray(getattr(self, name))
            if array.dtype != np.bool_:
                raise ValueError(f"{name} must hold booleans, got {array.dtype}")
            _freeze(self, name, array.copy())
        self._check()

    def _check(self) -> None:
        shape = self.valid.shape
        if len(shape) != 2 or any(
            array.shape != shape for array in (self.elapsed_days, self.rating, self.train, self.test)
        ):
            raise ValueError("all arrays must share one (cards, reviews) shape")
        _reject((self.rating < 1) | (self.rating > 4), "rating must be 1, 2, 3 or 4")
        _reject(self.elapsed_days < 0, "elapsed_days must not be negative")
        if shape[0] and (shape[1] == 0 or not self.valid[:, 0].all()):
            raise ValueError("a card must have at least one review")
        _reject(self.valid[:, 1:] & ~self.valid[:, :-1], "padding must come after the last review")
        _reject(self.elapsed_days[:, :1] != 0, "elapsed_days must be 0 for the first review")
        _reject((self.train | self.test) & ~self.valid, "train and test must not contain padding")
        _reject(self.train & self.test, "train and test must not overlap")

    @property
    def lengths(self) -> IntArray:
        return self.valid.sum(axis=1)

    @property
    def recalled(self) -> BoolArray:
        """The label: Hard, Good and Easy count as remembered, Again as forgotten."""
        return self.rating > 1

    @property
    def scored(self) -> BoolArray:
        """Reviews that test a prediction: not the first one and at least a day later.

        Same-day reviews still move S and D, but R is always 1 there, so nothing is predicted.
        """
        scored = self.valid & (self.elapsed_days >= 1)
        scored[:, :1] = False
        return scored

    @property
    def scored_train(self) -> BoolArray:
        return self.scored & self.train

    @property
    def scored_test(self) -> BoolArray:
        return self.scored & self.test


def build_dataset(
    cards: Sequence[Sequence[tuple[int, int]]],
    reviewed_at: Sequence[Sequence[float]] | None = None,
    *,
    train_fraction: float = DEFAULT_TRAIN_FRACTION,
) -> ReviewDataset:
    """Build one learner's dataset from cards written as ``[(elapsed_days, rating), ...]``.

    ``reviewed_at`` has the same nesting and holds one number per review, for example a Unix
    timestamp. Without it there is no split: every review is a training review.
    """
    lengths = [len(card) for card in cards]
    for number, card in enumerate(cards):
        if not card:
            raise ValueError(f"card {number} has no reviews")
        for position, review in enumerate(card):
            _check_review(review, f"card {number}, review {position}")
    valid = _prefix_mask(lengths)
    elapsed_days = np.full(valid.shape, PAD_DAYS, dtype=np.int64)
    rating = np.full(valid.shape, PAD_RATING, dtype=np.int64)
    # Boolean assignment fills row by row, which is the order of the flattened cards.
    elapsed_days[valid] = [days for card in cards for days, _ in card]
    rating[valid] = [grade for card in cards for _, grade in card]
    dataset = all_train(elapsed_days, rating, valid)
    if reviewed_at is None:
        return dataset
    if [len(times) for times in reviewed_at] != lengths:
        raise ValueError("reviewed_at must have one value per review")
    flat = np.array([time for times in reviewed_at for time in times])
    if flat.size == 0:
        return dataset
    if flat.dtype.kind not in "iuf":
        raise ValueError("reviewed_at must hold numbers, for example Unix timestamps")
    times = np.zeros(valid.shape, dtype=flat.dtype)
    times[valid] = flat
    return split_by_time(dataset, times, train_fraction=train_fraction)


def all_train(elapsed_days: IntArray, rating: IntArray, valid: BoolArray) -> ReviewDataset:
    """Wrap arrays that are used for training only (or scored as a whole)."""
    return ReviewDataset(elapsed_days, rating, valid, train=valid, test=np.zeros_like(valid))


def split_by_time(
    dataset: ReviewDataset, reviewed_at: NDArray[Any], *, train_fraction: float = DEFAULT_TRAIN_FRACTION,
) -> ReviewDataset:
    """Put the learner's earliest reviews in ``train`` and the rest in ``test``.

    The cut is a moment in time, not a card. Reviews that share the timestamp at the cut all go
    to ``test``, so ``train`` never holds more than ``train_fraction`` of the reviews and never
    holds one as recent as any test review.
    """
    if not 0 < train_fraction < 1:
        raise ValueError("train_fraction must be between 0 and 1, exclusive")
    times = np.asarray(reviewed_at)
    valid = dataset.valid
    if times.shape != valid.shape:
        raise ValueError("reviewed_at must have the same shape as the dataset")
    if times.dtype.kind not in "iuf" or not np.isfinite(times[valid]).all():
        raise ValueError("reviewed_at must hold finite numbers")
    _reject(valid[:, 1:] & (times[:, 1:] < times[:, :-1]), "reviewed_at must not go back in time")
    ordered = np.sort(times[valid])
    if ordered.size == 0:
        return dataset
    # The small term keeps 0.29 * 100 at 29. The cut is always inside: train_fraction < 1.
    cut = ordered[min(int(train_fraction * ordered.size + 1e-9), ordered.size - 1)]
    return replace(dataset, train=valid & (times < cut), test=valid & (times >= cut))


def length_groups(lengths: IntArray) -> list[IntArray]:
    """Group card numbers by length: 1, 2, 3-4, 5-8, 9-16 and so on. Length 0 is left out.

    Within a group the longest card is less than twice the shortest, so padding stays small.
    """
    keys = np.ceil(np.log2(np.maximum(lengths, 1))).astype(np.int64)
    return [np.flatnonzero((keys == key) & (lengths > 0)) for key in np.unique(keys[lengths > 0])]


def _prefix_mask(lengths: Sequence[int]) -> BoolArray:
    longest = max(lengths, default=0)
    return np.arange(longest)[None, :] < np.asarray(lengths, dtype=np.int64)[:, None]


def _check_review(review: tuple[int, int], where: str) -> None:
    if len(review) != 2 or any(
        isinstance(value, bool) or not isinstance(value, (int, np.integer)) for value in review
    ):
        raise ValueError(f"{where}: expected two integers (elapsed_days, rating), got {review!r}")
    days, rating = review
    if days < 0:
        raise ValueError(f"{where}: elapsed_days must not be negative, got {days}")
    if not 1 <= rating <= 4:
        raise ValueError(f"{where}: rating must be 1, 2, 3 or 4, got {rating}")


def _reject(bad: BoolArray, message: str) -> None:
    if bad.any():
        raise ValueError(f"{message} (card {int(np.argwhere(bad)[0][0])})")


def _freeze(dataset: ReviewDataset, name: str, array: NDArray[Any]) -> None:
    array.setflags(write=False)
    object.__setattr__(dataset, name, array)
