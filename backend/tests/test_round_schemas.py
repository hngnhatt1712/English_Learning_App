"""Schema/media/scoring tests independent of a database or application seed."""
import copy
import uuid
from decimal import Decimal
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.core.dependencies import get_current_user, get_round_service
from app.core.errors import AppError
from app.models import Activity, Question, UserRoundProgress
from app.schemas.question import CheckAnswerRequest, QuestionDto, QuestionResultDto
from app.schemas.question_payload import validate_payload
from app.schemas.round import (
    RoundResultDto,
    SubmitRoundRequest,
    VocabularyActionRequest,
)
from app.services.round_content import question_dto, scoring_units, stored_payload
from app.services.round_service import (
    RoundService,
    grade_question,
    grade_submitted_questions,
    round_dto,
    score,
)
from app.utils.answer_text import normalize_answer_text
from app.utils.media import media_url, validate_media_base, validate_media_path
from tests.conftest import assert_envelope, assert_error
from tests.factories import stored_user

PAYLOADS = {
    "learn_card": {"vocabularyId": str(uuid.uuid4())},
    "multiple_choice": {"options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}], "correctOptionId": "a"},
    "picture_choice": {"options": [{"id": "a", "imageUrl": "media/images/a.v1.png"}], "correctOptionId": "a"},
    "matching": {
        "left": [{"id": "l", "text": "Apple"}, {"id": "l2", "text": "Pear"}],
        "right": [{"id": "r", "imageUrl": "media/images/a.png"}, {"id": "r2", "text": "pear"}],
        "correctPairs": [{"leftId": "l", "rightId": "r"}, {"leftId": "l2", "rightId": "r2"}],
    },
    "fill_blank": {"sentence": "She ___ home", "wordBank": None, "acceptedAnswers": ["goes"]},
    "translate": {
        "sourceText": "Xin chào",
        "direction": "vi_to_en",
        "tokens": [{"id": "t", "text": "Hello"}, {"id": "t2", "text": "Bye"}],
        "acceptedSequences": [["t"]],
        "acceptedAnswers": ["Hello"],
    },
    "sentence_order": {
        "tokens": [{"id": "t", "text": "Hello"}, {"id": "t2", "text": "there"}],
        "acceptedSequences": [["t", "t2"]],
    },
    "sentence_correction": {"options": [{"id": "a", "text": "She goes"}], "correctOptionId": "a"},
    "sentence_completion": {"sentence": "She ___ home", "options": [{"id": "a", "text": "goes"}], "correctOptionId": "a"},
}


@pytest.mark.parametrize("kind", PAYLOADS)
def test_scoring_units_use_the_validated_payload(kind):
    payload = validate_payload(kind, PAYLOADS[kind])
    assert scoring_units(payload) == (2 if kind == "matching" else 1)


def test_mixed_question_grading_counts_pairs_and_single_answers():
    match, fill = [
        Question(id=uuid.uuid4(), type=kind, payload=PAYLOADS[kind], explanation="Private explanation")
        for kind in ("matching", "fill_blank")
    ]
    questions = [match, fill]
    payloads = {q.id: stored_payload(q) for q in questions}
    body = SubmitRoundRequest.model_validate({"answers": [
        {"questionId": match.id, "answer": {"type": "matching", "pairs": match.payload["correctPairs"],
                                            "attempts": [{"leftId": "l", "rightId": "r2"}]}},
        {"questionId": fill.id, "answer": {"type": "fill_blank", "text": "goes"}},
    ]})
    results, correct = grade_submitted_questions(questions, payloads, body)
    assert correct == 2 and sum(scoring_units(p) for p in payloads.values()) == 3
    assert [result.is_correct for result in results] == [False, True]
    assert results[1].model_dump(by_alias=True)["correctAnswer"] == {"type": "fill_blank", "text": "goes"}
    assert results[1].explanation == "Private explanation" and "pairResults" not in results[1].model_dump(by_alias=True)


@pytest.mark.parametrize("kind", PAYLOADS)
def test_payload_all_nine_types_and_forbidden_columns(kind):
    original = copy.deepcopy(PAYLOADS[kind])
    model = validate_payload(kind, original)
    assert model.model_dump(by_alias=True, exclude_unset=True, mode="json") == original
    assert original == PAYLOADS[kind]
    for extra in ("type", "explanation", "prompt", "imageUrl", "audioUrl"):
        with pytest.raises(ValidationError):
            validate_payload(kind, {**original, extra: "secret"})


@pytest.mark.parametrize("kind,changes", [
    ("learn_card", {"vocabularyId": "bad"}),
    ("multiple_choice", {"correctOptionId": "other"}),
    ("multiple_choice", {"options": [{"id": "a", "text": "a"}, {"id": "a", "text": "b"}]}),
    ("picture_choice", {"options": [{"id": "a", "imageUrl": "https://external.test/a.png"}]}),
    ("picture_choice", {"options": [{"id": "a", "imageUrl": "media/a"}, {"id": "a", "imageUrl": "media/b"}]}),
    ("matching", {"left": []}),
    ("matching", {"right": []}),
    ("matching", {"left": [{"id": "l", "text": "a"}, {"id": "l", "text": "b"}]}),
    ("matching", {"right": [{"id": "r", "text": "a"}]}),
    ("matching", {"correctPairs": [{"leftId": "l", "rightId": "r"}]}),
    ("matching", {"correctPairs": [{"leftId": "l", "rightId": "r"}, {"leftId": "l", "rightId": "r2"}]}),
    ("matching", {"correctPairs": [{"leftId": "l", "rightId": "r"}, {"leftId": "l2", "rightId": "r"}]}),
    ("matching", {"correctPairs": [{"leftId": "wrong", "rightId": "r"}, {"leftId": "l2", "rightId": "r2"}]}),
    ("matching", {"correctPairs": [{"leftId": "l", "rightId": "wrong"}, {"leftId": "l2", "rightId": "r2"}]}),
    ("matching", {"correctPairs": [{"leftId": "r", "rightId": "l"}, {"leftId": "l2", "rightId": "r2"}]}),
    ("matching", {"correctPairs": []}),
    ("matching", {"right": [{"id": "r", "text": "a"}, {"id": "r", "text": "b"}]}),
    ("matching", {"right": [{"id": "r", "imageUrl": "https://external.test/a.png"}, {"id": "r2", "text": "b"}]}),
    ("matching", {"left": [{"id": "l"}]}),
    ("fill_blank", {"acceptedAnswers": []}),
    ("fill_blank", {"acceptedAnswers": [" "]}),
    ("fill_blank", {"sentence": "No blank"}),
    ("fill_blank", {"wordBank": []}),
    ("fill_blank", {"wordBank": ["went"]}),
    ("fill_blank", {"acceptedAnswers": ["café!"], "wordBank": ["cafe!", "café"]}),
    ("translate", {"acceptedAnswers": []}),
    ("translate", {"acceptedAnswers": ["Hello", "\u2003\t"]}),
    ("translate", {"acceptedSequences": []}),
    ("translate", {"acceptedSequences": [["t"], []]}),
    ("translate", {"acceptedSequences": [["t", "t"]]}),
    ("translate", {"acceptedSequences": [["other"]]}),
    ("translate", {"tokens": [{"id": "t", "text": "Hello"}, {"id": "t", "text": "Bye"}]}),
    ("translate", {"direction": "unknown"}),
    ("sentence_order", {"tokens": [{"id": "t", "text": "a"}, {"id": "t", "text": "b"}]}),
    ("sentence_order", {"acceptedSequences": [["t", "t"]]}),
    ("sentence_order", {"acceptedSequences": []}),
    ("sentence_order", {"acceptedSequences": [[]]}),
    ("sentence_order", {"acceptedSequences": [["t"]]}),
    ("sentence_order", {"acceptedSequences": [["t", "other"]]}),
    ("sentence_correction", {"correctOptionId": "other"}),
    ("sentence_completion", {"sentence": "No blank"}),
])
def test_payload_referential_errors(kind, changes):
    with pytest.raises(ValidationError):
        validate_payload(kind, {**PAYLOADS[kind], **changes})


def test_fill_blank_word_bank_uses_unicode_normalization_without_rewriting_content():
    payload = {"sentence": "Say ___.", "wordBank": ["other", "\tSTRASSE\u2003CAFE! "],
               "acceptedAnswers": [" Straße   cafe! ", "alternative"]}
    validated = validate_payload("fill_blank", payload)
    assert validated.model_dump(by_alias=True) == payload
    assert normalize_answer_text("  Straße\t\u2003CAFÉ!  ") == "strasse café!"


@pytest.mark.parametrize("original, expected", [
    (" \t Straße\n\u2003MORNING!\u00a0 ", "strasse morning!"),
    (" Café, 'ɡoʊ' and “ĐÀ NẴNG”! ", "café, 'ɡoʊ' and “đà nẵng”!"),
    ("CAFE\u0301", "cafe\u0301"),
    ("\t\u2003\n", ""),
])
def test_answer_normalization_preserves_punctuation_ipa_and_unicode_form(original, expected):
    assert normalize_answer_text(original) == expected


def test_legacy_translate_without_accepted_answers_fails_safely():
    payload = dict(PAYLOADS["translate"])
    payload.pop("acceptedAnswers")
    with pytest.raises(ValidationError, match="acceptedAnswers"):
        validate_payload("translate", payload)
    question = Question(type="translate", payload=payload)
    with pytest.raises(AppError) as error:
        stored_payload(question)
    assert error.value.status_code == 500
    assert error.value.detail == "Learning content is unavailable"


@pytest.mark.parametrize("kind", [kind for kind in PAYLOADS if kind != "learn_card"])
def test_public_allowlist_all_variants_no_mutation(kind):
    payload = copy.deepcopy(PAYLOADS[kind])
    question = Question(id=uuid.uuid4(), type=kind, prompt="Prompt", explanation="SECRET", payload=payload,
                        image_url="media/image.png", audio_url=None)
    before = copy.deepcopy(question.payload)
    public = question_dto(question, stored_payload(question), 1, {}).model_dump(by_alias=True, mode="json")
    assert public["imageUrl"].endswith("/media/image.png") and public["audioUrl"] is None
    assert public["type"] == kind and public["order"] == 1
    assert question.payload == before
    assert_no_answers(public)
    assert TypeAdapter(QuestionDto).validate_python(public).type == kind


@pytest.mark.parametrize("kind, shuffled_key", [
    ("matching", "right"), ("translate", "tokens"), ("sentence_order", "tokens"),
])
def test_public_mapper_shuffles_a_copy_with_stable_ids(kind, shuffled_key, monkeypatch):
    original = copy.deepcopy(PAYLOADS[kind])
    question = Question(id=uuid.uuid4(), type=kind, prompt="Test", explanation="Hidden", payload=original)
    validated = stored_payload(question)
    before = validated.model_dump(mode="json", by_alias=True)
    expected_ids = [item["id"] for item in original[shuffled_key]]
    calls = []

    def reverse(items):
        calls.append([item["id"] for item in items])
        items.reverse()

    monkeypatch.setattr("app.services.round_content.random.shuffle", reverse)
    monkeypatch.setattr("app.core.config.settings.MEDIA_BASE_URL", "https://cdn.example.test/static/")
    for _ in range(2):
        public = question_dto(question, validated, 1, {}).model_dump(mode="json", by_alias=True)
        assert [item["id"] for item in public[shuffled_key]] == expected_ids[::-1]
        if kind == "matching":
            assert [item["id"] for item in public["left"]] == ["l", "l2"]
            assert all(item["imageUrl"] is None for item in public["left"])
            assert public["right"] == [
                {"id": "r2", "text": "pear", "imageUrl": None},
                {"id": "r", "text": None, "imageUrl": "https://cdn.example.test/static/media/images/a.png"},
            ]
        assert_no_answers(public)
    assert calls == [expected_ids, expected_ids]
    assert question.payload == PAYLOADS[kind]
    assert validated.model_dump(mode="json", by_alias=True) == before


def assert_no_answers(value):
    if isinstance(value, dict):
        for key, nested in value.items():
            assert not key.startswith(("correct", "accepted"))
            assert key not in {"explanation", "payload", "isCorrect", "difficulty"}
            assert_no_answers(nested)
    elif isinstance(value, list):
        for nested in value:
            assert_no_answers(nested)


@pytest.mark.parametrize("path", ["https://example.test/a", "/media/a", "media/../a", "media/./a",
                                  "media//a", "media/", "media/a?x=1", "media/a#x", "media/%2e%2e/a",
                                  "C:/media/a", "media\\a", "media/a\n", "media/a b"])
def test_media_rejects_unsafe_paths(path):
    with pytest.raises(ValueError):
        validate_media_path(path)


@pytest.mark.parametrize("base", ["http://example.test/static/", "https://example.test/static",
                                  "/static/", "https://name:pass@example.test/", "https://example.test/?x=1/"])
def test_media_rejects_bad_base(base):
    with pytest.raises(ValueError):
        validate_media_base(base)


def test_media_null_and_production_base(monkeypatch):
    monkeypatch.setattr("app.core.config.settings.MEDIA_BASE_URL", "https://cdn.example.test/static/")
    assert media_url(None) is None
    assert media_url("media/audio/apple.v1.mp3") == "https://cdn.example.test/static/media/audio/apple.v1.mp3"


@pytest.mark.parametrize("correct,total,expected", [
    (0, 10, (0.0, False, 0)), (6, 10, (60.0, False, 0)), (7, 10, (70.0, True, 1)),
    (8, 10, (80.0, True, 2)), (9, 10, (90.0, True, 2)), (10, 10, (100.0, True, 3)),
    (1749, 2500, (69.9, False, 0)), (7999, 10000, (79.9, True, 1)), (2, 3, (66.6, False, 0)),
])
def test_integer_scoring(correct, total, expected):
    assert score(correct, total) == expected


def test_empty_round_is_server_error():
    with pytest.raises(AppError) as error:
        score(0, 0)
    assert error.value.status_code == 500


@pytest.mark.parametrize("kind", ["multiple_choice", "picture_choice"])
def test_grading_uses_server_answer_and_result_allows_explanation(kind):
    question = Question(id=uuid.uuid4(), type=kind, payload=PAYLOADS[kind], explanation=None)
    payload = stored_payload(question)
    answer = CheckAnswerRequest.model_validate({"answer": {"type": kind, "optionId": "a"}}).answer
    result = grade_question(question, payload, answer, "answer")
    data = result.model_dump(by_alias=True, mode="json")
    assert data["isCorrect"] and data["correctAnswer"] == {"type": kind, "optionId": "a"}
    assert "explanation" in data and data["explanation"] is None
    assert QuestionResultDto.model_validate(data) == result
    bad_answer = CheckAnswerRequest.model_validate({"answer": {"type": kind, "optionId": "bad"}}).answer
    with pytest.raises(AppError) as error:
        grade_question(question, payload, bad_answer, "answer")
    assert error.value.errors is not None and error.value.errors[0]["field"] == "answer.optionId"


def test_corrupt_payload_is_safe_server_error():
    question = Question(type="multiple_choice", payload={"correctOptionId": "SECRET"})
    with pytest.raises(AppError) as error:
        stored_payload(question)
    assert error.value.status_code == 500 and "SECRET" not in error.value.detail


@pytest.mark.parametrize("model,data", [
    (CheckAnswerRequest, {"answer": {"type": "learn_card"}}),
    (CheckAnswerRequest, {"answer": {"type": "unknown"}}),
    (CheckAnswerRequest, {"answer": {"type": "multiple_choice", "optionId": "a", "isCorrect": True}}),
    (SubmitRoundRequest, {"answers": [{"questionId": "bad", "answer": {"type": "fill_blank", "text": "A"}}]}),
    (VocabularyActionRequest, {"vocabularyId": str(uuid.uuid4()), "action": "unknown"}),
    (CheckAnswerRequest, {"answer": {"type": "fill_blank", "text": "a" * 101}}),
])
def test_request_rejects_forged_fields_invalid_ids_and_discriminators(model, data):
    with pytest.raises(ValidationError):
        model.model_validate(data)


QUESTION_ID = "8b1dcca7-7d82-4a59-aa2c-7df6b558c06f"
ROUND_ID = "ef7c2cb3-1543-47a7-890b-f83ca172b25a"
CHECK_PATH = f"/api/v1/questions/{QUESTION_ID}/check"
SUBMIT_PATH = f"/api/v1/rounds/{ROUND_ID}/submit"
PAIR = {"leftId": "l", "rightId": "r"}
MATCH_CHECK = {"type": "matching", **PAIR}
MATCH_SUBMIT = {"type": "matching", "pairs": [PAIR]}


def submit_body(answer):
    return {"answers": [{"questionId": QUESTION_ID, "answer": answer}]}


@pytest.fixture
def round_routes(monkeypatch):
    from app.main import app

    service = Mock(spec=RoundService)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: stored_user())
    monkeypatch.setitem(app.dependency_overrides, get_round_service, lambda: service)
    with TestClient(app) as client:
        yield client, service


@pytest.mark.parametrize("attempts", [
    {},
    {"attempts": []},
    {"attempts": [{"leftId": "l", "rightId": "r2"}, PAIR, PAIR]},
])
def test_matching_request_shapes_and_attempt_order(attempts):
    check = CheckAnswerRequest.model_validate({"answer": MATCH_CHECK})
    assert check.answer.model_dump(by_alias=True) == MATCH_CHECK
    submit = SubmitRoundRequest.model_validate(submit_body({**MATCH_SUBMIT, **attempts}))
    assert submit.answers[0].answer.model_dump(by_alias=True) == {
        **MATCH_SUBMIT, "attempts": attempts.get("attempts", []),
    }


@pytest.mark.parametrize("path, answer", [
    (CHECK_PATH, MATCH_SUBMIT),
    (CHECK_PATH, {**MATCH_CHECK, "attempts": []}),
    (CHECK_PATH, {**MATCH_CHECK, "pairs": [PAIR]}),
    (CHECK_PATH, {"type": "matching", "leftId": "l"}),
    (SUBMIT_PATH, MATCH_CHECK),
    (SUBMIT_PATH, {**MATCH_SUBMIT, **PAIR}),
    (SUBMIT_PATH, {**MATCH_SUBMIT, "pairs": []}),
    (SUBMIT_PATH, {**MATCH_SUBMIT, "attempts": None}),
    (SUBMIT_PATH, {**MATCH_SUBMIT, "attempts": [{"leftId": "l"}]}),
    (SUBMIT_PATH, {**MATCH_SUBMIT, "pairs": [PAIR, {"leftId": "l", "rightId": "r2"}]}),
    (SUBMIT_PATH, {**MATCH_SUBMIT, "pairs": [PAIR, {"leftId": "l2", "rightId": "r"}]}),
])
def test_matching_route_rejects_invalid_shapes_before_service(round_routes, path, answer):
    client, service = round_routes
    body = {"answer": answer} if path == CHECK_PATH else submit_body(answer)
    response = client.post(path, json=body)
    assert response.status_code == 422
    assert_error(response.json(), "validation-error")
    assert response.headers["X-Request-Id"] == response.json()["error"]["traceId"]
    assert not service.mock_calls


@pytest.mark.parametrize("answer_fields", [{"tokenIds": ["t"]}, {"tokenIds": []}, {"text": "a" * 150}])
def test_translate_accepts_either_input_in_both_contexts(answer_fields):
    answer = {"type": "translate", **answer_fields}
    assert CheckAnswerRequest.model_validate({"answer": answer}).answer.model_dump(by_alias=True) == answer
    submit = SubmitRoundRequest.model_validate(submit_body(answer))
    assert submit.answers[0].answer.model_dump(by_alias=True) == answer


@pytest.mark.parametrize("path", [CHECK_PATH, SUBMIT_PATH])
@pytest.mark.parametrize("answer_fields, error_fields", [
    ({}, {"text"}),
    ({"tokenIds": ["t"], "text": "Hello"}, {"text"}),
    ({"tokenIds": None}, {"tokenIds"}),
    ({"text": None}, {"text"}),
    ({"tokenIds": ["t"], "text": None}, {"text"}),
    ({"tokenIds": None, "text": "Hello"}, {"text", "tokenIds"}),
    ({"tokenIds": None, "text": None}, {"text", "tokenIds"}),
    ({"tokenIds": ["t", "t"]}, {"tokenIds"}),
])
def test_translate_route_rejects_invalid_input_with_real_field_paths(round_routes, path, answer_fields, error_fields):
    client, service = round_routes
    answer = {"type": "translate", **answer_fields}
    body = {"answer": answer} if path == CHECK_PATH else submit_body(answer)
    prefix = "answer." if path == CHECK_PATH else "answers.0.answer."
    response = client.post(path, json=body)
    assert response.status_code == 422
    assert_error(response.json(), "validation-error")
    assert {item["field"] for item in response.json()["error"]["errors"]} == {
        prefix + field for field in error_fields
    }
    assert not service.mock_calls


def test_sentence_order_accepts_partial_tokens_but_rejects_duplicates():
    body = {"answer": {"type": "sentence_order", "tokenIds": ["t"]}}
    assert CheckAnswerRequest.model_validate(body).answer.model_dump(by_alias=True) == body["answer"]
    with pytest.raises(ValidationError, match="Token IDs must be unique"):
        SubmitRoundRequest.model_validate(submit_body({"type": "sentence_order", "tokenIds": ["t", "t"]}))


BASE_RESULT = {"questionId": QUESTION_ID, "isCorrect": False, "correctAnswer": None, "explanation": None}


@pytest.mark.parametrize("request_answer, correct_answer", [
    (MATCH_CHECK, None),
    ({"type": "translate", "text": "Hello"}, {"type": "translate", "tokenIds": ["t"]}),
    ({"type": "multiple_choice", "optionId": "b"}, {"type": "multiple_choice", "optionId": "a"}),
])
def test_check_route_serializes_only_contract_result_fields(round_routes, request_answer, correct_answer):
    client, service = round_routes
    expected = {
        **BASE_RESULT,
        "correctAnswer": correct_answer,
        "explanation": "Feedback" if correct_answer else None,
    }
    service.check_answer.return_value = expected
    response = client.post(CHECK_PATH, json={"answer": request_answer})
    assert response.status_code == 200
    assert_envelope(response.json())
    assert response.json()["data"] == expected
    assert service.check_answer.call_args.args[2].answer.model_dump(by_alias=True) == request_answer


def test_submit_route_preserves_matching_pair_results_and_other_feedback(round_routes):
    client, service = round_routes
    matching = {**BASE_RESULT, "pairResults": [{"leftId": "l", "isCorrect": False}]}
    choice = {
        "questionId": "ab30f321-a19d-4e92-be97-de198a88332c",
        "isCorrect": True,
        "correctAnswer": {"type": "multiple_choice", "optionId": "a"},
        "explanation": "Feedback",
    }
    result = {
        "roundId": ROUND_ID, "totalQuestions": 2, "correctCount": 1, "scorePercent": 50.0, "passed": False,
        "passThresholdPercent": 70, "stars": 0, "bestStars": 0, "bestScorePercent": 50.0,
        "isNewBest": True, "attempts": 1, "results": [matching, choice],
        "unlocks": {
            "nextRoundId": None, "topicCompleted": False, "nextTopicId": None,
            "levelCompleted": False, "nextLevelId": None,
        },
        "streak": {"current": 1, "lastLearningDate": "2026-11-23", "learnedToday": True},
    }
    service.submit_round.return_value = RoundResultDto.model_validate(result)
    response = client.post(SUBMIT_PATH, json=submit_body(MATCH_SUBMIT))
    assert response.status_code == 200
    assert_envelope(response.json())
    assert response.json()["data"] == result


def test_translate_correct_answer_rejects_text_feedback():
    with pytest.raises(ValidationError):
        QuestionResultDto.model_validate({**BASE_RESULT, "correctAnswer": {"type": "translate", "text": "Hello"}})


@pytest.mark.parametrize("number,topic_open,completed,previous,expected", [
    (1, True, False, False, "unlocked"), (2, True, False, False, "locked"),
    (2, True, False, True, "unlocked"), (2, True, True, False, "completed"),
    (1, False, True, True, "locked"),
])
def test_round_metadata_access_and_snapshot(number, topic_open, completed, previous, expected):
    activity = Activity(id=uuid.uuid4(), lesson_id=uuid.uuid4(), round_number=number,
                        round_type="learn" if number == 1 else "recognition", title="Round")
    progress = UserRoundProgress(status="completed" if completed else "locked", stars=2, attempts=4,
                                 best_score=Decimal("83.3")) if completed else None
    prev = UserRoundProgress(status="completed") if previous else None
    dto = round_dto(activity, progress, prev, topic_open, 10)
    assert dto.status == expected and dto.total_questions == 10
    assert dto.attempts == (4 if completed else 0)


def test_openapi_registered_public_discriminators_and_nullable():
    from app.main import app

    schema = app.openapi()
    paths = schema["paths"]
    for path in ("/rounds/{roundId}", "/rounds/{roundId}/submit", "/rounds/{roundId}/vocabulary-action",
                 "/questions/{questionId}/check"):
        assert "/api/v1" + path in paths
    components = schema["components"]["schemas"]
    detail = components["RoundDetailDto"]["properties"]
    assert len(detail["questions"]["items"]["oneOf"]) == 9
    assert detail["questions"]["items"]["discriminator"]["propertyName"] == "type"
    assert {entry.get("type") for entry in detail["bestScorePercent"]["anyOf"]} == {"number", "null"}
    for name, required, optional in (
        ("CheckAnswerRequest", {"type", "leftId", "rightId"}, set()),
        ("SubmitRoundAnswer", {"type", "pairs"}, {"attempts"}),
    ):
        answer = components[name]["properties"]["answer"]
        assert len(answer["oneOf"]) == 8
        assert answer["discriminator"]["propertyName"] == "type"
        mapping = answer["discriminator"]["mapping"]
        matching = components[mapping["matching"].rsplit("/", 1)[-1]]
        assert set(matching["required"]) == required
        assert set(matching["properties"]) == required | optional
        translate = components[mapping["translate"].rsplit("/", 1)[-1]]
        assert len(translate["oneOf"]) == 2
        branches = [components[item["$ref"].rsplit("/", 1)[-1]] for item in translate["oneOf"]]
        assert {tuple(sorted(branch["required"])) for branch in branches} == {
            ("text", "type"), ("tokenIds", "type"),
        }
        assert all(branch["additionalProperties"] is False for branch in branches)
    check_operation = paths["/api/v1/questions/{questionId}/check"]["post"]
    check_response = check_operation["responses"]["200"]["content"]["application/json"]["schema"]
    check_data = components[check_response["$ref"].rsplit("/", 1)[-1]]["properties"]["data"]["anyOf"]
    assert {item["$ref"].rsplit("/", 1)[-1] for item in check_data if "$ref" in item} == {
        "QuestionResultDto", "MatchingCheckResultDto",
    }
    assert "pairResults" not in components["MatchingCheckResultDto"]["properties"]
    results = components["RoundResultDto"]["properties"]["results"]["items"]["anyOf"]
    assert {item["$ref"].rsplit("/", 1)[-1] for item in results} == {
        "QuestionResultDto", "MatchingSubmitResultDto",
    }
    assert "pairResults" in components["MatchingSubmitResultDto"]["required"]
    for name, model in components.items():
        if name.endswith("QuestionDto"):
            assert_no_answers(model["properties"])
