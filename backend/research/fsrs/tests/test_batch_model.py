"""The batch model against the app's scalar core, and causality."""
import numpy as np
import pytest

from app.services import fsrs_core
from app.services.fsrs_core import DEFAULT_PARAMETERS, Rating
from research.fsrs.batch_model import BatchModel, Predictor, trace
from research.fsrs.dataset import build_dataset
from research.fsrs.objective import LOWER, UPPER

TOLERANCE = 1e-10


def random_cards(rng: np.random.Generator, count: int, longest: int = 20) -> list[list[tuple[int, int]]]:
    cards = []
    for _ in range(count):
        length = int(rng.integers(1, longest + 1))
        # Same-day, ordinary and very late reviews.
        days = np.where(rng.random(length) < 0.25, 0, np.exp(rng.uniform(0, 8, length)).astype(int))
        days[0] = 0
        cards.append(list(zip(days.tolist(), rng.integers(1, 5, length).tolist(), strict=True)))
    return cards


def random_params(rng: np.random.Generator, count: int) -> np.ndarray:
    return rng.uniform(LOWER, UPPER, size=(count, len(DEFAULT_PARAMETERS)))


def test_matches_the_app_core():
    """1,000 cards of mixed length in one batch, under 50 random parameter sets and the defaults."""
    rng = np.random.default_rng(11)
    cards = random_cards(rng, 1_000)
    data = build_dataset(cards)
    for params in [np.array(DEFAULT_PARAMETERS), *random_params(rng, 50)]:
        expected = np.full((5, *data.valid.shape), np.nan)
        scalar_params = params.tolist()
        for row, card in enumerate(cards):
            state = None
            for column, (days, rating) in enumerate(card):
                if state is None:
                    new = fsrs_core.initial_state(Rating(rating), params=scalar_params)
                else:
                    recall = fsrs_core.retrievability(days, state.stability, params=scalar_params)
                    expected[:3, row, column] = state.stability, state.difficulty, recall
                    new = fsrs_core.next_state(state, days, Rating(rating), params=scalar_params)
                expected[3:, row, column] = new.stability, new.difficulty
                state = new
        result = trace(data, params)
        actual = np.stack([
            result.stability_before, result.difficulty_before, result.recall_before,
            result.stability_after, result.difficulty_after,
        ])
        # Also checks that NaN marks exactly the padding and the first reviews.
        np.testing.assert_allclose(actual, expected, rtol=TOLERANCE, atol=0, equal_nan=True)


def test_predictor_equals_trace_with_and_without_groups():
    rng = np.random.default_rng(12)
    data = build_dataset(random_cards(rng, 300, longest=70))
    grouped, whole = Predictor(data, data.scored), Predictor(data, data.scored, group_by_length=False)
    for params in random_params(rng, 5):
        expected = trace(data, params).recall_before[data.scored]
        assert np.array_equal(grouped.predict(params), expected)
        assert np.array_equal(whole.predict(params), expected)


def test_several_parameter_sets_at_once_equal_one_at_a_time():
    rng = np.random.default_rng(13)
    data = build_dataset(random_cards(rng, 40))
    predictor, sets = Predictor(data, data.scored), random_params(rng, 6)
    assert np.array_equal(predictor.predict(sets), np.stack([predictor.predict(params) for params in sets]))


def test_the_future_never_changes_a_prediction():
    rng = np.random.default_rng(14)
    cards = random_cards(rng, 100)
    cut = 6
    # The same first six reviews, then something else entirely, sometimes much longer.
    changed = [card[:cut] + (random_cards(rng, 1, 40)[0] if len(card) >= cut else []) for card in cards]
    before, after = build_dataset(cards), build_dataset(changed)
    a, b = trace(before, DEFAULT_PARAMETERS), trace(after, DEFAULT_PARAMETERS)
    for name in ("stability_before", "difficulty_before", "recall_before"):
        assert np.array_equal(getattr(a, name)[:, :cut], getattr(b, name)[:, :cut], equal_nan=True)


def test_the_answer_itself_never_changes_its_own_prediction():
    card = [(0, 3), (2, 3), (9, 3)]
    values = {
        trace(build_dataset([[*card[:2], (9, rating)]]), DEFAULT_PARAMETERS).recall_before[0, 2]
        for rating in (1, 2, 3, 4)
    }
    assert len(values) == 1


@pytest.mark.parametrize("params", [
    DEFAULT_PARAMETERS[:20], [float("nan"), *DEFAULT_PARAMETERS[1:]], [*DEFAULT_PARAMETERS[:20], 0.0],
])
def test_bad_params_are_rejected(params):
    with pytest.raises(ValueError, match="params"):
        BatchModel(params)


def test_predictor_refuses_padding_and_first_reviews():
    data = build_dataset([[(0, 3), (1, 3)], [(0, 3)]])
    for wanted in (data.valid, np.array([[False, False], [False, True]])):
        with pytest.raises(ValueError, match="padding"):
            Predictor(data, wanted)
