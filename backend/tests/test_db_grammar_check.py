"""Grammar check HTTP acceptance on guarded PostgreSQL, with real auth and D22."""
import copy
import os
from datetime import date
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from app.models import Question, QuizAnswer, UserTopicProgress
from app.repositories.grammar_repository import GrammarRepository
from app.repositories.round_repository import RoundRepository
from app.services import grammar_service, round_service
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_grammar_api as reads
from tests import test_db_grammar_quiz as quiz
from tests import test_db_level_progress as levels

scratch_engine = reads.scratch_engine
db = reads.db
content = reads.content
client = reads.client
sets = quiz.sets
TYPES = quiz.TYPES


def question(sets, kind, purpose="practice", lesson=None):
    owner = sets.lessons[0] if lesson is None else lesson
    return next(q for q in sets.rows[owner.id, purpose] if q.type == kind)


def answer(kind, correct=True):
    return {"type": kind, "text": "walks" if correct else "wrong"} if kind == "fill_blank" else {
        "type": kind, "optionId": "o1" if correct else "o2",
    }


def post(client, user, qid, value):
    return client.post(f"/api/v1/questions/{qid}/check", json={"answer": value},
                       headers={**levels.auth(user), "X-Request-Id": "grammar-check-test"})


@pytest.mark.parametrize("purpose", ["practice", "quiz"])
@pytest.mark.parametrize("kind", TYPES)
def test_correct_and_wrong_feedback_keep_type_shape_and_real_explanation(client, content, sets, purpose, kind):
    q = question(sets, kind, purpose)
    # Direct check works before GET; no check session or new client fields exist.
    for correct in [True, False]:
        response = post(client, content.a, q.id, answer(kind, correct))
        data = reads.success(response)
        assert response.headers["X-Request-Id"] == "grammar-check-test"
        assert data == {
            "questionId": str(q.id), "isCorrect": correct,
            "correctAnswer": answer(kind), "explanation": q.explanation,
        }
        assert "pairResults" not in data and data["explanation"].strip()


@pytest.mark.parametrize("purpose", ["practice", "quiz"])
@pytest.mark.parametrize("kind", TYPES)
def test_type_mismatch_is_input_error(client, content, sets, purpose, kind):
    q = question(sets, kind, purpose)
    other = "fill_blank" if kind != "fill_blank" else "multiple_choice"
    reads.failure(post(client, content.a, q.id, answer(other)),
                  422, "validation-error", "answer.type", "INVALID_VALUE")


@pytest.mark.parametrize("purpose", ["practice", "quiz"])
@pytest.mark.parametrize("kind", TYPES[:3])
def test_foreign_option_is_validation_error_but_valid_wrong_option_is_feedback(client, content, sets, purpose, kind):
    q = question(sets, kind, purpose)
    reads.failure(post(client, content.a, q.id, {"type": kind, "optionId": "foreign-option"}),
                  422, "validation-error", "answer.optionId", "INVALID_VALUE")
    assert reads.success(post(client, content.a, q.id, answer(kind, False)))["isCorrect"] is False


@pytest.mark.parametrize("body,field,code", [
    ({}, "answer", "REQUIRED"),
    ({"answer": {"type": "multiple_choice"}}, "answer.optionId", "REQUIRED"),
    ({"answer": {"type": "multiple_choice", "optionId": 123}}, "answer.optionId", "INVALID_FORMAT"),
    ({"answer": {"type": "fill_blank", "text": None}}, "answer.text", "INVALID_FORMAT"),
    ({"answer": {"type": "fill_blank", "text": 123}}, "answer.text", "INVALID_FORMAT"),
    ({"answer": {"type": "fill_blank", "text": "x" * 101}}, "answer.text", "MAX_LENGTH"),
    ({"answer": {"type": "multiple_choice", "optionId": "o1", "isCorrect": True}}, "answer.isCorrect", "INVALID_VALUE"),
    ({"answer": {"type": "multiple_choice", "optionId": "o1"}, "scorePercent": 100}, "scorePercent", "INVALID_VALUE"),
])
def test_request_validation_uses_existing_envelope(client, content, sets, body, field, code):
    q = question(sets, "multiple_choice")
    response = client.post(f"/api/v1/questions/{q.id}/check", json=body, headers=levels.auth(content.a))
    reads.failure(response, 422, "validation-error", field, code)
    assert "correctAnswer" not in response.text


def test_auth_bad_uuid_and_absent_question(client, content, sets):
    q = question(sets, "multiple_choice")
    for headers in [{}, {"Authorization": "Bearer invalid-token"}]:
        reads.failure(client.post(f"/api/v1/questions/{q.id}/check", json={"answer": answer(q.type)}, headers=headers),
                      401, "unauthorized")
    reads.failure(post(client, content.a, "bad-uuid", answer(q.type)),
                  422, "validation-error", "questionId", "INVALID_FORMAT")
    reads.failure(post(client, content.a, uuid4(), answer(q.type)), 404, "not-found")


@pytest.mark.parametrize("accepted,text,correct", [
    ("walks", " walks ", True), ("goes home", "\tGOES \n HOME ", True),
    ("Straße", "STRASSE", True), ("đi học", "ĐI HỌC", True), ("đi học", "di hoc", False),
    ("hello!", "hello", False), ("don't", "don’t", False),
    ("walks", "", False), ("walks", " \n\t ", False),
])
def test_fill_blank_normalization_empty_and_punctuation_over_http(db, client, content, sets, accepted, text, correct):
    q = question(sets, "fill_blank")
    q.payload = {"sentence": "Write ___.", "wordBank": None, "acceptedAnswers": [accepted]}
    db.flush()
    data = reads.success(post(client, content.a, q.id, {"type": "fill_blank", "text": text}))
    assert data["isCorrect"] is correct
    assert data["correctAnswer"] == {"type": "fill_blank", "text": accepted}
    assert data["explanation"] == q.explanation


def test_fill_blank_accepts_authored_answer_outside_hint_bank(db, client, content, sets):
    q = question(sets, "fill_blank")
    q.payload = {"sentence": "She ___ daily.", "wordBank": ["goes"], "acceptedAnswers": ["goes", "walks"]}
    db.flush()
    data = reads.success(post(client, content.a, q.id, {"type": "fill_blank", "text": "walks"}))
    assert data["isCorrect"] is True and data["correctAnswer"] == {"type": "fill_blank", "text": "goes"}


@pytest.mark.parametrize("purpose", ["practice", "quiz"])
@pytest.mark.parametrize("kind", TYPES)
def test_locked_level_precedes_payload_validation_and_grading(db, client, content, sets, monkeypatch, kind, purpose):
    q = question(sets, kind, purpose, sets.lessons[2])
    q.payload = {"private-answer": "must not be inspected"}
    db.flush()
    forbidden = MagicMock(side_effect=AssertionError("No payload or grading before access"))
    monkeypatch.setattr(round_service, "stored_payload", forbidden)
    monkeypatch.setattr(round_service, "grade_question", forbidden)
    response = post(client, content.a, q.id, answer(kind))
    reads.failure(response, 403, "level-locked")
    forbidden.assert_not_called()
    for private in ["private-answer", "correctAnswer", "isCorrect", "Private answer explanation"]:
        assert private not in response.text


@pytest.mark.parametrize("source", ["round", "vocabulary", "topic"])
def test_d22_access_after_selection_change_matches_gets_and_is_per_user(db, client, content, sets, source):
    lesson = sets.lessons[2]
    q = question(sets, "multiple_choice", lesson=lesson)
    content.a.selected_level_id = content.levels[2].id
    content.progress(db, source, content.a, 3)
    content.a.selected_level_id = content.levels[0].id
    db.flush()
    assert reads.success(reads.get(client, content.a, lesson))["id"] == str(lesson.id)
    assert reads.success(quiz.get(client, content.a, lesson.id))["totalQuestions"] == 4
    assert reads.success(post(client, content.a, q.id, answer(q.type)))["isCorrect"] is True
    reads.failure(post(client, content.b, q.id, answer(q.type)), 403, "level-locked")


def test_completed_level_and_no_selection_allow_check(db, client, content, sets):
    q = question(sets, "multiple_choice", lesson=sets.lessons[2])
    for topic in content.topics[2]:
        db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="completed", stars=10))
    db.flush()
    assert reads.success(post(client, content.a, q.id, answer(q.type)))["isCorrect"]
    content.b.selected_level_id = None
    db.flush()
    assert reads.success(post(client, content.b, q.id, answer(q.type)))["isCorrect"]


@pytest.mark.parametrize("purpose", ["practice", "quiz"])
@pytest.mark.parametrize("explanation", [None, "", " \t"])
def test_missing_explanation_for_wrong_grammar_is_safe_server_error(db, client, content, sets, purpose, explanation):
    q = question(sets, "sentence_correction", purpose)
    q.explanation = explanation
    db.flush()
    response = post(client, content.a, q.id, answer(q.type, False))
    reads.failure(response, 500, "internal-error")
    for private in ["correctAnswer", "correctOptionId", "options", "walks"]:
        assert private not in response.text


@pytest.mark.parametrize("kind", TYPES)
def test_correct_grammar_still_allows_null_explanation(db, client, content, sets, kind):
    q = question(sets, kind)
    q.explanation = None
    db.flush()
    assert reads.success(post(client, content.a, q.id, answer(kind)))["explanation"] is None


def test_invalid_payload_in_open_level_is_server_error(db, client, content, sets):
    q = question(sets, "multiple_choice")
    q.payload = {"options": [], "correctOptionId": "private-payload-answer"}
    db.flush()
    response = post(client, content.a, q.id, answer(q.type))
    reads.failure(response, 500, "internal-error")
    for private in ["private-payload-answer", "correctOptionId", "payload"]:
        assert private not in response.text


@pytest.mark.parametrize("case", ["missing_owner_id", "missing_owner", "purpose", "activity", "topic", "type", "source"])
def test_legacy_broken_metadata_is_internal_content_error_not_forbidden(db, client, content, sets, monkeypatch, case):
    original = question(sets, "multiple_choice")
    # FK/CHECKs prevent these rows in PostgreSQL. A lookup double tests legacy
    # handling without disabling constraints or writing corrupt database data.
    values: dict[str, object] = {
        "id": original.id, "source": "grammar", "grammar_lesson_id": original.grammar_lesson_id,
        "purpose": "practice", "type": "multiple_choice", "prompt": "Legacy",
        "payload": copy.deepcopy(original.payload), "explanation": "Private legacy answer",
    }
    if case == "missing_owner_id":
        values["grammar_lesson_id"] = None
    elif case == "missing_owner":
        values["grammar_lesson_id"] = uuid4()
    elif case == "purpose":
        values["purpose"] = None
    elif case == "activity":
        values["activity_id"] = uuid4()
    elif case == "topic":
        values["topic_id"] = uuid4()
    elif case == "type":
        values["type"] = "learn_card"
    else:
        values["source"] = "legacy-unknown"
    broken = Question(**values)
    monkeypatch.setattr(RoundRepository, "question_by_id", lambda *_: broken)
    response = post(client, content.a, original.id, answer(original.type))
    reads.failure(response, 500, "internal-error")
    assert "Private legacy answer" not in response.text and "correctAnswer" not in response.text


def test_repeated_checks_preserve_existing_history_streak_progress_and_content(db, client, content, sets, monkeypatch):
    q = question(sets, "multiple_choice", "quiz")
    attempt = reads.add_attempt(db, content.a, 70, lesson=sets.lessons[0])
    db.add(QuizAnswer(attempt_id=attempt.id, question_id=q.id, is_correct=True, answer=answer(q.type)))
    content.progress(db, "round", content.a, 1, attempts=2, stars=1)
    content.progress(db, "vocabulary", content.a, 1)
    content.a.current_streak = 8
    content.a.last_learning_date = date(2026, 11, 29)
    db.flush()
    before = reads.database_rows(db)
    forbidden = MagicMock(side_effect=AssertionError("Check must not touch streak or commit"))
    monkeypatch.setattr(round_service, "touch", forbidden)
    monkeypatch.setattr(db, "commit", forbidden)
    with levels.sql_log(db) as queries:
        for _ in range(3):
            for purpose in ["practice", "quiz"]:
                for kind in TYPES:
                    row = question(sets, kind, purpose)
                    reads.success(post(client, content.a, row.id, answer(kind, False)))
    assert all(statement.lstrip().upper().startswith("SELECT") for statement in queries)
    forbidden.assert_not_called()
    assert not db.dirty and not db.new and not db.deleted
    assert reads.database_rows(db) == before


def test_check_reads_only_one_question_and_one_level_snapshot(db, client, content, sets, monkeypatch):
    q = question(sets, "sentence_completion")
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(grammar_service, "get_user_level_progress", spy)
    no_set = MagicMock(side_effect=AssertionError("Check must not load a whole question set"))
    monkeypatch.setattr(GrammarRepository, "get_questions", no_set)
    with levels.sql_log(db) as small:
        reads.success(post(client, content.a, q.id, answer(q.type)))
    spy.assert_called_once()
    db.add_all([Question(source="grammar", grammar_lesson_id=q.grammar_lesson_id, purpose="quiz",
                         type="multiple_choice", prompt="More", explanation="More feedback",
                         payload=quiz.payload("multiple_choice")) for _ in range(80)])
    db.flush()
    spy.reset_mock()
    with levels.sql_log(db) as large:
        reads.success(post(client, content.a, q.id, answer(q.type)))
    spy.assert_called_once()
    assert len(levels.business_reads_after_auth(small)) == len(levels.business_reads_after_auth(large)) == 6
    no_set.assert_not_called()
    db.expunge(content.a)
    with levels.sql_log(db) as cold:
        reads.success(post(client, content.a, q.id, answer(q.type)))
    assert len(levels.business_reads_after_auth(cold)) == 6
    assert len(cold) == 7
