"""Published Grammar read shapes and registration, without a database connection."""
from app.main import app


def test_grammar_routes_are_registered_with_auth_and_envelopes():
    spec = app.openapi()
    paths = {path: value for path, value in spec["paths"].items() if path.startswith("/api/v1/grammar")}
    assert set(paths) == {"/api/v1/grammar", "/api/v1/grammar/{grammarLessonId}",
                          "/api/v1/grammar/{grammarLessonId}/quiz", "/api/v1/grammar/quiz/submit"}
    for path, methods in paths.items():
        method = "post" if path.endswith("/quiz/submit") else "get"
        assert set(methods) == {method}
        operation = methods[method]
        assert operation["security"] == [{"BearerAuth": []}]
        assert {"200", "401", "403", "404", "422", "500"} <= operation["responses"].keys()
        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert "ApiResponse" in schema
    params = {item["name"]: item for item in paths["/api/v1/grammar"]["get"]["parameters"]}
    assert set(params) == {"levelId", "page", "limit"}
    assert params["page"]["schema"]["default"] == 1
    assert params["limit"]["schema"]["default"] == 20
    assert params["limit"]["schema"]["maximum"] == 100
    assert params["page"]["schema"]["minimum"] == params["limit"]["schema"]["minimum"] == 1
    schemas = spec["components"]["schemas"]
    assert set(schemas["GrammarLessonSummaryDto"]["properties"]) == {
        "id", "levelId", "title", "orderIndex", "bestScorePercent",
    }
    assert set(schemas["GrammarLessonDetailDto"]["properties"]) == {
        "id", "levelId", "title", "explanation", "example", "practiceQuestionCount", "quizQuestionCount",
        "bestScorePercent",
    }


def test_grammar_quiz_schema_has_default_mode_and_shared_question_union():
    spec = app.openapi()
    operation = spec["paths"]["/api/v1/grammar/{grammarLessonId}/quiz"]["get"]
    params = {item["name"]: item for item in operation["parameters"]}
    assert set(params) == {"grammarLessonId", "mode"}
    assert params["grammarLessonId"]["in"] == "path" and params["grammarLessonId"]["required"]
    assert params["mode"]["in"] == "query" and not params["mode"]["required"]
    assert params["mode"]["schema"]["default"] == "quiz"
    assert params["mode"]["schema"]["enum"] == ["practice", "quiz"]
    schema = spec["components"]["schemas"]["GrammarQuizDto"]
    assert set(schema["properties"]) == {"grammarLessonId", "mode", "totalQuestions", "questions"}
    items = schema["properties"]["questions"]["items"]
    assert items["discriminator"]["propertyName"] == "type"
    assert {"multiple_choice", "sentence_correction", "sentence_completion", "fill_blank"} <= items["discriminator"]["mapping"].keys()
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert response.endswith("ApiResponse_GrammarQuizDto_")


def test_shared_check_contract_supports_grammar_without_a_separate_check_route():
    spec = app.openapi()
    operation = spec["paths"]["/api/v1/questions/{questionId}/check"]["post"]
    assert "level-locked" in operation["responses"]["403"]["description"]
    assert operation["security"] == [{"BearerAuth": []}]
    body = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert body.endswith("/CheckAnswerRequest")
    schemas = spec["components"]["schemas"]
    request = schemas["CheckAnswerRequest"]["properties"]
    assert set(request) == {"answer"}
    correct = schemas["QuestionResultDto"]["properties"]["correctAnswer"]
    for value in [request["answer"], correct]:
        assert value["discriminator"]["propertyName"] == "type"
        assert {"multiple_choice", "sentence_correction", "sentence_completion", "fill_blank"} <= value["discriminator"]["mapping"].keys()
    assert "pairResults" not in schemas["QuestionResultDto"]["properties"]
    assert not any(path.startswith("/api/v1/grammar") and path.endswith("/check") for path in spec["paths"])


def test_grammar_submit_required_array_has_no_vocabulary_size_limit_and_reuses_quiz_result():
    spec = app.openapi()
    operation = spec["paths"]["/api/v1/grammar/quiz/submit"]["post"]
    assert not operation.get("parameters")
    request = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    assert request.endswith("/SubmitGrammarQuizRequest")
    schemas = spec["components"]["schemas"]
    body = schemas["SubmitGrammarQuizRequest"]
    assert set(body["properties"]) == set(body["required"]) == {"grammarLessonId", "answers"}
    assert body["additionalProperties"] is False
    assert "minItems" not in body["properties"]["answers"] and "maxItems" not in body["properties"]["answers"]
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert response.endswith("ApiResponse_QuizResultDto_")
    vocabulary = schemas["SubmitVocabularyQuizRequest"]["properties"]["answers"]
    assert (vocabulary["minItems"], vocabulary["maxItems"]) == (5, 20)
