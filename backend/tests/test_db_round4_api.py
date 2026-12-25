"""Application round contracts on isolated PostgreSQL with test-owned content."""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Question, UserRoundProgress
from app.services.streak_service import today_vn
from tests import test_db_round_api as round_api
from tests.test_round_schemas import assert_no_answers

scratch_engine = round_api.scratch_engine
db = round_api.db
client = round_api.client
content = round_api.content


def make_application_questions(session: Session, round_id: UUID) -> dict[str, Question]:
    questions = {
        "bank": Question(
            type="fill_blank", prompt="Complete the instruction.",
            payload={"sentence": "Read ___.", "wordBank": ["CAREFULLY", "quickly"],
                     "acceptedAnswers": ["Carefully", "With care"]},
        ),
        "free": Question(
            type="fill_blank", prompt="Complete the phrase.",
            payload={"sentence": "Meet at the ___.", "wordBank": None, "acceptedAnswers": ["café!"]},
        ),
        "translate": Question(
            type="translate", prompt="Translate the greeting.",
            payload={"sourceText": "A morning greeting", "direction": "vi_to_en",
                     "tokens": [{"id": "t1", "text": "Good"}, {"id": "t2", "text": "morning!"},
                                {"id": "t3", "text": "Hello!"}, {"id": "t4", "text": "night!"}],
                     "acceptedSequences": [["t1", "t2"], ["t3"]],
                     "acceptedAnswers": ["Good morning!", "Lovely morning!"]},
        ),
        "order": Question(
            type="sentence_order", prompt="Arrange the sentence.",
            payload={"tokens": [{"id": "t1", "text": "I"}, {"id": "t2", "text": "study"},
                                {"id": "t3", "text": "today"}],
                     "acceptedSequences": [["t1", "t2", "t3"], ["t3", "t1", "t2"]]},
        ),
    }
    for question in questions.values():
        question.id = uuid4()
        question.activity_id = round_id
        question.source = "round"
        question.explanation = "Feedback after grading"
    session.add_all(questions.values())
    session.flush()
    return questions


def unlock_application(session: Session, data: round_api.Content) -> None:
    session.add_all(
        UserRoundProgress(user_id=data.a.id, round_id=activity.id, status="completed", attempts=1,
                          stars=3, best_score=Decimal("100.0"))
        for activity in data.rounds[:3]
    )
    session.flush()


@pytest.fixture
def application(db: Session, content: round_api.Content) -> dict[str, Question]:
    questions = make_application_questions(db, content.rounds[3].id)
    unlock_application(db, content)
    db.commit()
    return questions


def check_path(question: Question) -> str:
    return f"/api/v1/questions/{question.id}/check"


def submit_path(data: round_api.Content) -> str:
    return f"/api/v1/rounds/{data.rounds[3].id}/submit"


def entry(question: Question, **answer_fields: object) -> dict:
    return {"questionId": str(question.id), "answer": {"type": question.type, **answer_fields}}


CANONICAL = {
    "bank": {"text": "Carefully"},
    "free": {"text": "café!"},
    "translate": {"tokenIds": ["t1", "t2"]},
    "order": {"tokenIds": ["t1", "t2", "t3"]},
}


@pytest.mark.parametrize("key, answer_fields, is_correct", [
    ("bank", {"text": " \tCaReFuLLY\u2003 "}, True),
    ("bank", {"text": "WITH\u2003CARE"}, True),
    ("bank", {"text": "quickly"}, False),
    ("bank", {"text": ""}, False),
    ("bank", {"text": " \t\u2003 "}, False),
    ("free", {"text": "CAFÉ!"}, True),
    ("free", {"text": "CAFE\u0301!"}, False),
    ("order", {"tokenIds": ["t1", "t2", "t3"]}, True),
    ("order", {"tokenIds": ["t2", "t1", "t3"]}, False),
    ("order", {"tokenIds": ["t1", "t2"]}, False),
    ("order", {"tokenIds": ["t3", "t1", "t2"]}, True),
    ("order", {"tokenIds": []}, False),
    ("translate", {"tokenIds": ["t1", "t2"]}, True),
    ("translate", {"tokenIds": ["t2", "t1"]}, False),
    ("translate", {"tokenIds": ["t1"]}, False),
    ("translate", {"tokenIds": ["t3"]}, True),
    ("translate", {"tokenIds": ["t1", "t4"]}, False),
    ("translate", {"tokenIds": []}, False),
    ("translate", {"text": "  GOOD\tMORNING!  "}, True),
    ("translate", {"text": "LOVELY\u2003MORNING!"}, True),
    ("translate", {"text": "Hello!"}, False),
    ("translate", {"text": "Good morning"}, False),
    ("translate", {"text": ""}, False),
    ("translate", {"text": " \t\u2003 "}, False),
])
def test_round4_check_and_submit_agree_for_each_answer(
    client: TestClient, db: Session, content: round_api.Content, application: dict[str, Question],
    key: str, answer_fields: dict, is_correct: bool,
) -> None:
    question = application[key]
    submitted = entry(question, **answer_fields)
    auth = round_api.headers(content.a)
    before = round_api.persisted_state(db, content)
    checked = round_api.success(client.post(check_path(question), headers=auth, json={"answer": submitted["answer"]}))
    assert checked == {
        "questionId": submitted["questionId"], "isCorrect": is_correct,
        "correctAnswer": {"type": question.type, **CANONICAL[key]}, "explanation": question.explanation,
    }
    assert round_api.persisted_state(db, content) == before

    # A different check must not influence how the later submit is graded.
    if not is_correct:
        answer = entry(question, **CANONICAL[key])["answer"]
        assert round_api.success(client.post(check_path(question), headers=auth, json={"answer": answer}))["isCorrect"]
    result = round_api.success(client.post(submit_path(content), headers=auth, json={"answers": [submitted]}))
    by_id = {item["questionId"]: item for item in result["results"]}
    assert by_id[submitted["questionId"]] == checked
    assert (result["correctCount"], result["totalQuestions"]) == (int(is_correct), len(application))


@pytest.mark.parametrize("key, answer, field, code", [
    ("bank", {"type": "translate", "text": "Carefully"}, "type", "INVALID_VALUE"),
    ("translate", {"type": "sentence_order", "tokenIds": ["t1", "t2"]}, "type", "INVALID_VALUE"),
    ("translate", {"type": "translate", "tokenIds": ["another-question"]}, "tokenIds", "INVALID_VALUE"),
    ("translate", {"type": "translate", "tokenIds": ["t1", "t1"]}, "tokenIds", "INVALID_FORMAT"),
    ("order", {"type": "sentence_order", "tokenIds": ["another-question"]}, "tokenIds", "INVALID_VALUE"),
    ("order", {"type": "sentence_order", "tokenIds": ["t1", "t1"]}, "tokenIds", "INVALID_FORMAT"),
])
def test_round4_rejects_wrong_type_and_invalid_tokens_without_writes(
    client: TestClient, db: Session, content: round_api.Content, application: dict[str, Question],
    key: str, answer: dict, field: str, code: str,
) -> None:
    question = application[key]
    auth = round_api.headers(content.a)
    before = round_api.persisted_state(db, content)
    round_api.error(client.post(check_path(question), headers=auth, json={"answer": answer}),
                    422, "validation-error", f"answer.{field}", code)
    valid_first = entry(application["free"], **CANONICAL["free"])
    body = {"answers": [valid_first, {"questionId": str(question.id), "answer": answer}]}
    round_api.error(client.post(submit_path(content), headers=auth, json=body),
                    422, "validation-error", f"answers.1.answer.{field}", code)
    assert round_api.persisted_state(db, content) == before


def test_round4_get_is_allowlisted_and_locked_user_cannot_get_check_or_submit(
    client: TestClient, content: round_api.Content, application: dict[str, Question],
) -> None:
    round_url = f"/api/v1/rounds/{content.rounds[3].id}"
    metadata = round_api.success(client.get(round_url, headers=round_api.headers(content.a)))
    assert metadata["totalQuestions"] == len(application)
    assert {question["id"] for question in metadata["questions"]} == {str(q.id) for q in application.values()}
    assert_no_answers(metadata["questions"])

    locked = round_api.headers(content.b)
    submitted = entry(application["translate"], **CANONICAL["translate"])
    round_api.error(client.get(round_url, headers=locked), 403, "round-locked")
    round_api.error(client.post(check_path(application["translate"]), headers=locked, json={
        "answer": submitted["answer"],
    }), 403, "round-locked")
    round_api.error(client.post(submit_path(content), headers=locked, json={
        "answers": [submitted],
    }), 403, "round-locked")


def test_round4_mixed_score_progress_retry_and_unlock_use_existing_transaction(
    client: TestClient, db: Session, content: round_api.Content, application: dict[str, Question],
) -> None:
    content.a.last_learning_date = today_vn() - timedelta(days=1)
    db.commit()
    auth = round_api.headers(content.a)
    path = submit_path(content)
    answers = [entry(question, **CANONICAL[key]) for key, question in application.items()]
    round_id, next_id = content.rounds[3].id, content.rounds[4].id

    failed = round_api.success(client.post(path, headers=auth, json={"answers": answers[:2]}))
    assert (failed["correctCount"], failed["totalQuestions"], failed["scorePercent"]) == (2, 4, 50.0)
    assert not failed["passed"] and failed["stars"] == 0 and failed["attempts"] == 1
    assert failed["unlocks"]["nextRoundId"] is None
    assert failed["streak"] == {"current": 5, "lastLearningDate": today_vn().isoformat(), "learnedToday": True}
    first_results = {row["questionId"]: row for row in failed["results"]}
    for key in ("translate", "order"):
        question = application[key]
        omitted = first_results[str(question.id)]
        assert omitted["isCorrect"] is False
        assert omitted["correctAnswer"] == {"type": question.type, **CANONICAL[key]}

    passed = round_api.success(client.post(path, headers=auth, json={"answers": answers[:3]}))
    assert (passed["correctCount"], passed["scorePercent"], passed["stars"]) == (3, 75.0, 1)
    assert passed["passed"] and passed["isNewBest"] and passed["attempts"] == 2
    assert passed["unlocks"]["nextRoundId"] == str(next_id)
    assert passed["streak"] == failed["streak"]
    progress = db.get_one(UserRoundProgress, (content.a.id, round_id))
    completed_at = progress.completed_at
    assert progress.status == "completed" and completed_at is not None
    assert db.get_one(UserRoundProgress, (content.a.id, next_id)).status == "unlocked"

    perfect = round_api.success(client.post(path, headers=auth, json={"answers": answers}))
    assert (perfect["scorePercent"], perfect["bestStars"], perfect["attempts"]) == (100.0, 3, 3)
    assert perfect["unlocks"]["nextRoundId"] is None
    retry = round_api.success(client.post(path, headers=auth, json={"answers": []}))
    assert not retry["passed"] and not retry["isNewBest"]
    assert (retry["scorePercent"], retry["bestScorePercent"], retry["bestStars"], retry["attempts"]) == (0.0, 100.0, 3, 4)
    assert retry["unlocks"]["nextRoundId"] is None
    assert progress.status == "completed" and progress.completed_at == completed_at
    assert (progress.attempts, progress.best_score, progress.stars) == (4, Decimal("100.0"), 3)
    assert db.get(UserRoundProgress, (content.b.id, round_id)) is None


def test_fill_blank_canonical_feedback_uses_stored_text_without_the_request_limit(
    client: TestClient, db: Session, content: round_api.Content, application: dict[str, Question],
) -> None:
    question = application["bank"]
    canonical = "word " * 21
    question.payload = {**question.payload, "acceptedAnswers": [canonical, "Carefully"]}
    db.commit()
    auth = round_api.headers(content.a)
    checked = round_api.success(client.post(check_path(question), headers=auth, json={
        "answer": {"type": "fill_blank", "text": "Carefully"},
    }))
    assert checked["isCorrect"] is True
    assert checked["correctAnswer"] == {"type": "fill_blank", "text": canonical}
    round_api.error(client.post(check_path(question), headers=auth, json={
        "answer": {"type": "fill_blank", "text": canonical},
    }), 422, "validation-error", "answer.text", "MAX_LENGTH")
