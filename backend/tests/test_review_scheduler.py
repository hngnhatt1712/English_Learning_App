"""Rating plans for both algorithms, and the SRS_ALGORITHM setting; no database."""
import os
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import product
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services import review_scheduler
from app.services.fsrs_core import Rating
from app.services.review_scheduler import (
    CardState,
    SrsAlgorithm,
    current_memory_state,
    fsrs_status,
    plan_review,
)
from app.services.spaced_repetition_service import SrsStateError, calculate_review

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 12, 28, 13, tzinfo=timezone.utc)
NEW = CardState(0, 0, Decimal("2.5"), None, None, None)


def after(plan):
    return CardState(plan.repetition_count, plan.interval_days, plan.ease_factor, plan.last_reviewed_at,
                     plan.stability, plan.difficulty)


def reviewed(ease, interval, days, **changes):
    return replace(CardState(2, interval, Decimal(ease), NOW - timedelta(days=days), None, None), **changes)


def play(steps, algorithm: SrsAlgorithm = "fsrs"):
    card, plans = NEW, []
    for when, rating in steps:
        plans.append(plan_review(card, rating, when, algorithm))
        card = after(plans[-1])
    return plans


@pytest.mark.parametrize("ease,interval,days,rating,before,expected", [
    ("2.5", 6, 6, "good", (6.0, 7.2474, 0.9000), (15.0000, 7.2354, 15)),
    ("2.5", 6, 6, "again", (6.0, 7.2474, 0.9000), (1.0346, 9.0805, 0)),
    ("2.0", 20, 25, "good", (20.0, 7.9426, 0.8840), (43.3605, 7.9299, 43)),
    ("2.5", 1, 1, "good", (1.0, 8.2159, 0.9000), (2.5000, 8.2029, 3)),
])
def test_sm2_card_is_converted(ease, interval, days, rating, before, expected):
    plan = plan_review(reviewed(ease, interval, days), rating, NOW, "fsrs")
    assert (plan.stability_before, plan.difficulty_before, plan.predicted_r) == pytest.approx(before, abs=1e-3)
    assert (plan.stability, plan.difficulty) == pytest.approx(expected[:2], abs=1e-3)
    assert (plan.interval_days, plan.elapsed_days) == (expected[2], days)


def test_mastered_then_same_day_lapse_is_learning():
    day = datetime(2026, 12, 1, 9, tzinfo=VN)
    plans = play([(day, "good"), (day + timedelta(days=2), "good"), (day + timedelta(days=13), "good"),
                  (day + timedelta(days=59), "good"), (day + timedelta(days=59, hours=1), "again")])
    third, fourth, lapse = plans[2:]
    assert third.stability == pytest.approx(46.2802, abs=1e-3)
    assert (third.status, third.interval_days) == ("mastered", 46)
    assert fourth.stability == pytest.approx(162.8622, abs=1e-3)
    assert (fourth.status, fourth.interval_days) == ("mastered", 163)
    assert lapse.stability == pytest.approx(41.3581, abs=1e-3)
    assert (lapse.status, lapse.interval_days, lapse.repetition_count) == ("learning", 0, 0)
    assert lapse.next_review_at == datetime(2027, 1, 29, tzinfo=VN)


@pytest.mark.parametrize("rating,stability,count,expected", [
    (Rating.AGAIN, 500.0, 9, "learning"), (Rating.HARD, 21.0, 0, "mastered"),
    (Rating.GOOD, 20.999999, 2, "review"), (Rating.EASY, 20.999999, 1, "learning"),
])
def test_status_order(rating, stability, count, expected):
    assert fsrs_status(rating, stability, count) == expected


def test_sm2_plan_matches_the_existing_calculation():
    stored = reviewed("2.35", 6, 7, stability=8.5, difficulty=6.5)
    for rating, count, interval in product(("again", "hard", "good", "easy"), (0, 1, 2, 5), (0, 1, 6, 30)):
        card = replace(stored, repetition_count=count, interval_days=interval)
        plan = plan_review(card, rating, NOW, "sm2")
        expected = calculate_review(repetition_count=count, interval_days=interval, ease_factor=card.ease_factor,
                                    rating=rating, reviewed_at=NOW, last_reviewed_at=card.last_reviewed_at)
        for name in ("repetition_count", "interval_days", "ease_factor", "status", "last_reviewed_at", "next_review_at"):
            assert getattr(plan, name) == getattr(expected, name)
        assert (plan.stability, plan.difficulty, plan.predicted_r, plan.params_version) == (None,) * 4
        assert (plan.stability_before, plan.difficulty_before, plan.elapsed_days) == (8.5, 6.5, 7)


def test_ease_and_count_do_not_depend_on_the_algorithm():
    for ratings in product(("again", "hard", "good", "easy"), repeat=5):
        steps = [(NOW + timedelta(days=3 * i), rating) for i, rating in enumerate(ratings)]
        fsrs, sm2 = play(steps), play(steps, "sm2")
        assert [(p.ease_factor, p.repetition_count) for p in fsrs] == [(p.ease_factor, p.repetition_count) for p in sm2]


def test_large_sm2_values_do_not_overflow_fsrs():
    huge = reviewed("2.5", 2147483647, 10)
    with pytest.raises(SrsStateError):
        plan_review(huge, "good", NOW, "sm2")
    assert plan_review(huge, "good", NOW, "fsrs").interval_days == 365
    plan = plan_review(replace(NEW, ease_factor=Decimal("1e308")), "easy", NOW, "fsrs")
    assert plan.ease_factor == Decimal("1" + "0" * 308 + ".15")


@pytest.mark.parametrize("card,rating,now", [
    pytest.param(reviewed("2.5", 6, 0), "good", NOW - timedelta(microseconds=1), id="clock-backwards-same-day"),
    pytest.param(NEW, "good", NOW.replace(tzinfo=None), id="naive-clock"),
    pytest.param(replace(NEW, stability=5.0, difficulty=5.0), "good", NOW, id="state-without-review"),
    pytest.param(reviewed("2.5", 6, 6, stability=5.0), "good", NOW, id="stability-only"),
    pytest.param(reviewed("2.5", 6, 6, difficulty=5.0), "good", NOW, id="difficulty-only"),
    pytest.param(reviewed("2.5", 6, 6, stability=1e9, difficulty=5.0), "good", NOW, id="stability-out-of-range"),
    pytest.param(reviewed("2.5", 6, 6, stability=float("nan"), difficulty=5.0), "good", NOW, id="stability-nan"),
    pytest.param(reviewed("1.29", 6, 6), "good", NOW, id="ease-too-low"),
    pytest.param(replace(NEW, ease_factor=Decimal("NaN")), "good", NOW, id="ease-nan"),
    pytest.param(replace(NEW, ease_factor=Decimal("Infinity")), "good", NOW, id="ease-infinite"),
    pytest.param(replace(NEW, repetition_count=2147483647), "good", NOW, id="count-overflow"),
    pytest.param(NEW, "good", datetime(9999, 12, 31, tzinfo=timezone.utc), id="date-overflow"),
])
def test_unusable_state_is_one_error_type(card, rating, now):
    with pytest.raises(SrsStateError):
        plan_review(card, rating, now, "fsrs")


def test_only_value_errors_of_the_core_are_translated(monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("programming error")

    monkeypatch.setattr(review_scheduler.fsrs_core, "review", broken)
    with pytest.raises(RuntimeError):
        plan_review(NEW, "good", NOW, "fsrs")


def test_current_state_of_new_stored_and_unconverted_cards():
    assert current_memory_state(NEW) is None
    stored = current_memory_state(reviewed("2.5", 6, 6, stability=8.5, difficulty=6.5))
    assert stored is not None and (stored.stability, stored.difficulty) == (8.5, 6.5)
    converted = current_memory_state(reviewed("2.5", 6, 6))
    assert converted is not None and converted.stability == 6.0


def test_plan_is_immutable():
    plan = plan_review(NEW, "good", NOW, "fsrs")
    with pytest.raises(FrozenInstanceError):
        plan.interval_days = 9  # type: ignore[misc]


REQUIRED = {"DATABASE_URL": "postgresql+psycopg2://unused", "JWT_SECRET_KEY": "test-only", "ENV": "development"}


def make_settings(**values):
    return Settings(_env_file=None, **REQUIRED, **values)  # type: ignore[call-arg]


def test_setting_defaults_to_fsrs(monkeypatch):
    monkeypatch.delenv("SRS_ALGORITHM", raising=False)
    assert make_settings().SRS_ALGORITHM == "fsrs"
    monkeypatch.setenv("SRS_ALGORITHM", "sm2")
    assert make_settings().SRS_ALGORITHM == "sm2"


@pytest.mark.parametrize("value", ["", "FSRS", "sm-2", "fsrs6"])
def test_setting_rejects_other_values(monkeypatch, value):
    monkeypatch.setenv("SRS_ALGORITHM", value)
    with pytest.raises(ValidationError, match="SRS_ALGORITHM"):
        make_settings()


@pytest.mark.parametrize("value,starts", [("sm18", False), ("sm2", True)])
def test_app_startup_depends_on_a_valid_setting(value, starts):
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"], capture_output=True, text=True, timeout=60, check=False,
        cwd=Path(__file__).resolve().parents[1], env={**os.environ, "SRS_ALGORITHM": value},
    )
    assert (result.returncode == 0) is starts
    if not starts:
        assert "SRS_ALGORITHM" in result.stderr
