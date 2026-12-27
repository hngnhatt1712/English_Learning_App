"""Input format: padding, masks, chronological split, length groups and rejected data."""
import dataclasses

import numpy as np
import pytest

from research.fsrs.dataset import (
    ReviewDataset,
    all_train,
    build_dataset,
    length_groups,
    split_by_time,
)

CARDS = [[(0, 3), (2, 3), (11, 1), (0, 3), (2, 3)], [(0, 1), (0, 3), (1, 3)], [(0, 3)]]


def test_padding_and_masks():
    data = build_dataset(CARDS)
    assert data.lengths.tolist() == [5, 3, 1]
    assert data.elapsed_days.tolist() == [[0, 2, 11, 0, 2], [0, 0, 1, 0, 0], [0, 0, 0, 0, 0]]
    assert data.scored.tolist() == [
        [False, True, True, False, True], [False, False, True, False, False], [False] * 5,
    ]
    assert data.recalled[0].tolist() == [True, True, False, True, True]
    assert (data.train == data.valid).all() and not data.test.any()


def test_hard_counts_as_remembered():
    assert build_dataset([[(0, 1), (1, 2), (1, 1), (1, 4)]]).recalled.tolist() == [[False, True, False, True]]


def test_split_is_chronological_across_cards():
    # Card 0 was studied early and card 1 late. A split by card or by position would differ.
    cards = [[(0, 3)] + [(1, 3)] * 5, [(0, 3)] + [(1, 3)] * 3]
    data = build_dataset(cards, [[0, 1, 2, 3, 4, 90], [5, 6, 7, 80]])
    assert data.train.sum() == 8
    assert data.test.tolist() == [[False] * 5 + [True], [False] * 3 + [True] + [False] * 2]


def test_every_training_review_is_older_than_every_test_review():
    rng = np.random.default_rng(5)
    for _ in range(50):
        lengths = rng.integers(1, 12, size=20)
        # Few distinct moments, so ties are common.
        times = [np.sort(rng.integers(0, 15, size=length)).tolist() for length in lengths]
        data = build_dataset([[(0, 3)] + [(1, 3)] * (length - 1) for length in lengths], times)
        when = np.zeros(data.valid.shape)
        when[data.valid] = [moment for card in times for moment in card]
        assert data.train.sum() <= 0.8 * lengths.sum()
        assert ((data.train | data.test) == data.valid).all()
        assert when[data.train].max(initial=-1) < when[data.test].min()


def test_reviews_sharing_the_cut_moment_all_go_to_test():
    # 10 reviews, cut after the 8th; moment 7 covers the 7th to the 9th.
    data = build_dataset([[(0, 3)]] * 10, [[t] for t in (1, 2, 3, 4, 5, 6, 7, 7, 7, 8)])
    assert data.train.ravel().tolist() == [True] * 6 + [False] * 4


def test_all_reviews_at_one_moment_leave_nothing_to_train_on():
    data = build_dataset([[(0, 3), (0, 3)]] * 3, [[5, 5]] * 3)
    assert not data.train.any() and data.test.sum() == 6


@pytest.mark.parametrize("count, fraction, expected", [(10, 0.8, 8), (100, 0.29, 29), (1, 0.8, 0), (7, 0.8, 5)])
def test_split_size(count, fraction, expected):
    data = build_dataset([[(0, 3)]] * count, [[t] for t in range(count)], train_fraction=fraction)
    assert data.train.sum() == expected


def test_millisecond_timestamps_are_compared_exactly():
    start = 1_766_000_000_000_000_001  # float64 cannot tell this from its neighbours
    data = build_dataset([[(0, 3)]] * 5, [[start + i] for i in range(5)])
    assert data.train.ravel().tolist() == [True] * 4 + [False]


def test_no_cards():
    data = build_dataset([], [])
    assert data.valid.shape == (0, 0) and data.scored.sum() == 0


def test_length_groups_cover_every_card_once():
    lengths = np.array([1, 5, 0, 2, 8, 9, 3, 1, 700])
    groups = [group.tolist() for group in length_groups(lengths)]
    assert groups == [[0, 7], [3], [6], [1, 4], [5], [8]]


@pytest.mark.parametrize("card, message", [
    ([(0, 0)], "rating must be"),
    ([(0, 5)], "rating must be"),
    ([(0, 3), (-1, 3)], "review 1: elapsed_days must not be negative"),
    ([], "card 1 has no reviews"),
    ([(1, 3)], "must be 0 for the first review"),
    ([(0, 3.0)], "expected two integers"),
    ([(0, True)], "expected two integers"),
    ([(0, 3, 1)], "expected two integers"),
])
def test_bad_cards_are_rejected(card, message):
    with pytest.raises(ValueError, match=message):
        build_dataset([[(0, 3)], card])


@pytest.mark.parametrize("reviewed_at, message", [
    ([[1]], "one value per review"),
    ([[1, 2], [3, 4]], "one value per review"),
    ([[2, 1], [3]], "back in time"),
    ([[1, float("nan")], [3]], "finite"),
    ([["a", "b"], ["c"]], "numbers"),
])
def test_bad_timestamps_are_rejected(reviewed_at, message):
    with pytest.raises(ValueError, match=message):
        build_dataset([[(0, 3), (1, 3)], [(0, 3)]], reviewed_at)


@pytest.mark.parametrize("fraction", [0, 1, -0.1, float("nan")])
def test_bad_fraction_is_rejected(fraction):
    with pytest.raises(ValueError, match="train_fraction"):
        build_dataset([[(0, 3)]], [[1]], train_fraction=fraction)


@pytest.mark.parametrize("change, message", [
    ({"rating": np.ones((3, 4), dtype=int)}, "share one"),
    ({"rating": np.full((3, 5), 3.0)}, "integers"),
    ({"valid": np.ones((3, 5))}, "booleans"),
    ({"rating": np.zeros((3, 5), dtype=int)}, "rating must be"),
    ({"train": np.ones((3, 5), dtype=bool)}, "padding"),
    ({"test": np.eye(3, 5, dtype=bool)}, "padding|overlap"),
    ({"valid": np.array([[True, False, True, True, True]] * 3)}, "after the last review"),
    ({"valid": np.array([[False] * 5] * 3)}, "at least one review"),
])
def test_inconsistent_arrays_are_rejected(change, message):
    data = build_dataset(CARDS)
    fields = {f.name: getattr(data, f.name) for f in dataclasses.fields(ReviewDataset)}
    with pytest.raises(ValueError, match=message):
        ReviewDataset(**(fields | change))


def test_dataset_cannot_be_changed_through_the_source_arrays():
    days, rating, valid = np.zeros((1, 1), dtype=int), np.full((1, 1), 3), np.ones((1, 1), dtype=bool)
    data = all_train(days, rating, valid)
    rating[0, 0] = 1
    assert data.rating[0, 0] == 3
    with pytest.raises(ValueError, match="read-only"):
        data.rating[0, 0] = 1


def test_split_needs_times_of_the_same_shape():
    with pytest.raises(ValueError, match="same shape"):
        split_by_time(build_dataset(CARDS), np.zeros((3, 4)))
