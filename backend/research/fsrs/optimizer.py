"""Fit the 21 FSRS-6 parameters to one learner's training reviews."""
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize

from app.services.fsrs_core import DEFAULT_PARAMETERS, PARAMS_VERSION
from research.fsrs.batch_model import FloatArray
from research.fsrs.dataset import ReviewDataset
from research.fsrs.objective import (
    DEFAULT_LAMBDA,
    LOWER,
    SCALE,
    UPPER,
    Objective,
    mean_log_loss,
)

FORMULA_VERSION = "FSRS-6"
MAX_ITERATIONS = 500
RESEARCH_NOTICE = "Offline research output. The app never reads this file (decision F8)."


@dataclass(frozen=True)
class OptimizationResult:
    """Losses are means without penalty. ``None`` means there was no review to score."""

    params: tuple[float, ...]
    fallback_reason: str | None  # set when params are the defaults because fitting failed
    converged: bool
    message: str
    warnings: tuple[str, ...]
    lam: float
    iterations: int
    evaluations: int
    train_reviews: int
    test_reviews: int
    train_loss_default: float | None
    train_loss: float | None
    test_loss_default: float | None
    test_loss: float | None
    seconds: float = field(compare=False)  # the only value that differs between equal runs


def optimize(
    dataset: ReviewDataset, *, lam: float = DEFAULT_LAMBDA, max_iterations: int = MAX_ITERATIONS,
) -> OptimizationResult:
    """Return the fitted parameters, or the defaults and a reason when no fit can be trusted.

    Only ``dataset.scored_train`` shapes the parameters. The test reviews are read once at the
    end, to report the loss.
    """
    started = time.perf_counter()
    defaults = np.array(DEFAULT_PARAMETERS)
    objective = Objective(dataset, lam)
    params, reason, converged, message, iterations, evaluations = defaults, None, False, "not started", 0, 0
    if objective.size == 0:
        reason = "no training review can be scored"
    else:
        # The search runs in units of SCALE because the raw parameters differ by a factor of 8000.
        def value_and_slope(offset: FloatArray) -> tuple[float, FloatArray]:
            value, gradient = objective.value_and_gradient(_from_offset(offset))
            return value, gradient * SCALE

        outcome = minimize(
            value_and_slope, np.zeros(defaults.size), jac=True, method="L-BFGS-B",
            bounds=list(zip((LOWER - defaults) / SCALE, (UPPER - defaults) / SCALE, strict=True)),
            options={"maxiter": max_iterations},
        )
        converged, message = bool(outcome.success), str(outcome.message)
        iterations, evaluations = int(outcome.nit), int(outcome.nfev) * (defaults.size + 1)
        fitted = _from_offset(outcome.x)
        if not converged:
            reason = f"did not converge: {message}"
        elif not np.isfinite(fitted).all() or not objective.value(fitted) <= objective.value(defaults):
            reason = "the fitted objective is not better than the default one"
        else:
            params = fitted
    test = dataset.scored_test
    return OptimizationResult(
        params=tuple(params.tolist()), fallback_reason=reason, converged=converged, message=message,
        warnings=_warnings(params), lam=objective.lam, iterations=iterations, evaluations=evaluations,
        train_reviews=objective.size, test_reviews=int(test.sum()),
        train_loss_default=objective.log_loss(defaults) if objective.size else None,
        train_loss=objective.log_loss(params) if objective.size else None,
        test_loss_default=mean_log_loss(dataset, test, defaults),
        test_loss=mean_log_loss(dataset, test, params),
        seconds=time.perf_counter() - started,
    )


def result_document(result: OptimizationResult, *, source: str, seed: int | None = None) -> dict[str, Any]:
    """Describe a result as JSON data. ``source`` says where the reviews came from."""
    return {
        "notice": RESEARCH_NOTICE,
        "formula": FORMULA_VERSION,
        "startedFrom": PARAMS_VERSION,
        "source": source,
        "seed": seed,
        "result": asdict(result),
    }


def save_json(document: dict[str, Any], path: Path) -> None:
    """Write JSON with full float precision. NaN and infinity are errors, not output."""
    text = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def _from_offset(offset: FloatArray) -> FloatArray:
    # Clipping only removes rounding from the change of units; the search respects the bounds.
    return np.clip(np.array(DEFAULT_PARAMETERS) + SCALE * offset, LOWER, UPPER)


def _warnings(params: FloatArray) -> tuple[str, ...]:
    if (np.diff(params[:4]) < 0).any():
        return ("first stabilities are not ordered: expected w[0] <= w[1] <= w[2] <= w[3]",)
    return ()
