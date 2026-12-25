"""Fitting: improvement, fallbacks, no leakage from the test set, reproducibility, output."""
import json
from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest

from app.services.fsrs_core import DEFAULT_PARAMETERS
from research.fsrs import optimizer, synthetic
from research.fsrs.dataset import build_dataset, split_by_time
from research.fsrs.objective import LOWER, UPPER, Objective, penalty
from research.fsrs.optimizer import optimize, result_document, save_json


@pytest.fixture(scope="module")
def history():
    """One learner with 1,000 reviews. Time runs over whole cards and positions alike."""
    truth = synthetic.true_parameters(7, 0, 0.6)
    data = synthetic.training_reviews(truth, 100, seed=7, learner=0)
    times = np.cumsum(data.elapsed_days, axis=1) * 100 + np.arange(data.valid.shape[1])
    return split_by_time(data, times)


@pytest.fixture(scope="module")
def fitted(history):
    return optimize(history)


def test_fit_improves_the_training_loss(history, fitted):
    assert fitted.converged and fitted.fallback_reason is None
    assert fitted.train_loss < fitted.train_loss_default
    assert (fitted.train_reviews, fitted.test_reviews) == (history.scored_train.sum(), history.scored_test.sum())
    assert fitted.train_reviews > 0 and fitted.test_reviews > 0
    assert fitted.lam == 4 and fitted.iterations > 0


def test_the_test_set_never_shapes_the_parameters(history, fitted):
    # Turn every test answer around: remembered becomes forgotten and the reverse.
    flipped = np.where(history.test, np.where(history.rating > 1, 1, 3), history.rating)
    other = optimize(replace(history, rating=flipped))
    assert other.params == fitted.params
    assert other.train_loss == fitted.train_loss
    assert other.test_loss != fitted.test_loss


def test_removing_the_test_set_gives_the_same_parameters(history, fitted):
    assert optimize(replace(history, test=np.zeros_like(history.test))).params == fitted.params


def test_two_runs_are_equal(history, fitted):
    assert optimize(history) == fitted  # every field except seconds


@pytest.mark.parametrize("lam", [0, 4])
def test_parameters_stay_inside_the_bounds(lam):
    truth = synthetic.true_parameters(7, 1, 1.5)
    params = np.array(optimize(synthetic.training_reviews(truth, 30, seed=7, learner=1), lam=lam).params)
    assert ((LOWER <= params) & (params <= UPPER)).all()


def test_a_huge_lambda_keeps_the_defaults(history):
    assert optimize(history, lam=1e8).params == pytest.approx(DEFAULT_PARAMETERS, abs=1e-4)


def test_the_penalty_fades_with_more_reviews():
    truth = synthetic.true_parameters(7, 2, 0.6)
    long = synthetic.training_reviews(truth, 300, seed=7, learner=2)
    short_fit, long_fit = optimize(synthetic.first_cards(long, 5)), optimize(long)
    assert penalty(short_fit.params) < penalty(long_fit.params)


@pytest.mark.parametrize("cards", [[], [[(0, 3)]], [[(0, 1), (0, 3), (0, 3)]]])
def test_nothing_to_score_returns_the_defaults(cards):
    result = optimize(build_dataset(cards))
    assert result.params == DEFAULT_PARAMETERS
    assert result.fallback_reason == "no training review can be scored"
    assert result.train_loss is None and result.test_loss is None


def test_no_training_review_still_reports_the_test_loss():
    result = optimize(build_dataset([[(0, 3), (1, 3)]], [[5, 5]]))
    assert result.fallback_reason is not None and result.test_loss == result.test_loss_default
    assert result.test_loss is not None


def test_no_convergence_returns_the_defaults(history):
    result = optimize(history, max_iterations=1)
    assert result.params == DEFAULT_PARAMETERS and not result.converged
    assert result.fallback_reason is not None and "did not converge" in result.fallback_reason
    assert result.train_loss == result.train_loss_default


def test_a_worse_end_point_returns_the_defaults(history, monkeypatch):
    real = optimizer.minimize

    def worse(*args, **kwargs):
        outcome = real(*args, **kwargs)
        outcome.x = np.full(21, 1.5)
        return outcome

    monkeypatch.setattr(optimizer, "minimize", worse)
    result = optimize(history)
    assert result.params == DEFAULT_PARAMETERS
    assert result.fallback_reason is not None and "not better" in result.fallback_reason


@pytest.mark.parametrize("lam", [0, 4])
@pytest.mark.parametrize("rating", [1, 3])
def test_only_one_kind_of_answer(rating, lam):
    result = optimize(build_dataset([[(0, 3), (2, rating), (5, rating), (9, rating)]] * 20), lam=lam)
    assert np.isfinite(result.params).all()
    assert result.train_loss is not None and result.train_loss_default is not None
    assert result.train_loss <= result.train_loss_default


def test_unordered_first_stabilities_are_reported():
    # Easy cards are forgotten and Again cards are remembered: the opposite of a normal learner.
    result = optimize(build_dataset([[(0, 4), (8, 1)]] * 200 + [[(0, 1), (8, 3)]] * 200))
    assert result.params[0] > result.params[3]
    assert len(result.warnings) == 1 and "w[0]" in result.warnings[0]


def test_ordered_first_stabilities_give_no_warning(fitted):
    assert (np.diff(fitted.params[:4]) >= 0).all() and fitted.warnings == ()


def test_reported_losses_have_no_penalty(history, fitted):
    assert fitted.train_loss == Objective(history, lam=0).value(fitted.params)


def test_result_is_immutable(fitted):
    with pytest.raises(FrozenInstanceError):
        fitted.lam = 0


def test_json_keeps_every_digit(fitted, tmp_path):
    path = tmp_path / "result.json"
    save_json(result_document(fitted, source="synthetic", seed=7), path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert tuple(saved["result"]["params"]) == fitted.params
    assert (saved["formula"], saved["startedFrom"], saved["seed"]) == ("FSRS-6", "fsrs6-default", 7)
    assert "never reads" in saved["notice"]


def test_json_refuses_nan(tmp_path):
    with pytest.raises(ValueError):
        save_json({"value": float("nan")}, tmp_path / "bad.json")
    assert not (tmp_path / "bad.json").exists()
