"""Vocabulary Quiz check over HTTP with real PostgreSQL access rules."""
from collections import Counter
from uuid import uuid4

import pytest
from app.models import (
    Question,
    QuizAnswer,
    QuizAttempt,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
)
from app.repositories.round_repository import RoundRepository
from app.services import round_service
from sqlalchemy import event, func, select

from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content
client = rounds.client

PAYLOADS = {
    "multiple_choice": {
        "options": [{"id": "o1", "text": "nghĩa đúng"}, {"id": "o2", "text": "nghĩa sai"}],
        "correctOptionId": "o1",
    },
    "picture_choice": {
        "options": [{"id": "o1", "imageUrl": "media/image/cat.png"},
                    {"id": "o2", "imageUrl": "media/image/dog.png"}],
        "correctOptionId": "o1",
    },
    "fill_blank": {
        "sentence": "I see a ___.", "wordBank": ["cat", "dog"], "acceptedAnswers": ["cat", "small cat"],
    },
    "translate": {
        "sourceText": "chào buổi sáng", "direction": "vi_to_en", "acceptedAnswers": ["good morning"],
        "tokens": [{"id": "t1", "text": "good"}, {"id": "t2", "text": "morning"}],
        "acceptedSequences": [["t1", "t2"]],
    },
}


@pytest.fixture
def questions(db, content):
    rows = {
        kind: Question(
            id=uuid4(), source="vocabulary_quiz", topic_id=content.topic.id, type=kind, prompt="Quiz prompt",
            explanation=None if kind == "translate" else "Quiz explanation", payload=payload,
        ) for kind, payload in PAYLOADS.items()
    }
    db.add_all(rows.values())
    db.commit()
    return rows


def check(client, user, question_id, answer):
    return client.post(f"/api/v1/questions/{question_id}/check", headers=rounds.headers(user),
                       json={"answer": answer})


@pytest.mark.parametrize(("kind", "answer", "correct", "feedback"), [
    ("multiple_choice", {"optionId": "o1"}, True, {"optionId": "o1"}),
    ("multiple_choice", {"optionId": "o2"}, False, {"optionId": "o1"}),
    ("picture_choice", {"optionId": "o1"}, True, {"optionId": "o1"}),
    ("picture_choice", {"optionId": "o2"}, False, {"optionId": "o1"}),
    ("fill_blank", {"text": " CAT "}, True, {"text": "cat"}),
    ("fill_blank", {"text": " SMALL\t CAT "}, True, {"text": "cat"}),
    ("fill_blank", {"text": "dog"}, False, {"text": "cat"}),
    ("fill_blank", {"text": ""}, False, {"text": "cat"}),
    ("translate", {"tokenIds": ["t1", "t2"]}, True, {"tokenIds": ["t1", "t2"]}),
    ("translate", {"tokenIds": ["t2", "t1"]}, False, {"tokenIds": ["t1", "t2"]}),
    ("translate", {"text": " GOOD\u2003 MORNING "}, True, {"tokenIds": ["t1", "t2"]}),
    ("translate", {"text": "good morning!"}, False, {"tokenIds": ["t1", "t2"]}),
])
def test_check_feedback_for_each_type(client, content, questions, kind, answer, correct, feedback):
    question = questions[kind]
    data = rounds.success(check(client, content.a, question.id, {"type": kind, **answer}))
    assert data == {
        "questionId": str(question.id), "isCorrect": correct,
        "correctAnswer": {"type": kind, **feedback}, "explanation": question.explanation,
    }


@pytest.mark.parametrize(("kind", "answer", "field", "code"), [
    ("fill_blank", {"type": "multiple_choice", "optionId": "o1"}, "answer.type", "INVALID_VALUE"),
    ("multiple_choice", {"type": "multiple_choice", "optionId": "unknown"}, "answer.optionId", "INVALID_VALUE"),
    ("picture_choice", {"type": "picture_choice", "optionId": "unknown"}, "answer.optionId", "INVALID_VALUE"),
    ("picture_choice", {"type": "picture_choice"}, "answer.optionId", "REQUIRED"),
    ("translate", {"type": "translate", "tokenIds": ["unknown"]}, "answer.tokenIds", "INVALID_VALUE"),
    ("translate", {"type": "translate", "tokenIds": ["t1", "t1"]}, "answer.tokenIds", "INVALID_FORMAT"),
    ("translate", {"type": "translate", "tokenIds": ["t1"], "text": "hi"}, "answer.text", "INVALID_VALUE"),
    ("translate", {"type": "translate"}, "answer.text", "REQUIRED"),
    ("translate", {"type": "translate", "text": None}, "answer.text", "INVALID_FORMAT"),
    ("fill_blank", {"type": "fill_blank", "text": "a" * 101}, "answer.text", "MAX_LENGTH"),
])
def test_validation_fields(client, content, questions, kind, answer, field, code):
    response = check(client, content.a, questions[kind].id, answer)
    result = rounds.error(response, 422, "validation-error", field, code)
    assert result["data"] is None and "correctAnswer" not in response.text


def test_auth_bad_id_and_missing_question(client, content):
    answer = {"type": "fill_blank", "text": "cat"}
    response = client.post(f"/api/v1/questions/{uuid4()}/check", json={"answer": answer})
    rounds.error(response, 401, "unauthorized")
    rounds.error(check(client, content.a, "bad", answer), 422, "validation-error", "questionId", "INVALID_FORMAT")
    rounds.error(check(client, content.a, uuid4(), answer), 404, "not-found")


def test_access_is_per_user_before_payload_validation(client, db, content, questions, monkeypatch):
    question = questions["fill_blank"]
    question.topic_id = content.locked_topic.id
    db.add(UserTopicProgress(user_id=content.a.id, topic_id=content.topic.id, status="completed", stars=0))
    db.commit()
    answer = {"type": "fill_blank", "text": "cat"}
    route = "/api/v1/vocabulary/quiz"
    for user, expected in ((content.a, (422, "validation-error")), (content.b, (403, "topic-locked"))):
        rounds.error(client.get(route, headers=rounds.headers(user), params={"topicId": str(question.topic_id)}),
                     *expected)
    assert rounds.success(check(client, content.a, question.id, answer))["isCorrect"]

    def must_not_validate(*_args):
        pytest.fail("Payload validation must run after Topic authorization")

    monkeypatch.setattr(round_service, "vocabulary_quiz_payload", must_not_validate)
    response = check(client, content.b, question.id, answer)
    result = rounds.error(response, 403, "topic-locked")
    assert result["data"] is None and result["error"]["errors"] is None
    assert all(key not in response.text for key in ("correctAnswer", "isCorrect", "Quiz explanation"))
    rounds.error(check(client, content.a, content.choices[0].id, {"type": "multiple_choice", "optionId": "a"}),
                 403, "round-locked")


def test_inconsistent_and_unusable_content_never_returns_answers(client, db, content, questions, monkeypatch):
    question = questions["multiple_choice"]
    answer = {"type": "multiple_choice", "optionId": "o1"}
    question.type = "sentence_order"
    db.commit()
    rounds.error(check(client, content.a, question.id, answer), 422, "validation-error", "answer.type", "INVALID_VALUE")
    question.type = "multiple_choice"
    question.payload = {"invalid": "private content"}
    db.commit()
    response = check(client, content.a, question.id, answer)
    rounds.error(response, 500, "internal-error")
    assert "private content" not in response.text and "correctAnswer" not in response.text
    detached = Question(id=question.id, source="vocabulary_quiz", type="multiple_choice",
                        prompt="No owner", payload=PAYLOADS["multiple_choice"])
    monkeypatch.setattr(RoundRepository, "question_by_id", lambda *_: detached)
    rounds.error(check(client, content.a, question.id, answer), 403, "forbidden")


def test_repeated_checks_are_stateless(client, db, content, questions, scratch_engine):
    tables = (QuizAttempt, QuizAnswer, UserRoundProgress, UserTopicProgress, UserVocabularyProgress)
    before = [db.scalar(select(func.count()).select_from(model)) for model in tables]
    streak = (content.a.current_streak, content.a.last_learning_date)
    verbs: Counter[str] = Counter()

    def record(_conn, _cursor, statement, _params, _context, _many):
        verbs[statement.lstrip().split()[0].upper()] += 1

    question_id = questions["translate"].id
    answer = {"type": "translate", "text": "good morning"}
    event.listen(scratch_engine, "before_cursor_execute", record)
    try:
        results = [rounds.success(check(client, content.a, question_id, answer)) for _ in range(2)]
    finally:
        event.remove(scratch_engine, "before_cursor_execute", record)
    assert results[0] == results[1]
    assert verbs["SELECT"] and not any(verbs[verb] for verb in ("INSERT", "UPDATE", "DELETE"))
    assert [db.scalar(select(func.count()).select_from(model)) for model in tables] == before
    db.refresh(content.a)
    assert (content.a.current_streak, content.a.last_learning_date) == streak
