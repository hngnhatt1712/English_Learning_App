"""FSRS and SM-2 simulation: reference numbers, invariants, validation and contract examples (contract 7.7)."""
import json
import random
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.main import app
from app.schemas.vocabulary import SrsRating
from app.services import memory_simulation_service as service
from app.services.fsrs_core import retrievability
from app.services.memory_simulation_service import RatedDay, simulate
from app.services.review_scheduler import CardState, plan_review
from app.services.spaced_repetition_service import SrsStateError
from tests.conftest import assert_envelope, assert_error

PATH = "/api/v1/flashcards/memory/simulate"
RATINGS: tuple[SrsRating, ...] = ("again", "hard", "good", "easy")
Steps = list[tuple[int, SrsRating]]
CONTRACT = Path(__file__).resolve().parents[2] / "docs/api/api-contract.md"
EXAMPLE: Steps = [(0, "good"), (2, "good"), (13, "again"), (13, "good")]
STEADY: Steps = [(0, "good"), (2, "good"), (13, "good"), (59, "good")]
FORGETFUL: Steps = [(0, "again"), (0, "good"), (1, "good"), (3, "again"), (3, "good"), (5, "good")]
ABSENT: Steps = [(0, "good"), (2, "good"), (43, "good")]
SM2_FIELDS = ("easeFactor", "intervalDays", "nextReviewDay")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: object())
    with TestClient(app) as test_client:
        yield test_client


def body(steps, target=0.9):
    return {"targetRetention": target, "reviews": [{"day": day, "rating": rating} for day, rating in steps]}


def run(client, steps, target=0.9):
    response = client.post(PATH, json=body(steps, target))
    assert response.status_code == 200, response.text
    assert_envelope(response.json())
    data = response.json()["data"]
    assert data["targetRetention"] == target
    for part in ("fsrs", "sm2"):
        assert [(item["day"], item["rating"]) for item in data[part]["reviews"]] == list(steps)
    return data


def column(data, part, field):
    return [item[field] for item in data[part]["reviews"]]


@pytest.mark.parametrize("target,intervals", [(0.8, [8, 36, 0, 5]), (0.9, [2, 11, 0, 2]), (0.95, [1, 4, 0, 1])])
def test_reference_example(client, target, intervals):
    data = run(client, EXAMPLE, target)
    assert column(data, "fsrs", "predictedRetrievability") == [None, 0.9095, 0.8998, 1.0]
    assert column(data, "fsrs", "stability") == [2.31, 10.96, 1.54, 1.57]
    assert column(data, "fsrs", "difficulty") == [2.12, 2.11, 7.39, 7.38]
    assert column(data, "fsrs", "intervalDays") == intervals
    assert column(data, "fsrs", "nextReviewDay") == [day + n for (day, _), n in zip(EXAMPLE, intervals)]


@pytest.mark.parametrize("target", [0.9, 0.95])
def test_reference_curve(client, target):
    segments = run(client, EXAMPLE, target)["fsrs"]["segments"]
    shape = [(s["startDay"], s["endDay"], len(s["points"]), s["points"][-1]["retrievability"]) for s in segments]
    assert shape == [(0, 2, 3, 0.9095), (2, 13, 12, 0.8998), (13, 27, 15, 0.7040)]
    recalls = [{point["day"]: point["retrievability"] for point in s["points"]} for s in segments]
    assert (recalls[0][1], recalls[1][8], recalls[2][20]) == (0.9468, 0.9359, 0.7717)
    assert [recall[s["startDay"]] for recall, s in zip(recalls, segments)] == [1.0] * 3


@pytest.mark.parametrize("target,intervals", [
    (0.8, [8, 36, 153, 365]), (0.85, [4, 21, 88, 310]), (0.9, [2, 11, 46, 163]), (0.95, [1, 4, 19, 66]),
])
def test_target_changes_only_the_fsrs_schedule(client, target, intervals):
    data, usual = run(client, STEADY, target), run(client, STEADY)
    assert column(data, "fsrs", "intervalDays") == intervals
    for field in ("predictedRetrievability", "stability", "difficulty"):
        assert column(data, "fsrs", field) == column(usual, "fsrs", field)
    # Only the length of the last segment follows the interval.
    assert data["fsrs"]["segments"][:-1] == usual["fsrs"]["segments"][:-1]
    assert data["fsrs"]["segments"][-1]["endDay"] == 59 + min(365, 2 * intervals[-1])
    assert data["sm2"] == usual["sm2"]


def test_long_segments_have_31_points(client):
    *_, middle, last = run(client, STEADY)["fsrs"]["segments"]
    for segment, start, end, known in ((middle, 13, 59, {36: 0.9406, 59: 0.9004}),
                                       (last, 59, 385, {222: 0.8999, 385: 0.8458})):
        points = {point["day"]: point["retrievability"] for point in segment["points"]}
        assert (segment["startDay"], segment["endDay"], len(segment["points"])) == (start, end, 31)
        assert {day: points[day] for day in known} == known


@pytest.mark.parametrize("steps,intervals,recalls,stabilities", [
    (STEADY, [2, 11, 46, 163], [None, 0.9095, 0.8998, 0.9004], [2.31, 10.96, 46.28, 162.86]),
    (FORGETFUL, [0, 1, 2, 0, 1, 2], [None, 1.0, 0.7809, 0.9007, 1.0, 0.7957], [0.21, 0.25, 2.02, 0.53, 0.58, 2.18]),
    (ABSENT, [2, 11, 89], [None, 0.9095, 0.7886], [2.31, 10.96, 88.9]),
])
def test_demo_scenarios(client, steps, intervals, recalls, stabilities):
    data = run(client, steps)
    assert column(data, "fsrs", "intervalDays") == intervals
    assert column(data, "fsrs", "predictedRetrievability") == recalls
    assert column(data, "fsrs", "stability") == stabilities
    if steps is ABSENT:
        assert column(data, "fsrs", "difficulty")[-1] == 2.1


def random_sequences(count=200) -> Iterator[tuple[Steps, float]]:
    rng = random.Random(20261224)
    for _ in range(count):
        longest = rng.choice([0, 1, 5, 40, 365])
        days = [0, *sorted(rng.randint(0, longest) for _ in range(rng.randint(0, 19)))]
        yield [(day, rng.choice(RATINGS)) for day in days], rng.choice([0.8, 0.85, 0.9, 0.95])


def test_random_sequences_keep_every_invariant():
    lengths = set()
    for steps, target in random_sequences():
        result = simulate([RatedDay(*step) for step in steps], target)
        assert len(result.fsrs) == len(result.sm2) == len(steps)
        lengths.add(len(steps))
        assert all(0 <= step.interval_days <= 365 and (step.interval_days == 0) == (step.rating == "again")
                   for step in result.fsrs)
        # The first rating of each later day, whose recall the curve before it must reach.
        firsts = [after for before, after in pairwise(result.fsrs) if after.day > before.day]
        assert len(result.segments) == len(firsts) + 1
        assert result.segments[0].start_day == 0
        for segment, after in zip(result.segments, [*firsts, None]):
            days, recalls = zip(*segment.points)
            assert (days[0], days[-1], recalls[0]) == (segment.start_day, segment.end_day, 1.0)
            assert len(days) == min(31, segment.end_day - segment.start_day + 1)
            assert all(a < b for a, b in pairwise(days)) and all(a >= b for a, b in pairwise(recalls))
            if after:
                assert (segment.end_day, recalls[-1]) == (after.day, after.predicted_r)
        assert all(a.end_day == b.start_day for a, b in pairwise(result.segments))
        last = result.fsrs[-1]
        assert result.segments[-1].end_day - last.day == min(365, max(14, 2 * last.interval_days))
    assert {1, 20} <= lengths


@pytest.mark.parametrize("algorithm", ["fsrs", "sm2"])
def test_simulation_equals_rating_a_real_card(algorithm):
    start = datetime(2026, 12, 26, 16, 30, tzinfo=timezone.utc)  # 23:30 in Vietnam.
    compared = 0
    for steps, _ in [(steps, 0.9) for steps in (EXAMPLE, STEADY, FORGETFUL, ABSENT)] + list(random_sequences()):
        result = simulate([RatedDay(*step) for step in steps], 0.9)
        card = CardState(0, 0, Decimal("2.5"), None, None, None)
        for index, (day, rating) in enumerate(steps):
            try:
                plan = plan_review(card, rating, start + timedelta(days=day), algorithm)
            except SrsStateError:
                assert algorithm == "sm2" and result.sm2[index].interval_days is None
                break
            if algorithm == "fsrs":
                step = result.fsrs[index]
                assert (step.stability, step.difficulty, step.predicted_r, step.interval_days) == (
                    plan.stability, plan.difficulty, plan.predicted_r, plan.interval_days)
            else:
                assert (result.sm2[index].ease_factor, result.sm2[index].interval_days) == (
                    plan.ease_factor, plan.interval_days)
            card = CardState(plan.repetition_count, plan.interval_days, plan.ease_factor, plan.last_reviewed_at,
                             plan.stability, plan.difficulty)
            compared += 1
    assert compared > 1500


@pytest.mark.parametrize("steps,segments", [
    pytest.param([(0, "good")], [(0, 14)], id="one"),
    pytest.param([(0, "hard")] * 20, [(0, 14)], id="same-day"),
    pytest.param([(min(365, 20 * n), "good") for n in range(20)], None, id="to-day-365"),
    pytest.param([(0, "easy")] * 13 + [(365, "good")], [(0, 365), (365, 730)], id="longest"),
])
def test_boundaries(client, steps, segments):
    shown = [(s["startDay"], s["endDay"]) for s in run(client, steps)["fsrs"]["segments"]]
    if segments is None:
        assert len(shown) == 20 and shown[-1][0] == 365
    else:
        assert shown == segments


@pytest.mark.parametrize("gap", [0, 19])
def test_sm2_out_of_range_is_null_and_not_an_error(client, gap):
    data = run(client, [(gap * n, "easy") for n in range(20)])
    reviews = data["sm2"]["reviews"]
    assert [tuple(item[field] for field in SM2_FIELDS) for item in reviews[10:]] == [(None, None, None)] * 10
    assert (reviews[9]["easeFactor"], reviews[9]["intervalDays"]) == (4.0, 703152)
    assert all(item["nextReviewDay"] == item["day"] + item["intervalDays"] for item in reviews[:10])
    for item in data["fsrs"]["reviews"]:
        assert item["stability"] and item["difficulty"] and 1 <= item["intervalDays"] <= 365


def test_sm2_stays_null_after_a_later_again(client):
    steps = [(0, "easy")] * 12 + [(1, "again"), (2, "good")]
    assert column(run(client, steps), "sm2", "intervalDays")[10:] == [None] * 4


@pytest.mark.parametrize("error", [ValueError, OverflowError, TypeError])
def test_other_sm2_errors_are_not_hidden(monkeypatch, error):
    def broken(**_kwargs):
        raise error("bug")

    monkeypatch.setattr(service, "calculate_review", broken)
    with pytest.raises(error, match="bug"):
        simulate([RatedDay(0, "good")], 0.9)


def test_curve_uses_the_unrounded_state():
    result = simulate([RatedDay(*step) for step in EXAMPLE], 0.9)
    assert result.segments[1].points[-1] == (13, retrievability(11, result.fsrs[1].stability))
    assert result.fsrs[1].stability != round(result.fsrs[1].stability, 2)


def test_result_does_not_depend_on_the_mode_or_on_repetition(client, monkeypatch):
    responses = []
    for mode in ("fsrs", "sm2", "fsrs"):
        monkeypatch.setattr(settings, "SRS_ALGORITHM", mode)
        responses.append(client.post(PATH, json=body(FORGETFUL, 0.85)).content)
    assert responses[0] == responses[1] == responses[2]


GOOD = {"day": 0, "rating": "good"}


@pytest.mark.parametrize("payload,field,code", [
    ({"targetRetention": 0.79, "reviews": [GOOD]}, "targetRetention", "MIN_VALUE"),
    ({"targetRetention": 0.96, "reviews": [GOOD]}, "targetRetention", "MAX_VALUE"),
    ({"targetRetention": float("nan"), "reviews": [GOOD]}, "targetRetention", "INVALID_VALUE"),
    ({"targetRetention": float("inf"), "reviews": [GOOD]}, "targetRetention", "INVALID_VALUE"),
    ({"targetRetention": "0.9", "reviews": [GOOD]}, "targetRetention", "INVALID_FORMAT"),
    ({"targetRetention": True, "reviews": [GOOD]}, "targetRetention", "INVALID_FORMAT"),
    ({"reviews": [GOOD]}, "targetRetention", "REQUIRED"),
    ({"targetRetention": 0.9}, "reviews", "REQUIRED"),
    ({"targetRetention": 0.9, "reviews": []}, "reviews", "MIN_LENGTH"),
    ({"targetRetention": 0.9, "reviews": [GOOD] * 21}, "reviews", "MAX_LENGTH"),
    ({"targetRetention": 0.9, "reviews": [GOOD], "userId": "x"}, "userId", "INVALID_VALUE"),
    ({"targetRetention": 0.9, "reviews": [{**GOOD, "note": "x"}]}, "reviews.0.note", "INVALID_VALUE"),
    ({"targetRetention": 0.9, "reviews": [{"day": 0, "rating": "ok"}]}, "reviews.0.rating", "INVALID_ENUM"),
    ({"targetRetention": 0.9, "reviews": [{"day": 0, "rating": 3}]}, "reviews.0.rating", "INVALID_ENUM"),
    ({"targetRetention": 0.9, "reviews": [{"rating": "good"}]}, "reviews.0.day", "REQUIRED"),
    *[({"targetRetention": 0.9, "reviews": [GOOD, {"day": day, "rating": "good"}]}, "reviews.1.day", code)
      for day, code in [("2", "INVALID_FORMAT"), (2.5, "INVALID_FORMAT"), (2.0, "INVALID_FORMAT"),
                        (True, "INVALID_FORMAT"), (None, "INVALID_FORMAT"), (-1, "MIN_VALUE"), (366, "MAX_VALUE"),
                        (10 ** 400, "MAX_VALUE")]],
    (body([(1, "good")]), "reviews.0.day", "INVALID_VALUE"),
    (body([(0, "good"), (5, "good"), (4, "good"), (1, "good")]), "reviews.2.day", "INVALID_VALUE"),
])
def test_invalid_requests(client, payload, field, code):
    # json.dumps writes NaN and Infinity, which the server must reject itself.
    response = client.post(PATH, content=json.dumps(payload), headers={"Content-Type": "application/json"})
    assert response.status_code == 422, response.text
    assert_error(response.json(), "validation-error", code)
    assert [(item["field"], item["code"]) for item in response.json()["error"]["errors"]] == [(field, code)]


def contract_section():
    text = CONTRACT.read_text(encoding="utf-8").split("**`POST /flashcards/memory/simulate`**", 1)[1]
    return text.split("### 7.8. Grammar", 1)[0]


def test_contract_json_examples_are_real_responses(client):
    request, response, overflow = (
        json.loads(block.split("```", 1)[0]) for block in contract_section().split("```json")[1:])
    assert request == body(EXAMPLE)
    data = client.post(PATH, json=request).json()["data"]
    for segment in data["fsrs"]["segments"]:  # The contract shows only both ends of each segment.
        segment["points"] = [segment["points"][0], segment["points"][-1]]
    assert data == response
    assert run(client, [(0, "easy")] * 20)["sm2"]["reviews"][9:11] == overflow


def test_contract_scenario_table_is_real(client):
    rows = [[cell.strip() for cell in line.strip("| ").split("|")] for line in contract_section().splitlines()
            if line.startswith(("| Nhớ tốt", "| Hay quên", "| Bỏ học"))]
    scenarios = {"Nhớ tốt": STEADY, "Hay quên": FORGETFUL, "Bỏ học 30 ngày": ABSENT}
    actual = []
    for name, steps in scenarios.items():
        data = run(client, steps)
        for fsrs, sm2 in zip(data["fsrs"]["reviews"], data["sm2"]["reviews"]):
            values = [*fsrs.values(), *(sm2[field] for field in SM2_FIELDS)]
            actual.append([name, *("null" if value is None else str(value) for value in values)])
    assert rows == actual


def test_openapi_describes_the_endpoint():
    spec = app.openapi()
    operation, schemas = spec["paths"][PATH]["post"], spec["components"]["schemas"]
    assert set(operation["responses"]) == {"200", "401", "422", "500"}
    assert operation["security"] == [{"BearerAuth": []}] and operation["summary"] and operation["description"]
    request = schemas["MemorySimulationRequest"]
    target, reviews = (request["properties"][name] for name in ("targetRetention", "reviews"))
    assert (target["minimum"], target["maximum"], reviews["minItems"], reviews["maxItems"]) == (0.8, 0.95, 1, 20)
    day = schemas["SimulationReviewRequest"]["properties"]["day"]
    assert (day["type"], day["minimum"], day["maximum"]) == ("integer", 0, 365)
    assert schemas["SimulationReviewRequest"]["properties"]["rating"]["enum"] == list(RATINGS)
    nullable = {"FsrsSimulatedReviewDto": {"predictedRetrievability"}, "Sm2SimulatedReviewDto": set(SM2_FIELDS)}
    for dto in ("MemorySimulationDto", "FsrsSimulationDto", "FsrsSimulatedReviewDto", "SimulationSegmentDto",
                "Sm2SimulationDto", "Sm2SimulatedReviewDto"):
        properties = schemas[dto]["properties"]
        assert set(schemas[dto]["required"]) == set(properties)
        assert {name for name, shape in properties.items() if "anyOf" in shape} == nullable.get(dto, set())
