"""FSRS-6 core: reference values, py-fsrs parity, properties and input checks.

Needs requirements-dev.txt. A missing ``fsrs`` package must fail the parity test, not skip it.
"""
import ast
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.services import fsrs_core
from app.services.fsrs_core import (
    DEFAULT_PARAMETERS,
    MemoryState,
    Rating,
    elapsed_calendar_days,
    initial_state,
    interval_for_stability,
    next_state,
    preview_intervals,
    retrievability,
    review,
    state_from_sm2,
)

AGAIN, HARD, GOOD, EASY = Rating.AGAIN, Rating.HARD, Rating.GOOD, Rating.EASY
VN = ZoneInfo("Asia/Ho_Chi_Minh")
TOLERANCE = 1e-3
NAN, INF = float("nan"), float("inf")

SAMPLE_STATES = [
    MemoryState(stability, difficulty)
    for stability in (0.001, 0.212, 1.0, 2.3065, 10.0, 100.0, 5000.0, 36500.0)
    for difficulty in (1.0, 2.1181, 5.0, 7.38, 10.0)
]


def close(value: float) -> object:
    return pytest.approx(value, abs=TOLERANCE)


# --- Reference values -------------------------------------------------------

@pytest.mark.parametrize("rating, stability, difficulty, interval", [
    (AGAIN, 0.2120, 6.4133, 0),
    (HARD, 1.2931, 5.1122, 1),
    (GOOD, 2.3065, 2.1181, 2),
    (EASY, 8.2956, 1.0000, 8),
])
def test_first_review(rating, stability, difficulty, interval):
    outcome = review(None, 0, rating)
    assert outcome.state.stability == close(stability)
    assert outcome.state.difficulty == close(difficulty)
    assert outcome.predicted_retrievability is None
    assert outcome.interval_days == interval
    assert outcome.state == initial_state(rating)


# Each step: elapsed days, rating, R before, S, D, interval.
CHAINS = {
    "A: good five times on schedule": [
        (0, GOOD, None, 2.3065, 2.1181, 2),
        (2, GOOD, 0.9095, 10.9643, 2.1112, 11),
        (11, GOOD, 0.8998, 46.2802, 2.1043, 46),
        (46, GOOD, 0.9004, 162.8622, 2.0975, 163),
        (163, GOOD, 0.8999, 497.4472, 2.0906, 365),
    ],
    "B: forget, then relearn the same day": [
        (0, GOOD, None, 2.3065, 2.1181, 2),
        (2, GOOD, 0.9095, 10.9643, 2.1112, 11),
        (11, AGAIN, 0.8998, 1.5383, 7.3922, 0),
        (0, GOOD, 1.0000, 1.5712, 7.3801, 2),
        (2, GOOD, 0.8826, 4.9318, 7.3679, 5),
    ],
    "C: new word rated again, relearned the same day": [
        (0, AGAIN, None, 0.2120, 6.4133, 0),
        (0, GOOD, 1.0000, 0.2467, 6.4021, 1),
        (1, GOOD, 0.7809, 2.0215, 6.3909, 2),
    ],
}


@pytest.mark.parametrize("steps", CHAINS.values(), ids=CHAINS.keys())
def test_reference_chain(steps):
    state = None
    for elapsed, rating, recall, stability, difficulty, interval in steps:
        outcome = review(state, elapsed, rating)
        if recall is None:
            assert outcome.predicted_retrievability is None
        else:
            assert outcome.predicted_retrievability == close(recall)
        assert outcome.state.stability == close(stability)
        assert outcome.state.difficulty == close(difficulty)
        assert outcome.interval_days == interval
        state = outcome.state


def test_interval_cap_only_limits_the_schedule():
    state = None
    for elapsed in (0, 2, 11, 46, 163):
        state = review(state, elapsed, GOOD).state
    assert state is not None
    assert interval_for_stability(state.stability) == 365
    assert interval_for_stability(state.stability, max_interval_days=36500) == 497


def test_late_review():
    outcome = review(initial_state(GOOD), 10, GOOD)
    assert outcome.predicted_retrievability == close(0.7744)
    assert outcome.state.stability == close(25.1087)
    assert outcome.interval_days == 25


@pytest.mark.parametrize("target, days", [(0.95, 4), (0.90, 10), (0.85, 19), (0.80, 33)])
def test_interval_by_target_retention(target, days):
    assert interval_for_stability(10.0, target_retention=target) == days


@pytest.mark.parametrize("day, expected", [
    (0, 1.0000), (5, 0.9403), (10, 0.9000), (20, 0.8459), (30, 0.8094), (60, 0.7427),
])
def test_forgetting_curve(day, expected):
    assert retrievability(day, 10.0) == close(expected)


def test_reference_previews():
    assert preview_intervals(None, 0) == {AGAIN: 0, HARD: 1, GOOD: 2, EASY: 8}
    assert preview_intervals(initial_state(GOOD), 2) == {AGAIN: 0, HARD: 8, GOOD: 11, EASY: 19}


@pytest.mark.parametrize("ease, interval, stability, difficulty", [
    ("2.5", 1, 1.0, 8.2159),
    ("2.5", 6, 6.0, 7.2474),
    ("2.5", 15, 15.0, 6.6285),
    ("2.0", 20, 20.0, 7.9426),
    ("2.8", 40, 40.0, 4.8230),
    ("1.3", 6, 6.0, 10.0),
    ("1.3", 0, 0.2120, 6.4133),
    ("2.5", 0, 0.2120, 6.4133),
])
def test_state_from_sm2(ease, interval, stability, difficulty):
    state = state_from_sm2(Decimal(ease), interval)
    assert state.stability == close(stability)
    assert state.difficulty == close(difficulty)
    assert state_from_sm2(float(ease), interval) == state


def test_state_from_sm2_accepts_int_and_clamps_extremes():
    assert state_from_sm2(2, 20) == state_from_sm2(Decimal("2.0"), 20)
    huge = state_from_sm2(Decimal(1000000), 2**31 - 1)
    assert (huge.stability, huge.difficulty) == (36500.0, 1.0)


# --- Parity with py-fsrs ----------------------------------------------------

def test_matches_py_fsrs_on_random_chains():
    from fsrs import Card, Scheduler
    from fsrs import Rating as LibraryRating

    scheduler = Scheduler(
        learning_steps=(), relearning_steps=(), enable_fuzzing=False, maximum_interval=36500,
    )
    assert tuple(scheduler.parameters) == DEFAULT_PARAMETERS

    rng = random.Random(20261222)
    gaps = (0, 0, 1, 2, 3, 7, 15, 40, 100)
    worst, reviews, seen = 0.0, 0, set()
    for _ in range(2000):
        # A fixed UTC time of day makes 24-hour blocks equal to calendar days.
        now = datetime(2026, 1, 1, 5, tzinfo=timezone.utc)
        card, state = Card(), None
        for step in range(rng.randint(1, 12)):
            elapsed = 0 if step == 0 else rng.choice(gaps)
            rating = rng.choice(list(Rating))
            now += timedelta(days=elapsed)
            card, _ = scheduler.review_card(card, LibraryRating(int(rating)), now)
            state = review(state, elapsed, rating).state

            assert card.stability is not None and card.difficulty is not None
            worst = max(
                worst,
                abs(state.stability - card.stability) / card.stability,
                abs(state.difficulty - card.difficulty) / card.difficulty,
            )
            assert worst <= 1e-9
            assert interval_for_stability(state.stability, max_interval_days=36500) == (card.due - now).days
            reviews += 1
            seen.add((rating, "first" if step == 0 else "same-day" if elapsed == 0 else "later"))
    assert len(seen) == 12  # every rating on every formula branch
    print(f"py-fsrs parity: 2000 chains, {reviews} reviews, worst relative error {worst:.3e}")


# --- Properties -------------------------------------------------------------

@pytest.mark.parametrize("stability", [0.001, 1, 10, 365, 36500])
def test_curve_starts_at_one_and_strictly_decreases(stability):
    values = [retrievability(day, stability) for day in range(800)]
    assert values[0] == 1.0
    assert all(later < earlier for earlier, later in pairwise(values))
    assert values[-1] > 0


@pytest.mark.parametrize("stability", [1, 10, 365, 36500])
def test_recall_is_ninety_percent_after_stability_days(stability):
    assert retrievability(stability, stability) == pytest.approx(0.9, rel=1e-12)


@pytest.mark.parametrize("stability", [0.001, 0.5, 2.3065, 10.0, 100.0, 36500.0])
def test_higher_target_never_lengthens_the_interval(stability):
    days = [
        interval_for_stability(stability, target_retention=target / 100, max_interval_days=36500)
        for target in range(70, 100)
    ]
    assert days == sorted(days, reverse=True)
    assert days[-1] >= 1


@pytest.mark.parametrize("elapsed", [0, 1, 7, 100, 3650])
def test_interval_order_and_domain(elapsed):
    for state in SAMPLE_STATES:
        preview = preview_intervals(state, elapsed, max_interval_days=36500)
        assert preview[AGAIN] == 0
        assert 1 <= preview[HARD] <= preview[GOOD] <= preview[EASY] <= 36500


@pytest.mark.parametrize("rating", list(Rating))
@pytest.mark.parametrize("elapsed", [0, 1, 365])
def test_long_streaks_stay_in_domain(rating, elapsed):
    state = initial_state(rating)
    for _ in range(200):
        outcome = review(state, elapsed, rating)
        state = outcome.state
        assert 0.001 <= state.stability <= 36500
        assert 1 <= state.difficulty <= 10
        assert 0 <= outcome.interval_days <= 365


@pytest.mark.parametrize("target, cap", [(0.9, 365), (0.8, 30)])
def test_preview_equals_review(target, cap):
    cases = [(None, 0), *((state, elapsed) for state in SAMPLE_STATES for elapsed in (0, 1, 30))]
    for state, elapsed in cases:
        options = {"target_retention": target, "max_interval_days": cap}
        assert preview_intervals(state, elapsed, **options) == {
            rating: review(state, elapsed, rating, **options).interval_days for rating in Rating
        }


def test_input_state_is_not_mutated():
    state = MemoryState(10.0, 5.0)
    for rating in Rating:
        assert review(state, 3, rating).state != state
        next_state(state, 0, rating)
    preview_intervals(state, 3)
    assert state == MemoryState(10.0, 5.0)


def test_difficulty_changes_on_same_day_review():
    state = initial_state(GOOD)
    assert next_state(state, 0, AGAIN).difficulty > state.difficulty
    assert next_state(state, 0, EASY).difficulty < state.difficulty


# --- Calendar days ----------------------------------------------------------

def vn(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=VN)


@pytest.mark.parametrize("previous, current, days", [
    (vn(28, 20), vn(29, 8), 1),
    (vn(28, 23, 59), vn(29, 0, 1), 1),
    (vn(28, 0), vn(28, 23, 59), 0),
    (vn(28, 20), vn(28, 20), 0),
    # 16:59Z is still the 28th in Vietnam, 17:00Z is already the 29th.
    (datetime(2026, 12, 28, 16, 59, tzinfo=timezone.utc), datetime(2026, 12, 28, 17, tzinfo=timezone.utc), 1),
    (datetime(2026, 12, 28, 17, tzinfo=timezone.utc), datetime(2026, 12, 29, 16, 59, tzinfo=timezone.utc), 0),
    # Different offsets: 10:00-05:00 on the 28th is 22:00 on the 28th in Vietnam.
    (datetime(2026, 12, 28, 10, tzinfo=timezone(timedelta(hours=-5))), vn(29, 1), 1),
    (vn(28, 20), datetime(2027, 1, 7, 17, tzinfo=timezone.utc), 11),
])
def test_elapsed_calendar_days(previous, current, days):
    assert elapsed_calendar_days(previous, current) == days


def test_calendar_day_input_errors():
    naive = vn(28, 20).replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone-aware"):
        elapsed_calendar_days(naive, vn(29, 8))
    with pytest.raises(ValueError, match="timezone-aware"):
        elapsed_calendar_days(vn(28, 20), naive)
    with pytest.raises(ValueError, match="earlier"):
        elapsed_calendar_days(vn(28, 20), vn(28, 19, 59))


def test_timezone_matches_the_rest_of_the_app():
    from app.services.streak_service import APP_TIMEZONE

    assert fsrs_core._LOCAL_ZONE.key == APP_TIMEZONE


# --- Input checks -----------------------------------------------------------

@pytest.mark.parametrize("params", [
    (),
    DEFAULT_PARAMETERS[:20],
    (*DEFAULT_PARAMETERS, 0.1),
    (NAN, *DEFAULT_PARAMETERS[1:]),
    (*DEFAULT_PARAMETERS[:20], INF),
    (*DEFAULT_PARAMETERS[:20], 0.0),
    (*DEFAULT_PARAMETERS[:20], -0.1542),
])
def test_invalid_params(params):
    calls = [
        lambda: initial_state(GOOD, params=params),
        lambda: retrievability(1, 1.0, params=params),
        lambda: interval_for_stability(1.0, params=params),
        lambda: next_state(MemoryState(1.0, 5.0), 1, GOOD, params=params),
        lambda: state_from_sm2(2.5, 1, params=params),
    ]
    for call in calls:
        with pytest.raises(ValueError, match="params"):
            call()


def test_custom_valid_params_are_used():
    custom = [1.0, *DEFAULT_PARAMETERS[1:]]
    assert initial_state(AGAIN, params=custom).stability == 1.0


@pytest.mark.parametrize("value", [NAN, INF, -INF, -1.0, 0.0, 0.0009, 36500.1, True, "1"])
def test_invalid_stability(value):
    for call in (
        lambda: MemoryState(value, 5.0),
        lambda: retrievability(1, value),
        lambda: interval_for_stability(value),
    ):
        with pytest.raises(ValueError, match="stability"):
            call()


@pytest.mark.parametrize("value", [NAN, INF, -INF, 0.99, 10.01, True])
def test_invalid_difficulty(value):
    with pytest.raises(ValueError, match="difficulty"):
        MemoryState(1.0, value)


@pytest.mark.parametrize("value", [-1, 1.0, 1.5, True, False, NAN, "1", None])
def test_invalid_elapsed_days(value):
    state = MemoryState(1.0, 5.0)
    for call in (
        lambda: retrievability(value, 1.0),
        lambda: next_state(state, value, GOOD),
        lambda: review(state, value, GOOD),
        lambda: review(None, value, GOOD),
        lambda: preview_intervals(state, value),
    ):
        with pytest.raises(ValueError, match="elapsed_days"):
            call()


def test_first_review_requires_zero_elapsed_days():
    with pytest.raises(ValueError, match="first review"):
        review(None, 1, GOOD)


@pytest.mark.parametrize("value", [0, 1, 0.0, 1.0, -0.1, 1.1, NAN, INF, True])
def test_invalid_target_retention(value):
    with pytest.raises(ValueError, match="target_retention"):
        interval_for_stability(1.0, target_retention=value)
    # AGAIN ignores the computed interval but must still reject bad options.
    with pytest.raises(ValueError, match="target_retention"):
        review(None, 0, AGAIN, target_retention=value)


@pytest.mark.parametrize("value", [0, -1, 1.5, True])
def test_invalid_max_interval(value):
    with pytest.raises(ValueError, match="max_interval_days"):
        interval_for_stability(1.0, max_interval_days=value)


@pytest.mark.parametrize("value", [
    1.29, Decimal("1.2"), 0, -1, NAN, INF, Decimal("NaN"), Decimal("Infinity"), Decimal("1e400"), True, "2.5",
])
def test_invalid_ease_factor(value):
    for interval in (0, 1):
        with pytest.raises(ValueError, match="ease_factor"):
            state_from_sm2(value, interval)


@pytest.mark.parametrize("value", [-1, 1.0, True])
def test_invalid_sm2_interval(value):
    with pytest.raises(ValueError, match="interval_days"):
        state_from_sm2(2.5, value)


@pytest.mark.parametrize("value", [0, 5, -1, True, 3.0, "good", None])
def test_invalid_rating(value):
    for call in (
        lambda: initial_state(value),
        lambda: next_state(MemoryState(1.0, 5.0), 1, value),
        lambda: review(None, 0, value),
    ):
        with pytest.raises(ValueError, match="rating"):
            call()


# --- Boundary ---------------------------------------------------------------

def test_app_never_imports_the_fsrs_package():
    root = Path(fsrs_core.__file__).resolve().parents[1]
    files = sorted(root.rglob("*.py"))
    assert root.name == "app" and Path(fsrs_core.__file__).resolve() in files
    offenders = []
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            else:
                continue
            if any(name.split(".")[0] == "fsrs" for name in names):
                offenders.append(f"{path.relative_to(root)}:{node.lineno}")
    assert offenders == []
