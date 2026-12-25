"""Shared Grammar boundaries; no Grammar API or database access is enabled here."""
import copy
import json
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.core.errors import AppError, register_handlers
from app.models import Question
from app.schemas.question import CheckAnswerDto, QuestionResultDto, SubmitAnswerDto
from app.schemas.question_payload import validate_payload
from app.services.round_content import question_dto, stored_payload
from app.services.round_service import grade_question

CHOICE_TYPES = ("multiple_choice", "sentence_correction", "sentence_completion")
TYPES = (*CHOICE_TYPES, "fill_blank")


def question(kind, **changes):
    payload = {
        "options": [{"id": "right", "text": "goes"}, {"id": "wrong", "text": "go"}],
        "correctOptionId": "right",
    }
    if kind == "sentence_completion":
        payload["sentence"] = "She ___ to school every day."
    elif kind == "fill_blank":
        payload = {"sentence": "She ___ to school every day.", "wordBank": ["goes"],
                   "acceptedAnswers": ["goes", "walks"]}
    values = dict(id=uuid4(), type=kind, source="grammar", purpose="practice",
                  prompt="Choose or write the correct answer.", payload=payload,
                  explanation="Chủ ngữ she dùng động từ thêm -s.", image_url=None, audio_url=None)
    values.update(changes)
    return Question(**values)


def answer(kind, value):
    return TypeAdapter(CheckAnswerDto).validate_python({
        "type": kind, "text" if kind == "fill_blank" else "optionId": value,
    })


def grade(q, value):
    return grade_question(q, stored_payload(q), answer(q.type, value), "answer")


@pytest.mark.parametrize("kind", CHOICE_TYPES)
def test_choice_grading_and_feedback_round_trip(kind):
    q = question(kind)
    for option, expected in [("right", True), ("wrong", False)]:
        result = grade(q, option)
        assert result.is_correct is expected
        wire = json.loads(result.model_dump_json(by_alias=True))
        assert wire["correctAnswer"] == {"type": kind, "optionId": "right"}
        assert wire["explanation"] == q.explanation
        assert QuestionResultDto.model_validate(wire) == result
    with pytest.raises(AppError) as error:
        grade(q, "another-questions-option")
    assert error.value.status_code == 422
    assert error.value.type == "validation-error"
    assert error.value.errors[0]["field"] == "answer.optionId"


@pytest.mark.parametrize("kind", TYPES)
def test_answer_type_must_match_question(kind):
    q = question(kind)
    other = "fill_blank" if kind != "fill_blank" else "multiple_choice"
    with pytest.raises(AppError) as error:
        grade_question(q, stored_payload(q), answer(other, "right"), "answers.2.answer")
    assert error.value.status_code == 422
    assert error.value.errors[0]["field"] == "answers.2.answer.type"


@pytest.mark.parametrize("schema", [CheckAnswerDto, SubmitAnswerDto])
@pytest.mark.parametrize("kind", TYPES)
@pytest.mark.parametrize("bad", [None, 7, [], {}, "missing"])
def test_request_requires_correct_field_and_string_type(schema, kind, bad):
    body = {"type": kind}
    if bad != "missing":
        body["text" if kind == "fill_blank" else "optionId"] = bad
    with pytest.raises(ValidationError):
        TypeAdapter(schema).validate_python(body)


@pytest.mark.parametrize("schema", [CheckAnswerDto, SubmitAnswerDto])
def test_request_discriminator_and_untrusted_extra_fields(schema):
    adapter = TypeAdapter(schema)
    for body in [{"type": "unsupported", "optionId": "right"},
                 {"optionId": "right"},
                 {"type": "multiple_choice", "optionId": "right", "isCorrect": True}]:
        with pytest.raises(ValidationError):
            adapter.validate_python(body)
    for kind in CHOICE_TYPES:
        assert adapter.validate_python({"type": kind, "optionId": "right"}).type == kind


@pytest.mark.parametrize("accepted,text,expected", [
    ("goes", "goes", True), ("goes home", " \tGOES  \nHOME  ", True),
    ("Straße", "STRASSE", True), ("đi học", "ĐI HỌC", True),
    ("hello!", "hello", False), ("đi học", "di hoc", False),
    ("don't", "don’t", False), ("goes", "", False), ("goes", " \t\n", False),
])
def test_fill_blank_only_applies_contract_normalization(accepted, text, expected):
    q = question("fill_blank")
    q.payload.update(acceptedAnswers=[accepted], wordBank=None)
    result = grade(q, text)
    assert result.is_correct is expected
    assert result.correct_answer.model_dump(by_alias=True) == {"type": "fill_blank", "text": accepted}
    assert result.explanation == q.explanation


def test_fill_blank_bank_is_hint_and_request_length_is_100():
    q = question("fill_blank")
    result = grade(q, "walks")
    assert result.is_correct
    assert result.correct_answer.text == "goes"
    for schema in [CheckAnswerDto, SubmitAnswerDto]:
        adapter = TypeAdapter(schema)
        assert adapter.validate_python({"type": "fill_blank", "text": "x" * 100}).text == "x" * 100
        with pytest.raises(ValidationError):
            adapter.validate_python({"type": "fill_blank", "text": "x" * 101})


@pytest.mark.parametrize("kind", CHOICE_TYPES)
@pytest.mark.parametrize("case", ["missing_options", "empty", "wrong_shape", "bad_item", "bad_id",
                                    "bad_text", "duplicate", "missing_correct", "foreign_correct"])
def test_choice_payload_rejects_broken_server_data(kind, case):
    payload = question(kind).payload
    if case == "missing_options":
        payload.pop("options")
    elif case == "empty":
        payload["options"] = []
    elif case == "wrong_shape":
        payload["options"] = {"id": "right", "text": "goes"}
    elif case == "bad_item":
        payload["options"][0].pop("text")
    elif case == "bad_id":
        payload["options"][0]["id"] = 42
    elif case == "bad_text":
        payload["options"][0]["text"] = None
    elif case == "duplicate":
        payload["options"][1]["id"] = "right"
    elif case == "missing_correct":
        payload.pop("correctOptionId")
    else:
        payload["correctOptionId"] = "absent"
    with pytest.raises(ValidationError):
        validate_payload(kind, payload)


@pytest.mark.parametrize("kind", ["sentence_completion", "fill_blank"])
@pytest.mark.parametrize("sentence", [None, 42, "", "No blank marker"])
def test_sentence_payload_requires_sentence_and_blank_marker(kind, sentence):
    payload = question(kind).payload
    payload["sentence"] = sentence
    with pytest.raises(ValidationError):
        validate_payload(kind, payload)
    payload.pop("sentence")
    with pytest.raises(ValidationError):
        validate_payload(kind, payload)


@pytest.mark.parametrize("bad", [None, [], [""], [" \t"], "goes", [42]])
def test_fill_blank_requires_nonempty_accepted_answers(bad):
    payload = question("fill_blank").payload
    payload["acceptedAnswers"] = bad
    with pytest.raises(ValidationError):
        validate_payload("fill_blank", payload)
    payload.pop("acceptedAnswers")
    with pytest.raises(ValidationError):
        validate_payload("fill_blank", payload)


@pytest.mark.parametrize("bank", ["goes", [42], ["not-an-answer"]])
def test_fill_blank_bank_shape_and_contract_overlap(bank):
    payload = question("fill_blank").payload
    payload["wordBank"] = bank
    with pytest.raises(ValidationError):
        validate_payload("fill_blank", payload)


@pytest.mark.parametrize("kind", TYPES)
@pytest.mark.parametrize("explanation", [None, "", " \t\n"])
def test_wrong_grammar_requires_real_feedback_as_server_content(kind, explanation):
    q = question(kind, explanation=explanation)
    with pytest.raises(AppError) as error:
        grade(q, "wrong")
    assert error.value.status_code == 500
    assert error.value.type == "internal-error"
    assert error.value.detail == "Learning content is unavailable"


@pytest.mark.parametrize("kind", TYPES)
def test_correct_grammar_may_have_null_explanation(kind):
    assert grade(question(kind, explanation=None), "goes" if kind == "fill_blank" else "right").is_correct


@pytest.mark.parametrize("source", ["round", "vocabulary_quiz"])
@pytest.mark.parametrize("kind", ["multiple_choice", "fill_blank"])
def test_other_sources_keep_nullable_feedback(source, kind):
    result = grade(question(kind, source=source, explanation=None), "wrong")
    assert not result.is_correct and result.explanation is None


@pytest.mark.parametrize("kind", TYPES)
def test_public_serialization_allowlist_and_shuffle_preserve_content(kind, monkeypatch):
    monkeypatch.setattr("app.services.round_content.random.shuffle", lambda items: items.reverse())
    q = question(kind)
    if kind == "fill_blank":
        q.payload["wordBank"] = None
    original = copy.deepcopy(q.payload)
    dto = question_dto(q, stored_payload(q), 1, {})
    wire = json.loads(dto.model_dump_json(by_alias=True))
    common = {"id", "type", "order", "prompt", "imageUrl", "audioUrl"}
    extra = {"sentence", "wordBank"} if kind == "fill_blank" else {"options"}
    if kind == "sentence_completion":
        extra.add("sentence")
    assert set(wire) == common | extra
    assert wire["type"] == kind and wire["imageUrl"] is None and wire["audioUrl"] is None
    if kind != "fill_blank":
        assert wire["options"] == list(reversed(original["options"]))
    else:
        assert wire["wordBank"] is None
    if "sentence" in wire:
        assert wire["sentence"] == original["sentence"]
    assert q.payload == original


def test_server_content_error_serializes_safely_through_real_handlers():
    # A test-only transport verifies the handler, not a shipped Grammar endpoint.
    app = FastAPI()
    register_handlers(app)
    q = question("sentence_correction", explanation=None)

    @app.get("/_test/grade")
    def endpoint():
        return grade(q, "wrong")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/_test/grade")
    assert response.status_code == 500
    body = response.json()
    assert body["status"] is False and body["data"] is None
    assert body["error"]["type"] == "internal-error"
    assert body["error"]["traceId"] == response.headers["X-Request-Id"]
    for private in ["correctOptionId", "acceptedAnswers", "goes", "options", "payload"]:
        assert private not in response.text
