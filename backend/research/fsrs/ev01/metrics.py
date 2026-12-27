"""Metrics per user and confidence intervals over users (plan B7 and B8)."""
from collections.abc import Sequence
from typing import Any

import numpy as np
from scipy.stats import rankdata

from research.fsrs.batch_model import FloatArray
from research.fsrs.dataset import BoolArray
from research.fsrs.objective import summed_log_loss

BINS = 10


def log_loss(recall: FloatArray, recalled: BoolArray) -> float:
    return float(summed_log_loss(recall, recalled) / recalled.size)


def auc(recall: FloatArray, recalled: BoolArray) -> float | None:
    """Return the chance that a remembered review got the higher prediction; ties count half."""
    positives = int(recalled.sum())
    negatives = recalled.size - positives
    if not positives or not negatives:
        return None
    ranks = rankdata(recall)[recalled].sum()
    return float((ranks - positives * (positives + 1) / 2) / (positives * negatives))


def calibration_bins(
    recall: FloatArray, recalled: BoolArray, weights: FloatArray | None = None,
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Cut the reviews, sorted by prediction, into ten groups of equal weight.

    Return the mean prediction, the observed recall rate and the weight of each group. Reviews
    with the same prediction share their mean outcome, so their order cannot matter.
    """
    weight = np.ones(recall.size) if weights is None else weights
    values, group = np.unique(recall, return_inverse=True)
    outcome = np.bincount(group, weight * recalled, values.size) / np.bincount(group, weight, values.size)
    by_recall = np.argsort(recall, kind="stable")
    weight, shared, predicted = weight[by_recall], outcome[group[by_recall]], recall[by_recall]
    middle = np.cumsum(weight) - weight / 2
    index = np.minimum((middle / weight.sum() * BINS).astype(np.int64), BINS - 1)
    total = np.bincount(index, weight, BINS)
    used = total > 0
    return (
        np.bincount(index, weight * predicted, BINS)[used] / total[used],
        np.bincount(index, weight * shared, BINS)[used] / total[used],
        total[used] / total.sum(),
    )


def calibration_error(recall: FloatArray, recalled: BoolArray) -> float:
    predicted, observed, share = calibration_bins(recall, recalled)
    return float((share * np.abs(predicted - observed)).sum())


def mean_interval(values: Sequence[float], *, seed: Sequence[int], resamples: int) -> dict[str, Any]:
    """Return the mean over users with a 95% percentile bootstrap that redraws whole users."""
    data = np.asarray(values, dtype=np.float64)
    drawn = np.random.default_rng(list(seed)).integers(0, data.size, (resamples, data.size))
    low, high = np.percentile(data[drawn].mean(axis=1), (2.5, 97.5))
    return {"users": int(data.size), "mean": float(data.mean()), "ci95": [float(low), float(high)]}


def compare(
    first: Sequence[float], second: Sequence[float], *, seed: Sequence[int], resamples: int,
) -> dict[str, Any]:
    """Compare two methods on the same users. Below zero means the first one has the lower loss."""
    change = np.asarray(first) - np.asarray(second)
    result = mean_interval(change.tolist(), seed=seed, resamples=resamples)
    low, high = result["ci95"]
    verdict = "better" if high < 0 else "worse" if low > 0 else "no clear difference"
    return result | {"firstBetterShare": float((change < 0).mean()), "verdict": verdict}
