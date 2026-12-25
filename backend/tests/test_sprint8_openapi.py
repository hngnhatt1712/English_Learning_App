"""Published HTTP contract for the Sprint 8 routes and shared question check."""
import pytest
from app.main import app
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def spec():
    with TestClient(app) as client:
        response = client.get("/openapi.json")
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(("method", "path", "parameters", "request_schema", "result", "errors"), [
    ("get", "/flashcards", {"topicId", "search", "sort", "page", "limit"}, None,
     "PageData_FlashcardLibraryItemDto__", {"404"}),
    ("get", "/flashcards/review", {"page", "limit"}, None, "PageData_FlashcardDto__", set()),
    ("post", "/flashcards/review", set(), "FlashcardReviewRequest", "FlashcardReviewResultDto_", {"404"}),
    ("get", "/vocabulary", {"topicId", "levelId", "status", "search", "sort", "page", "limit"}, None,
     "PageData_VocabularyDto__", {"403", "404"}),
    ("get", "/vocabulary/quiz", {"topicId", "count"}, None, "VocabularyQuizDto_", {"403", "404"}),
    ("post", "/vocabulary/quiz/submit", set(), "SubmitVocabularyQuizRequest", "QuizResultDto_", {"403", "404"}),
    ("post", "/questions/{questionId}/check", {"questionId"}, "CheckAnswerRequest",
     "Union_QuestionResultDto__MatchingCheckResultDto__", {"403", "404"}),
])
def test_sprint8_paths_and_envelopes(spec, method, path, parameters, request_schema, result, errors):
    operation = spec["paths"]["/api/v1" + path][method]
    assert operation["security"] == [{"BearerAuth": []}]
    assert spec["components"]["securitySchemes"]["BearerAuth"] == {"type": "http", "scheme": "bearer"}
    assert {parameter["name"] for parameter in operation.get("parameters", [])} == parameters
    assert set(operation["responses"]) == {"200", "401", "422", "500", *errors}
    success_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    schema_name = "ApiResponse_" + result
    assert success_schema["$ref"] == "#/components/schemas/" + schema_name
    assert set(spec["components"]["schemas"][schema_name]["properties"]) == {"status", "message", "data", "error"}
    invalid_schema = operation["responses"]["422"]["content"]["application/json"]["schema"]
    assert invalid_schema["$ref"] == "#/components/schemas/ApiResponse_NoneType_"
    if request_schema:
        body = operation["requestBody"]
        assert body["required"] is True
        assert body["content"]["application/json"]["schema"]["$ref"] == "#/components/schemas/" + request_schema
    else:
        assert "requestBody" not in operation


def test_sprint8_schema_bounds_and_nullable_fields(spec):
    parameters = spec["paths"]["/api/v1/vocabulary/quiz"]["get"]["parameters"]
    by_name = {parameter["name"]: parameter for parameter in parameters}
    assert by_name["topicId"]["required"] and by_name["topicId"]["schema"]["format"] == "uuid"
    count = by_name["count"]["schema"]
    assert (count["minimum"], count["maximum"], count["default"]) == (5, 20, 10)
    for path in ("/flashcards", "/flashcards/review", "/vocabulary"):
        page_parameters = spec["paths"]["/api/v1" + path]["get"]["parameters"]
        limit = next(p["schema"] for p in page_parameters if p["name"] == "limit")
        assert (limit["minimum"], limit["maximum"], limit["default"]) == (1, 100, 20)

    schemas = spec["components"]["schemas"]
    submission = schemas["SubmitVocabularyQuizRequest"]["properties"]
    assert set(submission) == {"topicId", "answers"}
    assert (submission["answers"]["minItems"], submission["answers"]["maxItems"]) == (5, 20)
    answer_name = submission["answers"]["items"]["$ref"].split("/")[-1]
    assert set(schemas[answer_name]["properties"]) == {"questionId", "answer"}
    for dto, fields in {
        "FlashcardLibraryItemDto": ("addedAt", "nextReviewAt"),
        "FlashcardDto": ("lastReviewedAt",),
        "QuestionResultDto": ("explanation",),
    }.items():
        for field in fields:
            assert field in schemas[dto]["required"]
            assert {"type": "null"} in schemas[dto]["properties"][field]["anyOf"]
    assert schemas["FlashcardDto"]["properties"]["nextReviewAt"]["format"] == "date-time"
    assert schemas["QuizResultDto"]["properties"]["completedAt"]["format"] == "date-time"
