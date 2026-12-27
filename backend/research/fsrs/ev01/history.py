"""From one user's raw rows to a clean dataset (analysis plan B2 and B3)."""
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from research.fsrs.dataset import (
    PAD_RATING,
    BoolArray,
    IntArray,
    ReviewDataset,
    all_train,
    split_by_time,
)

COLUMNS = ("card_id", "day_offset", "rating", "elapsed_days")
FIRST_REVIEW = -1  # the value of elapsed_days for a new or reset card


@dataclass(frozen=True, eq=False)
class RawRows:
    """One value per review, in the order the user made them."""

    card: IntArray
    day: IntArray
    rating: IntArray
    elapsed_days: IntArray


@dataclass(frozen=True, eq=False)
class History:
    """Clean reviews, card after card. ``order`` ranks them by time over all cards."""

    card: IntArray  # 0, 1, 2, ... in ascending order
    day: IntArray
    rating: IntArray
    order: IntArray


@dataclass(frozen=True)
class FilterCounts:
    raw_cards: int
    raw_reviews: int
    compared_days: int
    different_days: int
    cards_without_start: int
    reviews_without_start: int
    resets: int
    invalid_ratings: int
    reviews_after_invalid_start: int
    clean_cards: int
    clean_reviews: int
    kept_cards: int  # after the cap on very long histories
    kept_reviews: int

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True, eq=False)
class UserData:
    """``order`` has the dataset's shape: the rank in time of every review, -1 on padding."""

    dataset: ReviewDataset
    order: IntArray


def read_rows(path: Path) -> RawRows:
    from pyarrow import parquet  # The model and its tests do not need pyarrow.

    # ParquetFile, not read_table: the folder is called user_id=..., which read_table would
    # turn into an extra column.
    file: Any = parquet.ParquetFile(path)
    missing = set(COLUMNS) - set(file.schema_arrow.names)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    table = file.read(columns=list(COLUMNS))
    if any(table.column(name).null_count for name in COLUMNS):
        raise ValueError("the reviews contain empty values")
    card, day, rating, elapsed = (table.column(name).to_numpy().astype(np.int64) for name in COLUMNS)
    return RawRows(card, day, rating, elapsed)


def clean(rows: RawRows, rng: np.random.Generator, *, max_reviews: int) -> tuple[History, FilterCounts]:
    """Apply the filters of plan B2 in their written order and count what each one removes."""
    size = rows.card.size
    if size == 0:
        raise ValueError("the user has no reviews")
    if (np.diff(rows.day) < 0).any():
        raise ValueError("the reviews are not in chronological order")
    by_card = np.argsort(rows.card, kind="stable")  # stable: keeps the order within a card
    raw_card, day = rows.card[by_card], rows.day[by_card]
    rating, elapsed = rows.rating[by_card], rows.elapsed_days[by_card]

    new_card = np.ones(size, dtype=np.bool_)
    new_card[1:] = raw_card[1:] != raw_card[:-1]
    compared = ~new_card & (elapsed != FIRST_REVIEW)
    different = compared & (np.diff(day, prepend=0) != elapsed)

    has_start = _spread(elapsed == FIRST_REVIEW, new_card)
    begins = new_card | (elapsed == FIRST_REVIEW)  # a reset starts a new card
    valid_rating = (rating >= 1) & (rating <= 4)
    valid_start = _spread(valid_rating, begins)
    keep = has_start & valid_rating & valid_start

    card = np.cumsum(begins)[keep]
    clean_cards, clean_reviews = _count(card), int(keep.sum())
    chosen = _cap(card, rng, max_reviews)
    order = np.empty(clean_reviews, dtype=np.int64)
    order[np.argsort(by_card[keep], kind="stable")] = np.arange(clean_reviews)
    history = History(
        card=np.unique(card[chosen], return_inverse=True)[1].astype(np.int64),
        day=day[keep][chosen], rating=rating[keep][chosen], order=order[chosen],
    )
    return history, FilterCounts(
        raw_cards=int(new_card.sum()), raw_reviews=size,
        compared_days=int(compared.sum()), different_days=int(different.sum()),
        cards_without_start=int((new_card & ~has_start).sum()), reviews_without_start=int((~has_start).sum()),
        resets=int((begins & ~new_card & has_start).sum()),
        invalid_ratings=int((has_start & ~valid_rating).sum()),
        reviews_after_invalid_start=int((has_start & valid_rating & ~valid_start).sum()),
        clean_cards=clean_cards, clean_reviews=clean_reviews,
        kept_cards=_count(history.card), kept_reviews=history.card.size,
    )


def to_user_data(history: History) -> UserData:
    """Pad the cards into arrays and split them by day: 80% to learn from, the rest to test."""
    starts = np.flatnonzero(np.diff(history.card, prepend=-1))
    lengths = np.diff(starts, append=history.card.size)
    position = np.arange(history.card.size) - starts[history.card]
    shape = (starts.size, int(lengths.max()))

    def padded(values: IntArray, fill: int) -> IntArray:
        array = np.full(shape, fill, dtype=np.int64)
        array[history.card, position] = values
        return array

    elapsed = np.diff(history.day, prepend=0)
    elapsed[starts] = 0
    valid: BoolArray = np.arange(shape[1]) < lengths[:, None]
    dataset = all_train(padded(elapsed, 0), padded(history.rating, PAD_RATING), valid)
    return UserData(split_by_time(dataset, padded(history.day, 0)), padded(history.order, -1))


def first_scored(data: UserData, count: int, *, latest: bool = False) -> ReviewDataset | None:
    """Return the dataset with only the first (or latest) ``count`` scored training reviews.

    The test reviews stay the same. None when the user has fewer scored training reviews.
    """
    ranks = np.sort(data.order[data.dataset.scored_train])
    if ranks.size < count:
        return None
    chosen = data.order >= ranks[-count] if latest else data.order <= ranks[count - 1]
    return replace(data.dataset, train=data.dataset.train & chosen)


def save_history(history: History, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, card=history.card, day=history.day, rating=history.rating, order=history.order)


def load_history(path: Path) -> History:
    with np.load(path, allow_pickle=False) as file:
        return History(card=file["card"], day=file["day"], rating=file["rating"], order=file["order"])


def _spread(values: BoolArray, begins: BoolArray) -> BoolArray:
    """Give every row the value found on the first row of its run."""
    return values[np.flatnonzero(begins)][np.cumsum(begins) - 1]


def _count(card: IntArray) -> int:
    return int(np.unique(card).size)


def _cap(card: IntArray, rng: np.random.Generator, max_reviews: int) -> BoolArray:
    """Pick whole cards in random order while their reviews fit under the cap."""
    if card.size <= max_reviews:
        return np.ones(card.size, dtype=np.bool_)
    _, index, lengths = np.unique(card, return_inverse=True, return_counts=True)
    drawn = rng.permutation(lengths.size)
    fits = np.zeros(lengths.size, dtype=np.bool_)
    fits[drawn[np.cumsum(lengths[drawn]) <= max_reviews]] = True
    return fits[index]
