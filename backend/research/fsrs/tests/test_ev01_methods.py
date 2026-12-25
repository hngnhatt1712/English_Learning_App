"""SM-2 in batches, the metrics, and the rule that no method may see the future."""
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from math import log

import numpy as np
import pytest

from app.services.fsrs_core import DEFAULT_PARAMETERS, MemoryState, Rating, review
from app.services.spaced_repetition_service import calculate_review
from research.fsrs.dataset import ReviewDataset, build_dataset
from research.fsrs.ev01 import metrics, sm2
from research.fsrs.ev01.analysis import METHODS, predict, shuffle_labels
from research.fsrs.ev01.fixture import write_user
from research.fsrs.ev01.history import UserData, clean, read_rows, to_user_data

NAMES = {1: "again", 2: "hard", 3: "good", 4: "easy"}
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(scope="module")
def user(tmp_path_factory) -> UserData:
    raw = read_rows(write_user(tmp_path_factory.mktemp("user"), 1, cards=150))
    return to_user_data(clean(raw, np.random.default_rng(0), max_reviews=100_000)[0])


def app_states(card: list[tuple[int, int]], *, daily: bool) -> list[tuple[int, int, bool]]:
    """Return interval, ease in hundredths and whether the cap applied, from the app's own code."""
    count, interval, ease, capped = 0, 0, Decimal("2.5"), False
    states = []
    for position, (days, rating) in enumerate(card):
        if not daily or position == 0 or days > 0:
            after = calculate_review(repetition_count=count, interval_days=interval, ease_factor=ease,
                                     rating=NAMES[rating], reviewed_at=NOW)  # pyright: ignore[reportArgumentType]
            count, ease, capped = after.repetition_count, after.ease_factor, after.interval_days > sm2.MAX_INTERVAL
            interval = min(after.interval_days, sm2.MAX_INTERVAL)
        assert ease * 100 == int(ease * 100)
        states.append((interval, int(ease * 100), capped))
    return states


@pytest.mark.parametrize("daily", [False, True])
def test_batch_sm2_equals_the_app(daily):
    rng = np.random.default_rng(3)
    cards = []
    for _ in range(1_500):
        length = int(rng.integers(1, 25))
        weights = rng.dirichlet([0.6, 0.8, 2, 1])  # some cards are almost all Easy and reach the cap
        gaps = np.where(rng.random(length) < 0.4, 0, rng.integers(1, 60, length))
        gaps[0] = 0
        cards.append(list(zip(gaps.tolist(), (rng.choice(4, length, p=weights) + 1).tolist(), strict=True)))
    states = sm2.trace(build_dataset(cards), daily=daily)
    seen_cap = 0
    for number, card in enumerate(cards):
        size = len(card)
        got = list(zip(states.interval[number, :size].tolist(), states.ease[number, :size].tolist(),
                       states.capped[number, :size].tolist(), strict=True))
        assert got == app_states(card, daily=daily)
        seen_cap += any(capped for _, _, capped in got)
    assert seen_cap > 0


def test_rounding_is_half_up():
    # Interval 15 with ease 2.30 is 34.5, which half-to-even would turn into 34.
    interval, _, _ = sm2._step(*(np.array([value]) for value in (15, 5, 230, 3)))
    assert interval.tolist() == [35]


def test_three_goods_on_one_day():
    data = build_dataset([[(0, 3), (0, 3), (0, 3)]])
    assert sm2.trace(data, daily=False).interval.tolist() == [[1, 6, 15]]
    assert sm2.trace(data, daily=True).interval.tolist() == [[1, 1, 1]]


def test_conversion_to_probability():
    six, thirty = np.array([6]), np.array([30])
    for curve in ("power", "exp"):
        for interval in (1, 6, 365, sm2.MAX_INTERVAL):
            due = np.array([interval])
            assert sm2.recall(curve, due, due)[0] == pytest.approx(0.9, abs=1e-12)
    assert sm2.recall("power", thirty, six)[0] == pytest.approx(0.761, abs=5e-4)
    assert sm2.recall("exp", thirty, six)[0] == pytest.approx(0.590, abs=5e-4)
    assert sm2.recall("exp", thirty, six, 5.0)[0] == pytest.approx(0.9, abs=1e-12)


@pytest.mark.parametrize("curve", ["power", "exp"])
@pytest.mark.parametrize("truth", [0.3, 1.0, 4.0])
def test_scale_is_found_again(curve, truth):
    rng = np.random.default_rng(5)
    interval, days = rng.integers(1, 40, 40_000), rng.integers(1, 200, 40_000)
    recalled = rng.random(40_000) < sm2.recall(curve, days, interval, truth)
    assert sm2.fit_scale(curve, days, interval, recalled) == pytest.approx(truth, rel=0.06)


def test_there_are_eight_variants_and_the_app_comes_first():
    assert len({variant.name for variant in sm2.VARIANTS}) == 8
    assert sm2.APP_VARIANT.name == "power/all/raw"


def scalar_predictions(data: ReviewDataset, params) -> tuple[dict[str, list[float]], list[bool]]:
    """Predict every review that must be scored, one card at a time, with the app's code."""
    expected: dict[str, list[float]] = {"SM2": [], "FSRS-D": [], "FSRS-O": []}
    labels = []
    for card in range(data.valid.shape[0]):
        size = int(data.lengths[card])
        history = list(zip(data.elapsed_days[card, :size].tolist(), data.rating[card, :size].tolist(), strict=True))
        intervals = [state[0] for state in app_states(history, daily=False)]
        memory: dict[str, MemoryState | None] = {"FSRS-D": None, "FSRS-O": None}
        for position, (days, rating) in enumerate(history):
            wanted = position > 0 and days >= 1 and bool(data.test[card, position])
            for name, state in list(memory.items()):
                outcome = review(state, days, Rating(rating),
                                 params=DEFAULT_PARAMETERS if name == "FSRS-D" else params)
                memory[name] = outcome.state
                if wanted:
                    assert outcome.predicted_retrievability is not None
                    expected[name].append(outcome.predicted_retrievability)
            if wanted:
                expected["SM2"].append(0.9 ** (days / intervals[position - 1]))
                labels.append(rating > 1)
    return expected, labels


def test_every_method_predicts_exactly_the_scored_test_reviews(user):
    result = predict(user.dataset, variant="exp/all/raw", lam=4)
    expected, labels = scalar_predictions(user.dataset, result.fit.params)
    assert set(result.recall) == set(METHODS)
    assert result.recalled.tolist() == labels
    for name, values in expected.items():
        np.testing.assert_allclose(result.recall[name], values, rtol=1e-9, err_msg=name)
    learn = user.dataset.scored_train
    assert set(result.recall["AVG"]) == {user.dataset.recalled[learn].mean()}
    assert {values.size for values in result.recall.values()} == {int(user.dataset.scored_test.sum())}
    assert all(item.recall.size == result.recalled.size for item in result.variants.values())


def test_test_labels_do_not_shape_any_method(user):
    data = user.dataset
    rating = data.rating.copy()
    rating[data.test] = np.where(rating[data.test] == 1, 3, 1)
    changed = replace(data, rating=rating)
    before, after = (predict(item, variant="exp/all/scaled", lam=4) for item in (data, changed))
    assert before.fit.params == after.fit.params
    assert before.recall["AVG"][0] == after.recall["AVG"][0]
    for name in before.variants:
        assert before.variants[name].scale == after.variants[name].scale


def test_a_review_and_its_future_do_not_change_its_prediction(user):
    """Change the ratings from one position on; predictions up to that position must stay."""
    data = user.dataset
    everything = replace(data, train=np.zeros_like(data.valid), test=data.valid)
    position = 4
    rating = data.rating.copy()
    rating[:, position:] = 5 - rating[:, position:]  # 1 <-> 4, 2 <-> 3
    changed = replace(everything, rating=rating)
    columns = np.nonzero(everything.scored_test)[1]
    from research.fsrs.batch_model import Predictor

    pairs = {"FSRS": [Predictor(item, item.scored_test).predict(DEFAULT_PARAMETERS) for item in (everything, changed)]}
    for mode in (False, True):
        for curve in ("power", "exp"):
            pairs[f"{curve} {mode}"] = [
                sm2.recall(curve, item.elapsed_days[item.scored_test],
                           (states := sm2.trace(item, daily=mode)).before(states.interval)[item.scored_test])
                for item in (everything, changed)
            ]
    for name, (first, second) in pairs.items():
        assert np.array_equal(first[columns <= position], second[columns <= position]), name
        assert not np.array_equal(first[columns > position], second[columns > position]), name


def test_shuffling_only_moves_scored_ratings(user):
    data, shuffled = user.dataset, shuffle_labels(user, 1, 1)
    assert np.array_equal(data.rating[~data.scored], shuffled.rating[~data.scored])
    assert sorted(data.rating[data.scored]) == sorted(shuffled.rating[data.scored])
    assert not np.array_equal(data.rating, shuffled.rating)


def test_log_loss_by_hand():
    recall, recalled = np.array([0.9, 0.5, 0.9]), np.array([True, False, False])
    assert metrics.log_loss(recall, recalled) == pytest.approx(-(log(0.9) + log(0.5) + log(0.1)) / 3)
    assert metrics.log_loss(np.array([1.0]), np.array([False])) == pytest.approx(-log(1e-6))


def test_auc_by_hand():
    recall, recalled = np.array([0.9, 0.8, 0.8, 0.3]), np.array([True, True, False, False])
    assert metrics.auc(recall, recalled) == pytest.approx(3.5 / 4)
    assert metrics.auc(np.full(4, 0.7), recalled) == 0.5
    assert metrics.auc(recall, np.ones(4, dtype=bool)) is None
    assert metrics.auc(recall, np.zeros(4, dtype=bool)) is None


def test_calibration_error_by_hand():
    # Ten groups of two: nine groups say 0.50 to 0.58 and see 50%, the last says 0.9 and sees 100%.
    recall = np.repeat([*(0.5 + 0.01 * np.arange(9)), 0.9], 2)
    recalled = np.array([True, False] * 9 + [True, True])
    expected = (0.01 * sum(range(9)) + 0.1) / 10
    assert metrics.calibration_error(recall, recalled) == pytest.approx(expected)
    # A constant prediction is judged by its overall error, whatever the order of the reviews.
    labels = np.array([True] * 30 + [False] * 10)
    for order in (labels, labels[::-1]):
        assert metrics.calibration_error(np.full(40, 0.9), order) == pytest.approx(0.15)


def test_calibration_groups_hold_equal_weight():
    rng = np.random.default_rng(0)
    recall, weights = rng.random(5_000), rng.random(5_000)
    predicted, _, share = metrics.calibration_bins(recall, rng.random(5_000) < recall, weights)
    assert share == pytest.approx(np.full(10, 0.1), abs=1e-3)
    assert (np.diff(predicted) > 0).all()


def test_bootstrap_redraws_users_and_repeats():
    values = [0.1, 0.2, 0.6]
    result = metrics.mean_interval(values, seed=(1, 2), resamples=4_000)
    assert result == metrics.mean_interval(values, seed=(1, 2), resamples=4_000)
    # With three users the extreme draws, all three the same user, have a chance of 1/27 each.
    many = np.random.default_rng(0).random(40).tolist()
    intervals = [metrics.mean_interval(many, seed=(1, stream), resamples=500)["ci95"] for stream in (2, 3)]
    assert intervals[0] != intervals[1]
    assert (result["users"], result["mean"], result["ci95"]) == (3, pytest.approx(0.3), pytest.approx([0.1, 0.6]))


def test_comparison_sign_and_verdict():
    options = {"seed": (1,), "resamples": 1_000}
    better = metrics.compare([0.1, 0.2, 0.3], [0.2, 0.3, 0.5], **options)
    assert better["mean"] == pytest.approx(-0.4 / 3)
    assert (better["verdict"], better["firstBetterShare"]) == ("better", 1.0)
    assert metrics.compare([0.2, 0.3], [0.1, 0.1], **options)["verdict"] == "worse"
    assert metrics.compare([0.1, 0.3], [0.2, 0.2], **options)["verdict"] == "no clear difference"
