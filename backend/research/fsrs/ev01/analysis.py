"""What is computed for one user. Every function here runs in a worker process."""
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np

from app.schemas.vocabulary import SrsRating
from app.services.fsrs_core import DEFAULT_PARAMETERS, MemoryState, Rating, review
from app.services.spaced_repetition_service import calculate_review
from research.fsrs.batch_model import FloatArray, Predictor
from research.fsrs.dataset import BoolArray, ReviewDataset
from research.fsrs.ev01 import metrics, sm2
from research.fsrs.ev01.history import (
    UserData,
    first_scored,
    load_history,
    to_user_data,
)
from research.fsrs.ev01.settings import CHECK_STREAM, SHUFFLE_STREAM, Settings
from research.fsrs.optimizer import OptimizationResult, optimize

METHODS = ("AVG", "SM2", "FSRS-D", "FSRS-O")
_RATINGS: dict[int, SrsRating] = {1: "again", 2: "hard", 3: "good", 4: "easy"}


@dataclass(frozen=True, eq=False)
class Prediction:
    """Every method's predictions for the same reviews: ``dataset[scored_test]``, in that order."""

    recalled: BoolArray
    recall: dict[str, FloatArray]
    variants: dict[str, sm2.Sm2Prediction]
    fit: OptimizationResult


def predict(dataset: ReviewDataset, *, variant: str, lam: float) -> Prediction:
    test = dataset.scored_test
    fit = optimize(dataset, lam=lam)
    predictor = Predictor(dataset, test)
    variants = sm2.predict_all(dataset)
    recalled = dataset.recalled[test]
    recall = {
        "AVG": np.full(recalled.size, dataset.recalled[dataset.scored_train].mean()),
        "SM2": variants[variant].recall,
        "FSRS-D": predictor.predict(DEFAULT_PARAMETERS),
        "FSRS-O": predictor.predict(fit.params),
    }
    if any(values.shape != recalled.shape for values in recall.values()):
        raise ValueError("the methods did not predict the same reviews")
    return Prediction(recalled, recall, variants, fit)


def load_user(path: Path) -> UserData:
    return to_user_data(load_history(path))


def tune_variants(path: Path) -> dict[str, float]:
    dataset = load_user(path).dataset
    recalled = dataset.recalled[dataset.scored_test]
    return {
        name: metrics.log_loss(result.recall, recalled) for name, result in sm2.predict_all(dataset).items()
    }


def tune_lambda(path: Path, lam: float) -> float:
    loss = optimize(load_user(path).dataset, lam=lam).test_loss
    if loss is None:
        raise ValueError("no test review can be scored")
    return loss


def level_loss(path: Path, count: int, lam: float, latest: bool = False) -> float | None:
    """Return the test loss after learning from the first (or latest) ``count`` scored reviews."""
    part = first_scored(load_user(path), count, latest=latest)
    return None if part is None else optimize(part, lam=lam).test_loss


def report_user(
    path: Path, code: str, variant: str, lam: float, settings: Settings,
) -> tuple[dict[str, Any], BoolArray, dict[str, FloatArray]]:
    """Return one user's numbers, and the raw predictions for the pooled calibration curve."""
    data = load_user(path)
    dataset = data.dataset
    main = predict(dataset, variant=variant, lam=lam)
    shuffled = predict(shuffle_labels(data, settings.seed, int(code[1:])), variant=variant, lam=lam)
    levels = {}
    for count in settings.review_levels:
        part = first_scored(data, count)
        fit = optimize(part, lam=lam) if part is not None else None
        levels[str(count)] = None if fit is None else {
            "logLoss": fit.test_loss, "fallback": fit.fallback_reason,
        }
    record = {
        "code": code,
        **describe(dataset),
        "methods": {name: score(recall, main.recalled) for name, recall in main.recall.items()},
        "variants": {
            name: {"logLoss": metrics.log_loss(result.recall, main.recalled), "scale": result.scale,
                   "cappedReviews": result.capped}
            for name, result in main.variants.items()
        },
        "optimizer": {"fallback": main.fit.fallback_reason, "iterations": main.fit.iterations,
                      "warnings": list(main.fit.warnings)},
        "levels": levels,
        "shuffled": {
            name: metrics.log_loss(recall, shuffled.recalled) for name, recall in shuffled.recall.items()
        },
    }
    return record, main.recalled, main.recall


def score(recall: FloatArray, recalled: BoolArray) -> dict[str, float | None]:
    return {
        "logLoss": metrics.log_loss(recall, recalled),
        "calibrationError": metrics.calibration_error(recall, recalled),
        "auc": metrics.auc(recall, recalled),
    }


def describe(dataset: ReviewDataset) -> dict[str, Any]:
    """Aggregates that help to explain an unusual user. Nothing here points to a single card."""
    valid, learn, test = dataset.valid, dataset.scored_train, dataset.scored_test
    later = valid.copy()
    later[:, 0] = False
    return {
        "cards": int(valid.shape[0]),
        "reviews": int(valid.sum()),
        "scoredTrain": int(learn.sum()),
        "scoredTest": int(test.sum()),
        "recallTrain": float(dataset.recalled[learn].mean()),
        "recallTest": float(dataset.recalled[test].mean()),
        "medianDaysTest": float(np.median(dataset.elapsed_days[test])),
        "sameDayShare": float((dataset.elapsed_days[later] == 0).mean()),
        "hardShare": float((dataset.rating[valid] == 2).mean()),
        "easyShare": float((dataset.rating[valid] == 4).mean()),
    }


def shuffle_labels(data: UserData, seed: int, number: int) -> ReviewDataset:
    """Deal the ratings of all scored reviews out again at random: nothing is left to predict."""
    dataset = data.dataset
    rating = dataset.rating.copy()
    rng = np.random.default_rng([seed, SHUFFLE_STREAM, number])
    rating[dataset.scored] = rng.permutation(rating[dataset.scored])
    return replace(dataset, rating=rating)


def check_card(path: Path, code: str, variant: str, lam: float, settings: Settings) -> dict[str, Any]:
    """Recompute one random card with the app's own scalar code and compare (plan B10.2)."""
    dataset = load_user(path).dataset
    main = predict(dataset, variant=variant, lam=lam)
    rng = np.random.default_rng([settings.seed, CHECK_STREAM, int(code[1:])])
    test = dataset.scored_test
    # A card with several scored test reviews says more than one with a single review.
    counts = test.sum(axis=1)
    card = int(rng.choice(np.flatnonzero(counts >= min(3, counts.max()))))
    place = np.full(test.shape, -1)
    place[test] = np.arange(main.recalled.size)
    batch_interval = {
        mode: sm2.Sm2Trace.before(sm2.trace(dataset, daily=mode == "daily").interval)
        for mode in ("all", "daily")
    }
    chosen = next(item for item in sm2.VARIANTS if item.name == variant)
    decay = -DEFAULT_PARAMETERS[20]
    states: dict[str, MemoryState | None] = {"FSRS-D": None, "FSRS-O": None}
    params = {"FSRS-D": DEFAULT_PARAMETERS, "FSRS-O": main.fit.params}
    sm2_state = {mode: (0, 0, Decimal("2.5")) for mode in ("all", "daily")}
    worst_recall, worst_interval, checked = 0.0, 0, 0
    scalar_loss: dict[str, float] = dict.fromkeys(METHODS[1:], 0.0)
    batch_loss = scalar_loss.copy()
    for position in range(int(dataset.lengths[card])):
        days, grade = int(dataset.elapsed_days[card, position]), int(dataset.rating[card, position])
        expected: dict[str, float] = {}
        for name, state in list(states.items()):
            outcome = review(state, days, Rating(grade), params=params[name])
            states[name] = outcome.state
            expected[name] = outcome.predicted_retrievability or 0.0
        for mode, (_, interval, _) in sm2_state.items():
            worst_interval = max(worst_interval, abs(interval - int(batch_interval[mode][card, position])))
        if test[card, position]:
            due = sm2_state[chosen.reviews][1] * main.variants[variant].scale
            expected["SM2"] = (
                0.9 ** (days / due) if chosen.curve == "exp"
                else (1 + (0.9 ** (1 / decay) - 1) * days / due) ** decay
            )
            checked += 1
            for name, value in expected.items():
                got = float(main.recall[name][place[card, position]])
                worst_recall = max(worst_recall, abs(got - value))
                scalar_loss[name] += _loss(value, grade > 1)
                batch_loss[name] += _loss(got, grade > 1)
        for mode, (count, interval, ease) in sm2_state.items():
            if mode == "daily" and position and days == 0:
                continue
            after = calculate_review(
                repetition_count=count, interval_days=interval, ease_factor=ease, rating=_RATINGS[grade],
                reviewed_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
            sm2_state[mode] = after.repetition_count, min(after.interval_days, sm2.MAX_INTERVAL), after.ease_factor
    return {
        "code": code, "reviews": int(dataset.lengths[card]), "scoredTestReviews": checked,
        "largestRecallDifference": worst_recall, "largestIntervalDifference": worst_interval,
        "largestLossDifference": max(abs(scalar_loss[name] - batch_loss[name]) for name in scalar_loss),
    }


def _loss(recall: float, recalled: bool) -> float:
    clipped = min(max(recall, 1e-6), 1 - 1e-6)
    return float(-np.log(clipped if recalled else 1 - clipped))
