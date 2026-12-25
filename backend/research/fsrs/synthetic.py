"""Simulated learners whose true parameters are known.

The data come from the FSRS formula itself. They can show that the optimizer works, never that
FSRS predicts real people better than another algorithm.
"""
import numpy as np

from app.services.fsrs_core import DEFAULT_PARAMETERS
from research.fsrs.batch_model import BatchModel, FloatArray
from research.fsrs.dataset import ReviewDataset, all_train
from research.fsrs.objective import LOWER, SCALE, UPPER

REVIEWS_PER_CARD = 10
DELAY_RANGE = (0.7, 2.0)  # reviews happen both earlier and later than planned
SAME_DAY_AFTER_AGAIN = 0.8
FIRST_RATING = (0.20, 0.15, 0.50, 0.15)  # Again, Hard, Good, Easy: no memory to test yet
RECALLED_RATING = (0.12, 0.75, 0.13)  # Hard, Good, Easy

# Each random stream has its own seed, so a longer training set never changes the test set.
_PARAMETERS, _TRAIN, _TEST = 0, 1, 2


def true_parameters(seed: int, learner: int, spread: float) -> FloatArray:
    """Draw a learner. ``spread`` is the usual distance from the defaults, in units of SCALE."""
    noise = _stream(seed, learner, _PARAMETERS).standard_normal(len(DEFAULT_PARAMETERS))
    return np.clip(np.array(DEFAULT_PARAMETERS) + SCALE * spread * noise, LOWER, UPPER)


def training_reviews(params: FloatArray, cards: int, *, seed: int, learner: int) -> ReviewDataset:
    return simulate(params, cards, _stream(seed, learner, _TRAIN))


def test_reviews(params: FloatArray, cards: int, *, seed: int, learner: int) -> ReviewDataset:
    return simulate(params, cards, _stream(seed, learner, _TEST))


def first_cards(dataset: ReviewDataset, cards: int) -> ReviewDataset:
    """Return the history the learner had when only the first ``cards`` cards existed."""
    return all_train(dataset.elapsed_days[:cards], dataset.rating[:cards], dataset.valid[:cards])


def simulate(
    params: FloatArray, cards: int, rng: np.random.Generator, *, reviews: int = REVIEWS_PER_CARD,
) -> ReviewDataset:
    """Simulate ``cards`` cards. The app plans with the defaults; memory follows ``params``."""
    learner, planner = BatchModel(params), BatchModel(DEFAULT_PARAMETERS)
    elapsed_days = np.zeros((cards, reviews), dtype=np.int64)
    rating = np.empty((cards, reviews), dtype=np.int64)
    rating[:, 0] = rng.choice(4, size=cards, p=FIRST_RATING) + 1
    true_s, true_d = learner.first(rating[:, 0])
    planned_s, planned_d = planner.first(rating[:, 0])
    for position in range(1, reviews):
        # At 90% target retention the planned interval is S itself.
        planned = np.rint(planned_s * rng.uniform(*DELAY_RANGE, size=cards))
        days = np.maximum(planned, 1).astype(np.int64)
        same_day = (rating[:, position - 1] == 1) & (rng.random(cards) < SAME_DAY_AFTER_AGAIN)
        days[same_day] = 0
        true_r = learner.recall(days, true_s)
        remembered = rng.random(cards) < true_r
        grade = np.where(remembered, rng.choice(3, size=cards, p=RECALLED_RATING) + 2, 1)
        true_s, true_d = learner.after(true_s, true_d, true_r, days, grade)
        planned_s, planned_d = planner.after(
            planned_s, planned_d, planner.recall(days, planned_s), days, grade
        )
        elapsed_days[:, position], rating[:, position] = days, grade
    return all_train(elapsed_days, rating, np.ones((cards, reviews), dtype=np.bool_))


def _stream(seed: int, learner: int, purpose: int) -> np.random.Generator:
    return np.random.default_rng([seed, learner, purpose])
