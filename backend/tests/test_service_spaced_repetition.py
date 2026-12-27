from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext

import pytest

from app.services.spaced_repetition_service import SrsRating, SrsStateError, calculate_review

REVIEWED_AT = datetime(2026, 10, 4, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "rating, repetitions, days, ease, expected",
    [
        ("again", 0, 0, "2.5", (0, 1, "2.3", "learning")),
        ("hard", 0, 0, "2.5", (0, 1, "2.35", "learning")),
        ("good", 0, 0, "2.5", (1, 1, "2.5", "learning")),
        ("easy", 0, 0, "2.5", (1, 1, "2.65", "learning")),
        ("good", 1, 1, "2.5", (2, 6, "2.5", "review")),
        ("easy", 1, 1, "2.5", (2, 6, "2.65", "review")),
        ("again", 4, 35, "1.4", (0, 1, "1.3", "learning")),
        ("hard", 3, 12, "1.4", (3, 14, "1.3", "review")),
        ("hard", 3, 13, "2.5", (3, 16, "2.35", "review")),
        ("good", 2, 5, "1.3", (3, 7, "1.3", "review")),  # 6.5 rounds up
        ("easy", 2, 2, "2.5", (3, 7, "2.65", "review")),  # 2 × 2.5 × 1.3
        ("easy", 2, 10, "2.5", (3, 33, "2.65", "mastered")),
        ("good", 3, 8, "2.5", (4, 20, "2.5", "review")),
        ("good", 3, 10, "2.1", (4, 21, "2.1", "mastered")),
        ("hard", 1, 18, "2.5", (1, 22, "2.35", "mastered")),
    ],
)
def test_rating_transition(rating, repetitions, days, ease, expected):
    result = calculate_review(
        repetition_count=repetitions, interval_days=days, ease_factor=Decimal(ease),
        rating=rating, reviewed_at=REVIEWED_AT,
    )
    count, interval, factor, status = expected
    assert (result.repetition_count, result.interval_days, result.ease_factor, result.status) == (
        count, interval, Decimal(factor), status,
    )
    assert result.last_reviewed_at == REVIEWED_AT
    midnight_utc = datetime(2026, 10, 3, 17, tzinfo=timezone.utc)
    assert result.next_review_at == midnight_utc + timedelta(days=interval)


@pytest.mark.parametrize(
    "instant, expected_due",
    [
        ("2026-10-04T16:59:59.999999+00:00", "2026-10-09T17:00:00+00:00"),
        ("2026-10-05T00:00:00+07:00", "2026-10-10T17:00:00+00:00"),
        ("2026-10-04T17:00:00.000001+00:00", "2026-10-10T17:00:00+00:00"),
    ],
)
def test_schedule_from_vietnam_calendar_date(instant, expected_due):
    reviewed_at = datetime.fromisoformat(instant)
    result = calculate_review(
        repetition_count=1, interval_days=1, ease_factor=Decimal("2.5"),
        rating="good", reviewed_at=reviewed_at,
    )
    assert result.next_review_at == datetime.fromisoformat(expected_due)
    assert result.last_reviewed_at == reviewed_at
    assert result.last_reviewed_at.tzinfo is timezone.utc
    assert result.next_review_at.tzinfo is timezone.utc


def test_repeated_ratings_in_one_day_keep_the_latest_review_including_again():
    count, interval, ease = 0, 0, Decimal("2.5")
    steps: list[tuple[SrsRating, int, int, str]] = [
        ("good", 1, 1, "2.5"), ("good", 2, 6, "2.5"), ("easy", 3, 20, "2.65"),
        ("again", 0, 1, "2.45"), ("good", 1, 1, "2.45"),
    ]
    for minute, (rating, expected_count, expected_interval, expected_ease) in enumerate(steps):
        instant = REVIEWED_AT + timedelta(minutes=minute)
        result = calculate_review(
            repetition_count=count, interval_days=interval, ease_factor=ease,
            rating=rating, reviewed_at=instant,
        )
        count, interval, ease = result.repetition_count, result.interval_days, result.ease_factor
        assert (count, interval, ease) == (expected_count, expected_interval, Decimal(expected_ease))
        assert result.last_reviewed_at == instant


def test_naive_review_time_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        calculate_review(
            repetition_count=0, interval_days=0, ease_factor=Decimal("2.5"),
            rating="good", reviewed_at=REVIEWED_AT.replace(tzinfo=None),
        )


@pytest.mark.parametrize("last", [None, REVIEWED_AT - timedelta(microseconds=1),
                                 REVIEWED_AT, REVIEWED_AT.astimezone(timezone(timedelta(hours=7)))])
def test_clock_null_after_equal_and_same_instant_offset_are_valid(last):
    result = calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal("2.5"),
                              rating="good", reviewed_at=REVIEWED_AT, last_reviewed_at=last)
    assert result.last_reviewed_at == REVIEWED_AT and result.repetition_count == 1


def test_clock_one_microsecond_back_is_a_server_state_error():
    with pytest.raises(SrsStateError, match="backwards"):
        calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal("2.5"),
                         rating="good", reviewed_at=REVIEWED_AT,
                         last_reviewed_at=REVIEWED_AT + timedelta(microseconds=1))


@pytest.mark.parametrize("rating,count,interval", [
    ("good", 2147483647, 1), ("easy", 2147483647, 1),
    ("hard", 2, 2147483647), ("good", 2, 2147483647), ("easy", 2, 2147483647),
])
def test_predicted_integer_overflow_is_rejected(rating, count, interval):
    with pytest.raises(SrsStateError, match="INTEGER"):
        calculate_review(repetition_count=count, interval_days=interval, ease_factor=Decimal("2.5"),
                         rating=rating, reviewed_at=REVIEWED_AT)


@pytest.mark.parametrize("ease", ["NaN", "sNaN", "Infinity", "-Infinity", "1.29", "1e309"])
def test_nonfinite_below_minimum_or_unserializable_ease_is_rejected(ease):
    with pytest.raises(SrsStateError):
        calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal(ease),
                         rating="good", reviewed_at=REVIEWED_AT)


def test_numeric_scale_limit_is_storage_derived_and_is_not_silently_rounded():
    # This boundary cannot be inserted as a valid legacy row in the current DB.
    invalid = Decimal("1.3" + "0" * 16382 + "1")
    with pytest.raises(SrsStateError, match="NUMERIC"):
        calculate_review(repetition_count=0, interval_days=0, ease_factor=invalid,
                         rating="good", reviewed_at=REVIEWED_AT)


@pytest.mark.parametrize("rating,expected_count", [("again", 0), ("hard", 2147483647)])
def test_integer_maximum_is_allowed_when_the_rating_does_not_increment_it(rating, expected_count):
    result = calculate_review(repetition_count=2147483647, interval_days=1, ease_factor=Decimal("2.5"),
                              rating=rating, reviewed_at=REVIEWED_AT)
    assert result.repetition_count == expected_count and result.interval_days == 1


def test_increment_to_integer_maximum_is_valid():
    result = calculate_review(repetition_count=2147483646, interval_days=1, ease_factor=Decimal("1.3"),
                              rating="good", reviewed_at=REVIEWED_AT)
    assert result.repetition_count == 2147483647 and result.interval_days == 1


def test_large_finite_numeric_ease_keeps_the_exact_increment_without_an_arbitrary_cap():
    result = calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal("1e308"),
                              rating="easy", reviewed_at=REVIEWED_AT)
    expected = Decimal("1" + "0" * 308 + ".15")
    assert result.ease_factor == expected and result.interval_days == 1


def test_high_precision_ease_does_not_round_a_value_below_the_half_up_boundary_to_a_tie():
    result = calculate_review(repetition_count=2, interval_days=1,
                              ease_factor=Decimal("2.4999999999999999999999999999999999"),
                              rating="good", reviewed_at=REVIEWED_AT)
    assert result.interval_days == 2


@pytest.mark.parametrize("interval", [3000000, 1000000000])
def test_datetime_or_timedelta_overflow_is_rejected(interval):
    with pytest.raises(SrsStateError, match="representation"):
        calculate_review(repetition_count=2, interval_days=interval, ease_factor=Decimal("1.3"),
                         rating="good", reviewed_at=REVIEWED_AT)


def test_last_supported_python_calendar_date_is_valid_but_the_following_day_is_not():
    result = calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal("2.5"),
                              rating="good", reviewed_at=datetime(9999, 12, 30, tzinfo=timezone.utc))
    assert result.next_review_at == datetime(9999, 12, 30, 17, tzinfo=timezone.utc)
    with pytest.raises(SrsStateError):
        calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal("2.5"),
                         rating="good", reviewed_at=datetime(9999, 12, 31, tzinfo=timezone.utc))


def test_decimal_arithmetic_failure_does_not_change_the_callers_context():
    with localcontext() as context:
        context.Emax = 2
        with pytest.raises(SrsStateError):
            calculate_review(repetition_count=0, interval_days=0, ease_factor=Decimal("1e308"),
                             rating="easy", reviewed_at=REVIEWED_AT)
        assert context.Emax == 2
