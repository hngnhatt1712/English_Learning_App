"""Simulated users in the layout of the real dataset. No row here comes from Anki."""
from pathlib import Path

import numpy as np

from research.fsrs import synthetic

USERS = 12
SMALL_USER_EVERY = 5  # these have too few reviews and must be replaced
SEED = 7


def write_fixture(folder: Path) -> None:
    """Write ``USERS`` files. Some rows are broken on purpose, so every filter has work to do."""
    for user in range(1, USERS + 1):
        write_user(folder, user, cards=30 if user % SMALL_USER_EVERY == 0 else 320)


def write_user(folder: Path, user: int, *, cards: int) -> Path:
    import pyarrow as arrow
    from pyarrow import parquet

    rng = np.random.default_rng([SEED, user])
    params = synthetic.true_parameters(SEED, user, 0.6)
    data = synthetic.training_reviews(params, cards, seed=SEED, learner=user)
    shape = data.valid.shape
    elapsed = data.elapsed_days.copy()
    elapsed[:, 0] = -1
    day = rng.integers(0, 200, cards)[:, None] + np.cumsum(data.elapsed_days, axis=1)
    card = np.repeat(np.arange(cards)[:, None], shape[1], axis=1)
    step = np.repeat(np.arange(shape[1])[None, :], cards, axis=0)
    rating = data.rating.copy()
    elapsed[0, 0] = 3  # the start of this card's history is missing
    elapsed[1, 5] = -1  # this card was reset
    rating[2, 4] = 0  # not a rating
    order = np.lexsort((step.ravel(), card.ravel(), day.ravel()))

    def column(values: np.ndarray) -> np.ndarray:
        return values.ravel()[order]

    path = folder / "revlogs" / f"user_id={user}" / "data.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    parquet.write_table(arrow.table({
        "card_id": column(card), "day_offset": column(day), "rating": column(rating),
        "state": column(np.where(step == 0, 0, 2)), "duration": column(np.full(shape, 5_000)),
        "elapsed_days": column(elapsed),
        "elapsed_seconds": column(np.where(elapsed < 0, -1, elapsed * 86_400)),
    }), path)
    return path
