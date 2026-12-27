"""What the optimizer minimises: log loss plus a pull towards the default parameters."""
import numpy as np

from app.services.fsrs_core import DEFAULT_PARAMETERS
from research.fsrs.batch_model import BoolArray, FloatArray, Parameters, Predictor
from research.fsrs.dataset import ReviewDataset

DEFAULT_LAMBDA = 4.0
RECALL_MARGIN = 1e-6  # one certain but wrong prediction must not cost infinity

_DEFAULTS = np.array(DEFAULT_PARAMETERS)
_DEFAULTS.setflags(write=False)
# The size of an "ordinary" change of each parameter.
SCALE: FloatArray = np.maximum(0.5 * np.abs(_DEFAULTS), 0.05)
SCALE.setflags(write=False)

LOWER: FloatArray = np.array(
    [0.001] * 4 + [1, 0.001, 0.001, 0.001, 0, 0, 0.001, 0.001, 0.001, 0.001, 0, 0, 1, 0, 0, 0, 0.1]
)
# w[15] <= 1 and w[16] >= 1 keep the intervals ordered: Hard <= Good <= Easy.
UPPER: FloatArray = np.array(
    [100.0] * 4 + [10, 4, 4, 0.75, 4.5, 0.8, 3.5, 5, 0.25, 0.9, 4, 1, 6, 2, 2, 0.8, 0.8]
)
LOWER.setflags(write=False)
UPPER.setflags(write=False)

_STEP = 1e-6  # finite difference step, in units of SCALE


def summed_log_loss(recall: FloatArray, recalled: BoolArray) -> FloatArray:
    """Return the log loss summed over reviews, one value per row of ``recall``."""
    clipped = np.clip(recall, RECALL_MARGIN, 1 - RECALL_MARGIN)
    return -np.log(np.where(recalled, clipped, 1 - clipped)).sum(axis=-1)


def mean_log_loss(dataset: ReviewDataset, wanted: BoolArray, params: Parameters) -> float | None:
    """Return the reported metric, without penalty. None when there is nothing to score.

    ``wanted`` is normally ``dataset.scored_train`` or ``dataset.scored_test``.
    """
    predictor = Predictor(dataset, wanted)
    if predictor.size == 0:
        return None
    return float(summed_log_loss(predictor.predict(params), predictor.recalled) / predictor.size)


def penalty(params: Parameters) -> FloatArray:
    """Return the squared distance from the defaults in units of SCALE, one value per set."""
    return (((np.asarray(params, dtype=np.float64) - _DEFAULTS) / SCALE) ** 2).sum(axis=-1)


class Objective:
    """The training objective: ``(summed log loss + lam * penalty) / n``.

    Dividing the penalty by ``n`` makes it fade as reviews accumulate: a new learner stays near
    the defaults, a learner with a long history follows the data.
    """

    def __init__(self, dataset: ReviewDataset, lam: float = DEFAULT_LAMBDA) -> None:
        if not np.isfinite(lam) or lam < 0:
            raise ValueError("lam must be a finite number, 0 or more")
        self.lam = float(lam)
        self._predictor = Predictor(dataset, dataset.scored_train)

    @property
    def size(self) -> int:
        return self._predictor.size

    def log_loss(self, params: Parameters) -> float:
        """Return the mean training log loss, without penalty."""
        return float(self._log_loss(params))

    def value(self, params: Parameters) -> float:
        return float(self._value(params))

    def value_and_gradient(self, params: Parameters) -> tuple[float, FloatArray]:
        """Return the value and its forward differences, computed in one pass over the reviews.

        A step that would cross ``UPPER`` goes backwards instead.
        """
        w = np.array(params, dtype=np.float64)
        steps = _STEP * SCALE
        moved = np.where(w + steps <= UPPER, w + steps, w - steps)
        # Row 0 is w itself; row i + 1 has only parameter i moved.
        trials = np.vstack([w, np.where(np.eye(w.size, dtype=np.bool_), moved, w)])
        values = self._value(trials)
        return float(values[0]), (values[1:] - values[0]) / (moved - w)

    def _log_loss(self, params: Parameters) -> FloatArray:
        return summed_log_loss(self._predictor.predict(params), self._predictor.recalled) / self.size

    def _value(self, params: Parameters) -> FloatArray:
        return self._log_loss(params) + self.lam * penalty(params) / self.size
