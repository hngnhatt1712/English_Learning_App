"""The simulated study: how many reviews does the optimizer need, and does the penalty help?"""
import csv
import math
import os
import platform
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import scipy

from app.services.fsrs_core import DEFAULT_PARAMETERS, PARAMS_VERSION
from research.fsrs import synthetic
from research.fsrs.batch_model import Parameters, Predictor
from research.fsrs.objective import DEFAULT_LAMBDA, summed_log_loss
from research.fsrs.optimizer import (
    FORMULA_VERSION,
    RESEARCH_NOTICE,
    OptimizationResult,
    optimize,
)

MAIN, FAR, SAME = "main", "far_from_default", "equal_to_default"
# How far each scenario's learners are from the default parameters (see synthetic.true_parameters).
SPREAD = {MAIN: 0.6, FAR: 1.5, SAME: 0.0}


@dataclass(frozen=True)
class StudyConfig:
    seed: int = 20261224
    lam: float = DEFAULT_LAMBDA
    learners: int = 10
    review_counts: tuple[int, ...] = (100, 500, 2_000, 10_000)
    test_cards: int = 3_000
    scenarios: tuple[str, ...] = (MAIN, FAR, SAME)


QUICK_CONFIG = StudyConfig(learners=2, review_counts=(100, 500), test_cards=300)


@dataclass(frozen=True)
class Run:
    """One learner at one history length. Losses are mean log losses on the separate test set."""

    scenario: str
    learner: int
    reviews: int
    scored_reviews: int
    loss_default: float
    loss_unpenalized: float
    loss_penalized: float
    loss_truth: float
    unpenalized: OptimizationResult
    penalized: OptimizationResult
    true_params: tuple[float, ...]


def run_study(config: StudyConfig, *, jobs: int = 1) -> dict[str, Any]:
    """Run every scenario and return the whole report as JSON data.

    ``jobs`` only changes the running time, never the numbers.
    """
    started = time.perf_counter()
    tasks = [(config, scenario, learner) for scenario in config.scenarios for learner in range(config.learners)]
    if jobs == 1:
        per_learner = [_run_learner(*task) for task in tasks]
    else:
        with ProcessPoolExecutor(jobs) as pool:
            per_learner = list(pool.map(_run_learner, *zip(*tasks, strict=True)))
    runs = [run for group in per_learner for run in group]
    summary = summarize(runs)
    return {
        "notice": RESEARCH_NOTICE + " Simulated learners: this shows that the optimizer works, "
                  "not that FSRS predicts real people better.",
        "formula": FORMULA_VERSION,
        "startedFrom": PARAMS_VERSION,
        "config": asdict(config),
        "spread": {scenario: SPREAD[scenario] for scenario in config.scenarios},
        "environment": {
            "python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__,
            "processor": platform.processor(), "cores": os.cpu_count(), "jobs": jobs,
        },
        "seconds": time.perf_counter() - started,
        "summary": summary,
        "thresholds": check_thresholds(summary),
        "runs": [asdict(run) for run in runs],
    }


def _run_learner(config: StudyConfig, scenario: str, learner: int) -> list[Run]:
    truth = synthetic.true_parameters(config.seed, learner, SPREAD[scenario])
    per_card = synthetic.REVIEWS_PER_CARD
    history = synthetic.training_reviews(
        truth, max(config.review_counts) // per_card, seed=config.seed, learner=learner
    )
    test = synthetic.test_reviews(truth, config.test_cards, seed=config.seed, learner=learner)
    predictor = Predictor(test, test.scored)

    def loss(params: Parameters) -> float:
        return float(summed_log_loss(predictor.predict(params), predictor.recalled) / predictor.size)

    runs = []
    for reviews in config.review_counts:
        # The same learner over time: a shorter history is the start of a longer one.
        train = synthetic.first_cards(history, reviews // per_card)
        free, penalized = optimize(train, lam=0), optimize(train, lam=config.lam)
        runs.append(Run(
            scenario=scenario, learner=learner, reviews=reviews, scored_reviews=penalized.train_reviews,
            loss_default=loss(DEFAULT_PARAMETERS), loss_unpenalized=loss(free.params),
            loss_penalized=loss(penalized.params), loss_truth=loss(truth),
            unpenalized=free, penalized=penalized, true_params=tuple(truth.tolist()),
        ))
    return runs


def summarize(runs: Sequence[Run]) -> list[dict[str, Any]]:
    """Average over learners, one row per scenario and history length."""
    rows = []
    for scenario, reviews in dict.fromkeys((run.scenario, run.reviews) for run in runs):
        group = [run for run in runs if (run.scenario, run.reviews) == (scenario, reviews)]
        # Positive means the optimizer made this learner's predictions worse.
        change = [run.loss_penalized - run.loss_default for run in group]
        default, penalized, truth = (
            _mean([getattr(run, name) for run in group])
            for name in ("loss_default", "loss_penalized", "loss_truth")
        )
        rows.append({
            "scenario": scenario,
            "reviews": reviews,
            "learners": len(group),
            "loss_default": default,
            "loss_unpenalized": _mean([run.loss_unpenalized for run in group]),
            "loss_penalized": penalized,
            "loss_truth": truth,
            "gap_closed": (default - penalized) / (default - truth) if default > truth else None,
            "best_change": min(change),
            "best_learner": group[int(np.argmin(change))].learner,
            "worst_change": max(change),
            "worst_learner": group[int(np.argmax(change))].learner,
            "unpenalized_worst_change": max(run.loss_unpenalized - run.loss_default for run in group),
            "fallbacks_unpenalized": sum(run.unpenalized.fallback_reason is not None for run in group),
            "fallbacks_penalized": sum(run.penalized.fallback_reason is not None for run in group),
            "max_seconds_unpenalized": max(run.unpenalized.seconds for run in group),
            "max_seconds_penalized": max(run.penalized.seconds for run in group),
        })
    return rows


def check_thresholds(summary: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Check the acceptance thresholds of FSRS-BE-07 on the main scenario."""
    checks: list[tuple[int, str, float, str, float]] = []
    for row in summary:
        if row["scenario"] != MAIN:
            continue
        reviews = row["reviews"]
        if reviews == 100:
            mean_change = row["loss_penalized"] - row["loss_default"]
            checks.append((reviews, "mean change against default", mean_change, "<=", 0))
            checks.append((reviews, "worst learner's change", row["worst_change"], "<=", 0.01))
        if reviews in (2_000, 10_000):
            checks.append((reviews, "share of the gap closed", row["gap_closed"], ">=", 0.8))
            checks.append((reviews, "worst learner's change", row["worst_change"], "<=", 0.005))
        if reviews == 10_000:
            checks.append((reviews, "slowest fit in seconds", row["max_seconds_penalized"], "<", 10))
    compare = {"<=": float.__le__, ">=": float.__ge__, "<": float.__lt__}
    return [
        {"reviews": reviews, "check": name, "value": value, "limit": f"{sign} {limit}",
         "passed": compare[sign](float(value), float(limit))}
        for reviews, name, value, sign, limit in checks
    ]


def write_csv(report: dict[str, Any], directory: Path) -> None:
    """Write ``summary.csv`` and ``learners.csv``. Parameters stay in the JSON report."""
    _write_rows(directory / "summary.csv", report["summary"])
    nested = ("unpenalized", "penalized")
    _write_rows(directory / "learners.csv", [
        {key: value for key, value in run.items() if key not in (*nested, "true_params")}
        | {
            f"{key}_{name}": run[name][key]
            for name in nested for key in ("iterations", "seconds", "fallback_reason")
        }
        for run in report["runs"]
    ])


def _write_rows(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)
