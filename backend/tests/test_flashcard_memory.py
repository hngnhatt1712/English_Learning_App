"""Memory level, interval preview and forgetting curve for reading, without a database (contract 9.4.5)."""
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import pairwise
from uuid import UUID

import pytest

from app.main import app
from app.models import UserVocabularyProgress
from app.schemas.flashcard import MemoryStateDto
from app.services import flashcard_memory, fsrs_core
from app.services.flashcard_memory import (
    elapsed_days,
    forgetting_curve,
    rated_card_memory,
    read_card_memory,
)
from app.services.review_scheduler import CardState, SrsAlgorithm, plan_review

START = datetime(2026, 12, 26, 13, tzinfo=timezone.utc)  # 20:00 in Vietnam
WORD_ID = UUID(int=7)
RATINGS = ("again", "hard", "good", "easy")


def make_card(**values):
    row = UserVocabularyProgress(vocabulary_id=WORD_ID, repetition_count=0, interval=0, ease_factor=Decimal("2.5"))
    for name, value in values.items():
        setattr(row, name, value)
    return row


def play(*steps):
    """Rate a new card on the given days and return the stored row."""
    row = make_card()
    for day, rating in steps:
        plan = plan_review(CardState.from_progress(row), rating, START + timedelta(days=day), "fsrs")
        row = make_card(repetition_count=plan.repetition_count, interval=plan.interval_days,
                        ease_factor=plan.ease_factor, last_reviewed=plan.last_reviewed_at,
                        stability=plan.stability, difficulty=plan.difficulty)
    return row


def sm2_card(ease="2.5", interval=6, count=2):
    return make_card(repetition_count=count, interval=interval, ease_factor=Decimal(ease), last_reviewed=START)


def read(row, days=0, algorithm: SrsAlgorithm = "fsrs"):
    return read_card_memory(row, (row.last_reviewed or START) + timedelta(days=days), algorithm)


def curve_of(row, days, interval=None):
    state = read(row, days).state
    assert state is not None
    return forgetting_curve(state, row.interval if interval is None else interval, days)


def preview(memory):
    shown = memory.interval_preview
    return None if shown is None else tuple(getattr(shown, rating) for rating in RATINGS)


CARD_A = play((0, "good"), (2, "good"))
CARD_B = play((0, "good"))
CARD_C = play((0, "good"), (2, "good"), (13, "again"))


@pytest.mark.parametrize("row,days,recall,level,intervals,last_day", [
    pytest.param(CARD_A, 0, 1.0, "strong", (0, 11, 11, 17), 22, id="A-0"),
    pytest.param(CARD_A, 5, 0.9446, "strong", (0, 22, 30, 47), 22, id="A-5"),
    pytest.param(CARD_A, 11, 0.8998, "fair", (0, 32, 46, 77), 22, id="A-11"),
    pytest.param(CARD_A, 22, 0.8456, "fair", (0, 44, 67, 115), 29, id="A-22"),
    pytest.param(CARD_A, 60, 0.7517, "fair", (0, 67, 104, 185), 67, id="A-60"),
    pytest.param(CARD_B, 2, 0.9095, "strong", (0, 8, 11, 19), 14, id="B-2"),
    pytest.param(CARD_B, 20, 0.7067, "fair", (0, 21, 33, 59), 27, id="B-20"),
    pytest.param(CARD_B, 25, 0.6850, "forgetting", (0, 22, 35, 64), 32, id="B-25"),
    pytest.param(CARD_C, 0, 1.0, "forgetting", (0, 2, 2, 3), 14, id="C-0"),
    pytest.param(CARD_C, 1, 0.9268, "forgetting", (0, 3, 4, 5), 14, id="C-1"),
    pytest.param(sm2_card(), 6, 0.9, "strong", (0, 11, 15, 23), 14, id="sm2-6"),
    pytest.param(sm2_card("2.0", 20), 25, 0.8840, "fair", (0, 34, 43, 64), 40, id="sm2-20"),
])
def test_reference_cards(row, days, recall, level, intervals, last_day):
    memory = read(row, days)
    assert (memory.retrievability, memory.memory_level, preview(memory)) == (recall, level, intervals)
    curve = curve_of(row, days)
    assert (curve[0].day, curve[0].retrievability, curve[-1].day) == (0, 1.0, last_day)


@pytest.mark.parametrize("row,s,d", [(CARD_A, 10.9643, 2.1112), (CARD_B, 2.3065, 2.1181), (CARD_C, 1.5383, 7.3922),
                                     (sm2_card(), 6.0, 7.2474), (sm2_card("2.0", 20), 20.0, 7.9426)])
def test_state_is_exact_inside_and_rounded_outside(row, s, d):
    memory = read(row)
    assert memory.state is not None
    assert (memory.state.stability, memory.state.difficulty) == pytest.approx((s, d), abs=1e-3)
    assert memory.memory == MemoryStateDto(stability=round(s, 2), difficulty=round(d, 2), retrievability=1.0)


def test_new_card():
    memory = read(make_card())
    assert (memory.memory, memory.retrievability, memory.memory_level) == (None, None, "not_reviewed")
    assert preview(memory) == (0, 1, 2, 8)


@pytest.mark.parametrize("recall,shown,level", [
    (0.89996, 0.9, "strong"), (0.89994, 0.8999, "fair"), (0.69996, 0.7, "fair"), (0.69994, 0.6999, "forgetting"),
])
def test_level_uses_the_rounded_recall(monkeypatch, recall, shown, level):
    monkeypatch.setattr(fsrs_core, "retrievability", lambda *_args, **_kwargs: recall)
    memory = read(CARD_A, 5)
    assert (memory.retrievability, memory.memory_level) == (shown, level)


@pytest.mark.parametrize("steps,level", [
    ([(0, "again")], "forgetting"), ([(0, "again"), (0, "good")], "strong"), ([(0, "again"), (0, "easy")], "strong"),
    ([(0, "good"), (2, "hard")], "strong"),
    # "hard" never raises the repetition count, yet it is not a lapse (H2).
    ([(0, "again"), (0, "hard")], "strong"), ([(0, "hard")], "strong"),
    ([(0, "good"), (0, "again")], "forgetting"), ([(0, "good"), (2, "good"), (13, "again"), (13, "hard")], "strong"),
])
def test_level_right_after_rating_matches_the_next_read(steps, level):
    *before, (day, rating) = steps
    row = play(*before) if before else make_card()
    plan = plan_review(CardState.from_progress(row), rating, START + timedelta(days=day), "fsrs")
    rated, stored = rated_card_memory(plan), read(play(*steps))
    assert (rated.memory, rated.memory_level) == (stored.memory, stored.memory_level)
    assert (rated.memory_level, rated.retrievability) == (level, 1.0)


@pytest.mark.parametrize("steps,days,stability,interval,recall,level", [
    ([(0, "hard")], 0, 1.2931, 1, 1.0, "strong"),
    ([(0, "again"), (0, "hard")], 0, 0.2120, 1, 1.0, "strong"),
    ([(0, "again"), (0, "hard")], 1, 0.2120, 1, 0.7662, "fair"),
    ([(0, "again"), (0, "hard")], 2, 0.2120, 1, 0.6985, "forgetting"),
    ([(0, "good"), (0, "again")], 0, 0.7751, 0, 1.0, "forgetting"),
])
def test_only_again_marks_a_card_as_just_forgotten(steps, days, stability, interval, recall, level):
    row = play(*steps)
    memory = read(row, days)
    assert memory.state is not None
    assert (round(memory.state.stability, 4), row.interval) == (stability, interval)
    assert (memory.retrievability, memory.memory_level) == (recall, level)


def test_unconverted_sm2_card_is_recognised_by_its_count():
    assert read(sm2_card("2.3", 1, count=0)).memory_level == "forgetting"
    assert read(sm2_card("2.5", 1, count=1)).memory_level == "strong"


@pytest.mark.parametrize("row,intervals", [
    (make_card(), (1, 1, 1, 1)), (sm2_card(), (1, 7, 15, 20)), (CARD_A, (1, 13, 28, 36)), (CARD_C, (1, 1, 1, 1)),
])
def test_sm2_mode_only_has_a_preview(row, intervals):
    memory = read(row, 3, "sm2")
    assert (memory.memory, memory.memory_level, memory.state) == (None, None, None)
    assert preview(memory) == intervals
    plan = plan_review(CardState.from_progress(row), "good", START + timedelta(days=99), "sm2")
    assert rated_card_memory(plan) == flashcard_memory.CardMemory()


@pytest.mark.parametrize("algorithm", ["fsrs", "sm2"])
def test_clock_backwards_counts_as_the_day_of_the_last_review(algorithm):
    earlier = START - timedelta(days=30)
    assert read_card_memory(CARD_A, earlier, algorithm) == read(CARD_A, 0, algorithm)
    assert elapsed_days(START, earlier) == 0
    # 20:00 to 00:30 in Vietnam is one calendar day.
    assert elapsed_days(START, START + timedelta(hours=4, minutes=30)) == 1


def test_smallest_stability_is_shown_as_zero():
    memory = read(make_card(repetition_count=1, interval=1, last_reviewed=START, stability=0.001, difficulty=10.0), 1)
    assert memory.memory is not None and memory.memory.stability == 0.0
    assert 0 < memory.memory.retrievability < 1


@pytest.mark.parametrize("values", [
    pytest.param({"stability": 5.0, "difficulty": 5.0}, id="state-without-review"),
    pytest.param({"last_reviewed": START, "stability": 5.0}, id="stability-only"),
    pytest.param({"last_reviewed": START, "stability": 1e9, "difficulty": 5.0}, id="stability-out-of-range"),
    pytest.param({"repetition_count": 2147483647}, id="count-overflow"),
    pytest.param({"last_reviewed": START.replace(tzinfo=None)}, id="naive-date"),
])
def test_unusable_card_is_empty_and_logged_once(caplog, values):
    with caplog.at_level(logging.DEBUG):
        assert read_card_memory(make_card(**values), START, "fsrs") == flashcard_memory.CardMemory()
    [record] = caplog.records
    assert (record.name, record.levelname, record.exc_info) == (flashcard_memory.__name__, "WARNING", None)
    assert record.getMessage().endswith(f"vocabulary {WORD_ID}")


@pytest.mark.parametrize("error", [ValueError, TypeError, RuntimeError, ZeroDivisionError])
def test_programming_errors_are_not_hidden(monkeypatch, error):
    def broken(*_args):
        raise error("bug")

    monkeypatch.setattr(flashcard_memory, "plan_review", broken)
    with pytest.raises(error, match="bug"):
        read(CARD_A)


def test_curve_values():
    curve = curve_of(CARD_A, 5)
    assert [point.day for point in curve] == list(range(23))
    assert [curve[day].retrievability for day in (0, 1, 5, 11, 22)] == [1.0, 0.9869, 0.9446, 0.8998, 0.8456]


def test_every_curve_length_is_strictly_increasing_with_both_ends():
    for end in range(1, 731):
        for most in (61, 31):
            days = flashcard_memory.curve_days(end, most)
            assert (days[0], days[-1], len(days)) == (0, end, min(most, end + 1))
            assert all(a < b for a, b in pairwise(days))


@pytest.mark.parametrize("interval,elapsed,last", [
    (0, 0, 14), (7, 0, 14), (8, 0, 16), (1, 7, 14), (1, 8, 15), (364, 0, 728), (365, 0, 730), (5000, 0, 730),
    (1, 722, 729), (1, 723, 730), (1, 724, 730), (1, 4000, 730),
])
def test_curve_end(interval, elapsed, last):
    assert curve_of(CARD_A, elapsed, interval)[-1].day == last


def test_openapi_documents_nullable_always_present_fields():
    schemas = app.openapi()["components"]["schemas"]
    level = {"type": "string", "enum": ["not_reviewed", "forgetting", "fair", "strong"]}
    number, integer, moment = {"type": "number"}, {"type": "integer"}, {"type": "string", "format": "date-time"}
    state, intervals = ({"$ref": f"#/components/schemas/{name}"} for name in ("MemoryStateDto", "IntervalPreviewDto"))
    for dto, nullable in {
        "FlashcardLibraryItemDto": {"intervalDays": integer, "retrievability": number, "memoryLevel": level},
        "FlashcardDto": {"retrievability": number, "memoryLevel": level, "intervalPreview": intervals},
        "FlashcardReviewResultDto": {"memory": state, "memoryLevel": level},
        "FlashcardMemoryDto": {"memory": state, "memoryLevel": level, "lastReviewedAt": moment, "nextReviewAt": moment,
                               "elapsedDays": integer, "intervalDays": integer},
        "ReviewHistoryItemDto": {"elapsedDays": integer, "predictedRetrievability": number},
        "MemoryStateDto": {}, "IntervalPreviewDto": {}, "MemoryCurvePointDto": {},
    }.items():
        properties = schemas[dto]["properties"]
        assert set(schemas[dto]["required"]) == set(properties)
        for field, shape in nullable.items():
            options = [{k: v for k, v in option.items() if k != "title"} for option in properties[field]["anyOf"]]
            assert options == [shape, {"type": "null"}], (dto, field)
    assert set(schemas["MemoryStateDto"]["properties"]) == {"stability", "difficulty", "retrievability"}
    assert set(schemas["IntervalPreviewDto"]["properties"]) == set(RATINGS)
    assert schemas["ReviewHistoryItemDto"]["properties"]["rating"]["enum"] == list(RATINGS)

    operation = app.openapi()["paths"]["/api/v1/flashcards/{vocabularyId}/memory"]["get"]
    assert set(operation["responses"]) == {"200", "401", "404", "422", "500"}
    assert operation["security"] == [{"BearerAuth": []}] and operation["summary"]
    [parameter] = operation["parameters"]
    assert (parameter["name"], parameter["in"], parameter["schema"]["format"]) == ("vocabularyId", "path", "uuid")
