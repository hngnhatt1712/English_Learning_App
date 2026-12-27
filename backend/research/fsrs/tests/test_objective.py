"""Log loss, penalty and gradient, starting with hand-checked reference numbers."""
import numpy as np
import pytest

from app.services.fsrs_core import DEFAULT_PARAMETERS
from research.fsrs import synthetic
from research.fsrs.batch_model import Predictor
from research.fsrs.dataset import build_dataset
from research.fsrs.objective import (
    LOWER,
    SCALE,
    UPPER,
    Objective,
    mean_log_loss,
    penalty,
)

A = [(0, 3), (2, 3), (11, 1), (0, 3), (2, 3)]
B = [(0, 1), (0, 3), (1, 3)]
C = [(0, 3), (10, 3)]
CHANGED = list(DEFAULT_PARAMETERS)
CHANGED[2], CHANGED[8], CHANGED[20] = 4, CHANGED[8] + 0.2, 0.2


def loss(cards, params=DEFAULT_PARAMETERS):
    data = build_dataset(cards)
    return mean_log_loss(data, data.scored, params)


def test_reference_numbers():
    data = build_dataset([A, B, C])
    predictor = Predictor(data, data.scored)
    assert predictor.size == 5
    recall = predictor.predict(DEFAULT_PARAMETERS)
    assert recall == pytest.approx([0.9095, 0.8998, 0.8826, 0.7809, 0.7744], abs=5e-5)
    assert predictor.recalled.tolist() == [True, False, True, True, True]
    assert loss([A, B, C]) == pytest.approx(0.6046410096, abs=1e-8)
    assert loss([A, B, C], CHANGED) == pytest.approx(0.6321292362, abs=1e-8)
    assert penalty(CHANGED) == pytest.approx(2.5548943705, abs=1e-8)
    assert penalty(DEFAULT_PARAMETERS) == 0


def test_objective_adds_the_penalty_and_log_loss_does_not():
    objective = Objective(build_dataset([A, B, C]), lam=4)
    assert objective.log_loss(CHANGED) == pytest.approx(0.6321292362, abs=1e-8)
    assert objective.value(CHANGED) == pytest.approx(0.6321292362 + 4 * 2.5548943705 / 5, abs=1e-8)


def test_first_reviews_and_padding_do_not_count():
    # Single-review cards add first reviews and, next to longer cards, padding.
    assert loss([A, B, C, [(0, 1)], [(0, 4)]]) == loss([A, B, C])


def test_a_final_same_day_review_does_not_count():
    assert loss([[*A, (0, 1), (0, 3)], B, C]) == loss([A, B, C])


def test_an_earlier_same_day_review_still_moves_the_memory():
    assert loss([[(0, 1), (0, 3), (1, 3)]]) != loss([[(0, 1), (1, 3)]])


def test_certain_but_wrong_predictions_cost_a_finite_amount():
    # S reaches 36,500 days, so R is almost exactly 1 the next day.
    data = build_dataset([[(0, 4)] + [(30_000, 4)] * 6 + [(1, 1)]])
    value = mean_log_loss(data, data.scored, UPPER)
    assert value is not None and np.isfinite(value)


def test_nothing_to_score_is_none():
    assert loss([[(0, 3)], [(0, 1), (0, 3)]]) is None


@pytest.mark.parametrize("lam", [-1, float("nan"), float("inf")])
def test_bad_lambda_is_rejected(lam):
    with pytest.raises(ValueError, match="lam"):
        Objective(build_dataset([A]), lam)


def test_defaults_are_inside_the_bounds():
    assert ((LOWER <= DEFAULT_PARAMETERS) & (DEFAULT_PARAMETERS <= UPPER)).all()


@pytest.mark.parametrize("lam", [0, 4])
def test_gradient_matches_central_differences(lam):
    truth = synthetic.true_parameters(3, 0, 0.6)
    objective = Objective(synthetic.training_reviews(truth, 60, seed=3, learner=0), lam)
    rng = np.random.default_rng(15)
    room = np.minimum(UPPER - LOWER, 3 * SCALE)
    for _ in range(5):
        # Well inside the bounds: a central step needs space on both sides.
        w = LOWER + room * rng.uniform(0.1, 0.9, size=room.size)
        value, gradient = objective.value_and_gradient(w)
        assert value == objective.value(w)
        central = np.empty(w.size)
        for index, step in enumerate(1e-5 * SCALE):
            move = np.zeros(w.size)
            move[index] = step
            central[index] = (objective.value(w + move) - objective.value(w - move)) / (2 * step)
        np.testing.assert_allclose(gradient * SCALE, central * SCALE, rtol=1e-4, atol=1e-5)


def test_gradient_never_steps_outside_the_bounds(monkeypatch):
    objective = Objective(build_dataset([A, B, C]), 4)
    seen = []
    original = Predictor.predict
    monkeypatch.setattr(Predictor, "predict", lambda self, params: seen.append(params) or original(self, params))
    for corner in (LOWER, UPPER):
        _, gradient = objective.value_and_gradient(corner)
        assert np.isfinite(gradient).all()
    for trials in seen:
        assert ((LOWER <= trials) & (trials <= UPPER)).all()
