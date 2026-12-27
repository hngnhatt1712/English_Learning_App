"""Authored Grammar data through the real validator, public mapper and grader."""
import copy
from collections import Counter

import pytest
from pydantic import TypeAdapter
from sqlalchemy.engine import make_url

from app.models import Question
from app.schemas.question import CheckAnswerDto
from app.schemas.question_payload import validate_payload
from app.seeds.grammar_content import LESSONS
from app.seeds.grammar_seed import SeedError, assert_target, build_dataset
from app.services.round_content import question_dto
from app.services.round_service import grade_question

DATA = build_dataset()


def test_manifest_counts_placement_ids_and_original_specs_are_stable():
    before = copy.deepcopy(LESSONS)
    assert DATA == build_dataset()
    assert before == LESSONS
    assert len(DATA.lessons) == 6 and len(DATA.questions) == 90
    assert Counter(q["purpose"] for q in DATA.questions) == {"practice": 30, "quiz": 60}
    assert Counter(q["type"] for q in DATA.questions) == {
        "multiple_choice": 18, "sentence_completion": 18, "sentence_correction": 18, "fill_blank": 36,
    }
    assert Counter(q["payload"]["correctOptionId"] for q in DATA.questions if q["type"] != "fill_blank") == {
        "o1": 18, "o2": 18, "o3": 18,
    }
    for lesson in DATA.lessons:
        rows = [q for q in DATA.questions if q["grammar_lesson_id"] == lesson["id"]]
        assert Counter(q["purpose"] for q in rows) == {"practice": 5, "quiz": 10}


def assert_public(value):
    if isinstance(value, dict):
        assert all(not key.startswith(("correct", "accepted")) and key not in {"explanation", "isCorrect", "payload"}
                   for key in value)
        for child in value.values():
            assert_public(child)
    elif isinstance(value, list):
        for child in value:
            assert_public(child)


@pytest.mark.parametrize("row", DATA.questions, ids=lambda r: str(r["id"]))
def test_every_authored_payload_maps_to_public_dto_without_answer_leaks(row):
    original = copy.deepcopy(row)
    dto = question_dto(Question(**row), validate_payload(row["type"], row["payload"]), 1, {})
    assert dto.type == row["type"]
    assert_public(dto.model_dump(mode="json", by_alias=True))
    assert row == original
    assert row["source"] == "grammar" and row["activity_id"] is None and row["topic_id"] is None
    assert row["image_url"] is None and row["audio_url"] is None


@pytest.mark.parametrize("row", DATA.questions, ids=lambda r: str(r["id"]))
def test_grading_helper_accepts_every_authored_answer_and_rejects_every_wrong_option(row):
    # Free grading helper only. Grammar route permissions/submit do not exist yet.
    payload = validate_payload(row["type"], row["payload"])
    if row["type"] == "fill_blank":
        answers = [{"type": "fill_blank", "text": "  " + answer.upper() + "  "}
                   for answer in row["payload"]["acceptedAnswers"]]
        wrong = {"type": "fill_blank", "text": "not-an-authored-answer"}
    else:
        correct_id = row["payload"]["correctOptionId"]
        answers = [{"type": row["type"], "optionId": correct_id}]
        wrong = {"type": row["type"], "optionId": next(o["id"] for o in row["payload"]["options"] if o["id"] != correct_id)}
    for answer in answers:
        result = grade_question(Question(**row), payload, TypeAdapter(CheckAnswerDto).validate_python(answer), "answer")
        assert result.is_correct and result.correct_answer.type == row["type"]
        assert result.explanation == row["explanation"]
    assert not grade_question(Question(**row), payload, TypeAdapter(CheckAnswerDto).validate_python(wrong), "answer").is_correct
    if row["type"] != "fill_blank":
        for option in row["payload"]["options"]:
            answer = TypeAdapter(CheckAnswerDto).validate_python({"type": row["type"], "optionId": option["id"]})
            result = grade_question(Question(**row), payload, answer, "answer")
            assert result.is_correct == (option["id"] == row["payload"]["correctOptionId"])
            assert result.correct_answer.type == row["type"] and result.explanation


@pytest.mark.parametrize("case", ["missing_lesson", "wrong_count", "blank_explanation", "html", "bad_answer", "duplicate_option", "bad_level"])
def test_invalid_manifest_is_rejected_before_any_database_action(case):
    data = copy.deepcopy(LESSONS)
    if case == "missing_lesson":
        data.pop()
    elif case == "wrong_count":
        data[0]["practice"].pop()
    elif case == "blank_explanation":
        data[0]["quiz"][0]["explanation"] = " "
    elif case == "html":
        data[0]["explanation"] = "<b>Unsafe</b>"
    elif case == "bad_answer":
        data[0]["quiz"][0]["payload"]["correctOptionId"] = "absent"
    elif case == "duplicate_option":
        data[0]["quiz"][0]["payload"]["options"][1]["id"] = "o1"
    else:
        data[0]["level_order"] = 3
    with pytest.raises(SeedError):
        build_dataset(data)


@pytest.mark.parametrize("environment,host,database", [("production", "127.0.0.1", "app"),
    ("development", "remote.example", "app"), ("development", "127.0.0.1", "app_prod")])
def test_non_dev_or_unverified_database_targets_are_rejected(environment, host, database):
    with pytest.raises(SeedError):
        assert_target(make_url(f"postgresql://{host}/{database}"), environment)
