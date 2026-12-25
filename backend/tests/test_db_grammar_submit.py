"""Grammar D21 submit, partial history, atomicity and streak on scratch PostgreSQL."""
import copy
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.main import app
from app.models import GrammarLesson, Level, Question, QuizAnswer, QuizAttempt, Topic, User, UserTopicProgress
from app.repositories.grammar_repository import GrammarRepository
from app.schemas.grammar import SubmitGrammarQuizRequest
from app.schemas.quiz import SubmitVocabularyQuizRequest
from app.services import grammar_submission_service as service
from app.services import quiz_submission_service as vocabulary_submit
from app.services import streak_service
from tests import test_db_grammar_api as reads
from tests import test_db_grammar_quiz as quiz
from tests import test_db_level_progress as levels

scratch_engine = reads.scratch_engine
db = reads.db
content = reads.content
client = reads.client
sets = quiz.sets
PATH = "/api/v1/grammar/quiz/submit"
NOW = datetime(2026, 12, 1, 17, 30, tzinfo=UTC)  # Dec 2 in Vietnam, Dec 1 in UTC.
TODAY = streak_service.today_vn(NOW)


class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is None else NOW.astimezone(tz)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(service, "datetime", FixedDatetime)


@pytest.fixture
def prepared(db, sets):
    # Release setup savepoint so a request rollback cannot discard its fixture.
    db.commit()
    return sets


def submission(lesson, rows, correct=None):
    limit = len(rows) if correct is None else correct
    values = []
    for index, q in enumerate(rows):
        value = {"type": q.type, "text": " \tWALKS " if index < limit else ""} if q.type == "fill_blank" else {
            "type": q.type, "optionId": "o1" if index < limit else "o2",
        }
        values.append({"questionId": str(q.id), "answer": value})
    return {"grammarLessonId": str(lesson.id), "answers": values}


def post(client, user, body):
    return client.post(PATH, headers={**levels.auth(user), "X-Request-Id": "grammar-submit-test"}, json=body)


def counts(db):
    return [db.scalar(select(func.count()).select_from(model)) for model in [QuizAttempt, QuizAnswer]]


def assert_score(data, total, correct, percent, passed):
    assert (data["totalQuestions"], data["correctCount"], data["scorePercent"], data["passed"]) == (
        total, correct, percent, passed,
    )
    assert len(data["results"]) == total
    assert [q["questionId"] for q in data["results"]] == sorted(q["questionId"] for q in data["results"])
    assert len({q["questionId"] for q in data["results"]}) == total
    for result in data["results"]:
        assert set(result) == {"questionId", "isCorrect", "correctAnswer", "explanation"}
        if not result["isCorrect"]:
            assert result["explanation"].strip()


def test_full_submit_preserves_original_answers_and_stable_feedback(db, client, content, prepared):
    lesson = prepared.lessons[0]
    rows = prepared.rows[lesson.id, "quiz"]
    body = submission(lesson, list(reversed(rows)))
    with levels.sql_log(db) as statements:
        response = post(client, content.a, body)
    data = reads.success(response)
    assert response.headers["X-Request-Id"] == "grammar-submit-test"
    assert set(data) == {"quizAttemptId", "kind", "totalQuestions", "correctCount", "scorePercent",
                         "passed", "results", "streak", "completedAt"}
    assert data["kind"] == "grammar_quiz" and data["completedAt"] == "2026-12-01T17:30:00Z"
    pool_reads = [sql for sql in statements if "FROM questions" in " ".join(sql.split())]
    assert len(pool_reads) == 1 and "questions.id IN" not in pool_reads[0]
    assert any("FOR UPDATE" in sql and "FROM users" in sql for sql in statements)
    assert_score(data, 6, 6, 100.0, True)
    assert {q["correctAnswer"]["type"] for q in data["results"]} == set(quiz.TYPES)
    attempt = db.get(QuizAttempt, UUID(data["quizAttemptId"]))
    assert (attempt.user_id, attempt.grammar_lesson_id, attempt.topic_id, attempt.kind) == (
        content.a.id, lesson.id, None, "grammar_quiz",
    )
    assert (attempt.total_questions, attempt.correct_count, attempt.score_percent, attempt.completed_at) == (
        6, 6, Decimal("100.0"), NOW,
    )
    assert {str(a.question_id): (a.answer, a.is_correct) for a in attempt.answers} == {
        item["questionId"]: (item["answer"], True) for item in body["answers"]
    }
    assert data["streak"] == {"current": 1, "lastLearningDate": TODAY.isoformat(), "learnedToday": True}


@pytest.mark.parametrize("sent,correct,percent,passed", [(0, 0, 0.0, False), (1, 1, 16.6, False),
                                                       (4, 4, 66.6, False), (6, 3, 50.0, False)])
def test_partial_or_empty_answers_use_full_denominator_and_store_only_sent(db, client, content, prepared, sent, correct, percent, passed):
    lesson = prepared.lessons[0]
    rows = sorted(prepared.rows[lesson.id, "quiz"], key=lambda q: q.id, reverse=True)
    data = reads.success(post(client, content.a, submission(lesson, rows[:sent], correct)))
    assert_score(data, 6, correct, percent, passed)
    assert counts(db) == [1, sent]
    attempt = db.get(QuizAttempt, UUID(data["quizAttemptId"]))
    assert attempt.total_questions == 6 and len(attempt.answers) == sent
    sent_ids = {q.id for q in rows[:sent]}
    assert {row.question_id for row in attempt.answers} == sent_ids
    feedback = {UUID(result["questionId"]): result["isCorrect"] for result in data["results"]}
    assert {row.question_id: row.is_correct for row in attempt.answers} == {qid: feedback[qid] for qid in sent_ids}
    for result in data["results"]:
        assert result["correctAnswer"]["type"] == next(q.type for q in rows if str(q.id) == result["questionId"])
        if UUID(result["questionId"]) not in sent_ids:
            assert result["isCorrect"] is False and result["correctAnswer"]
    assert content.a.last_learning_date == TODAY and data["streak"]["current"] == 1


def test_sent_empty_text_is_history_not_an_omitted_answer(db, client, content, prepared):
    lesson = prepared.lessons[0]
    q = next(q for q in prepared.rows[lesson.id, "quiz"] if q.type == "fill_blank")
    body = {"grammarLessonId": str(lesson.id), "answers": [
        {"questionId": str(q.id), "answer": {"type": "fill_blank", "text": ""}},
    ]}
    data = reads.success(post(client, content.a, body))
    assert_score(data, 6, 0, 0.0, False)
    assert counts(db) == [1, 1]
    row = db.scalar(select(QuizAnswer))
    assert row.answer == {"type": "fill_blank", "text": ""} and not row.is_correct


@pytest.mark.parametrize("total,correct,percent,passed", [(7, 5, 71.4, True), (10, 7, 70.0, True),
                                                        (19, 13, 68.4, False), (21, 21, 100.0, True)])
def test_floor_thresholds_and_no_vocabulary_maximum(db, client, content, prepared, total, correct, percent, passed):
    lesson = prepared.lessons[0]
    rows = list(prepared.rows[lesson.id, "quiz"])
    extra = [Question(source="grammar", grammar_lesson_id=lesson.id, purpose="quiz", type="multiple_choice",
                      prompt="More", payload=quiz.payload("multiple_choice"), explanation="Feedback")
             for _ in range(total - len(rows))]
    db.add_all(extra)
    db.commit()
    data = reads.success(post(client, content.a, submission(lesson, rows + extra, correct)))
    assert_score(data, total, correct, percent, passed)
    assert counts(db) == [1, total]


@pytest.mark.parametrize("case", ["missing", "null", "not_array", "bad_lesson", "bad_question", "missing_answer",
                                    "bad_text", "long_text", "forged_score", "forged_correct"])
def test_request_shape_errors_do_not_write(db, client, content, prepared, case):
    lesson = prepared.lessons[0]
    body = submission(lesson, prepared.rows[lesson.id, "quiz"][:1])
    if case == "missing":
        body.pop("answers")
    elif case == "null":
        body["answers"] = None
    elif case == "not_array":
        body["answers"] = {}
    elif case == "bad_lesson":
        body["grammarLessonId"] = "bad"
    elif case == "bad_question":
        body["answers"][0]["questionId"] = "bad"
    elif case == "missing_answer":
        body["answers"][0].pop("answer")
    elif case in ["bad_text", "long_text"]:
        body["answers"][0]["answer"] = {"type": "fill_blank", "text": 5 if case == "bad_text" else "x" * 101}
    elif case == "forged_score":
        body["scorePercent"] = 100
    else:
        body["answers"][0]["answer"]["isCorrect"] = True
    before = reads.database_rows(db)
    reads.failure(post(client, content.a, body), 422, "validation-error")
    assert reads.database_rows(db) == before


@pytest.mark.parametrize("case", ["duplicate", "practice", "other_lesson", "round", "vocabulary", "unknown", "type", "option"])
def test_membership_and_answers_are_all_or_nothing(db, client, content, prepared, case):
    lesson = prepared.lessons[0]
    body = submission(lesson, prepared.rows[lesson.id, "quiz"][:1])
    field = "answers.0.questionId"
    if case == "duplicate":
        body["answers"].append(copy.deepcopy(body["answers"][0]))
        field = "answers.1.questionId"
    elif case == "practice":
        body["answers"][0]["questionId"] = str(prepared.rows[lesson.id, "practice"][0].id)
    elif case == "other_lesson":
        body["answers"][0]["questionId"] = str(prepared.rows[prepared.lessons[1].id, "quiz"][0].id)
    elif case in ["round", "vocabulary"]:
        source = "round" if case == "round" else "vocabulary_quiz"
        body["answers"][0]["questionId"] = str(db.scalar(select(Question.id).where(Question.source == source)))
    elif case == "unknown":
        body["answers"][0]["questionId"] = str(uuid4())
    elif case == "type":
        body["answers"][0]["answer"] = {"type": "fill_blank", "text": "walks"}
        field = "answers.0.answer.type"
    else:
        body["answers"][0]["answer"]["optionId"] = "foreign"
        field = "answers.0.answer.optionId"
    before = reads.database_rows(db)
    response = post(client, content.a, body)
    reads.failure(response, 422, "validation-error", field, "INVALID_VALUE")
    assert "correctAnswer" not in response.text
    assert reads.database_rows(db) == before


def test_auth_missing_lesson_and_locked_level_before_any_payload_or_grade(db, client, content, prepared, monkeypatch):
    lesson = prepared.lessons[2]
    body = submission(lesson, [])
    reads.failure(client.post(PATH, json=body), 401, "unauthorized")
    reads.failure(post(client, content.a, {"grammarLessonId": str(uuid4()), "answers": []}), 404, "not-found")
    forbidden = MagicMock(side_effect=AssertionError("No quiz content before Level access"))
    monkeypatch.setattr(GrammarRepository, "get_questions", forbidden)
    monkeypatch.setattr(service, "stored_payload", forbidden)
    monkeypatch.setattr(service, "grade_question", forbidden)
    before = reads.database_rows(db)
    response = post(client, content.a, body)
    reads.failure(response, 403, "level-locked")
    forbidden.assert_not_called()
    assert "correctAnswer" not in response.text and reads.database_rows(db) == before


@pytest.mark.parametrize("source", ["round", "vocabulary", "topic"])
def test_d22_reselection_and_other_users_have_independent_rights(db, client, content, prepared, source):
    lesson = prepared.lessons[2]
    content.a.selected_level_id = content.levels[2].id
    content.progress(db, source, content.a, 3)
    content.a.selected_level_id = content.levels[0].id
    db.commit()
    reads.success(reads.get(client, content.a, lesson))
    reads.success(quiz.get(client, content.a, lesson.id))
    body = submission(lesson, prepared.rows[lesson.id, "quiz"])
    assert reads.success(post(client, content.a, body))["passed"]
    before = counts(db)
    reads.failure(post(client, content.b, body), 403, "level-locked")
    assert counts(db) == before


def test_completed_level_is_allowed(db, client, content, prepared):
    for topic in content.topics[2]:
        db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="completed", stars=10))
    db.commit()
    lesson = prepared.lessons[2]
    assert reads.success(post(client, content.a, submission(lesson, [])))["totalQuestions"] == 4


def test_empty_quiz_is_safe_500_but_get_remains_200(db, client, content, prepared):
    lesson = GrammarLesson(level_id=content.levels[0].id, title="Empty", explanation="Markdown",
                           example="Example", order_index=99)
    db.add(lesson)
    db.commit()
    assert reads.success(quiz.get(client, content.a, lesson.id))["questions"] == []
    before = reads.database_rows(db)
    response = post(client, content.a, submission(lesson, []))
    reads.failure(response, 500, "internal-error")
    assert "correctAnswer" not in response.text and reads.database_rows(db) == before


@pytest.mark.parametrize("case", ["payload", "type", "missing_explanation", "blank_explanation", "wrong_without_explanation"])
def test_broken_internal_content_cannot_reduce_set_or_save_history(db, client, content, prepared, case):
    lesson = prepared.lessons[0]
    q = prepared.rows[lesson.id, "quiz"][0]
    if case == "payload":
        q.payload = {"private-answer": "must not leak"}
    elif case == "type":
        q.type = "sentence_order"
    else:
        q.explanation = " \t" if case == "blank_explanation" else None
    db.commit()
    body = submission(lesson, [q], 0) if case == "wrong_without_explanation" else submission(lesson, [])
    before = reads.database_rows(db)
    response = post(client, content.a, body)
    reads.failure(response, 500, "internal-error")
    for private in ["correctAnswer", "private-answer", "payload", "acceptedAnswers", "correctOptionId"]:
        assert private not in response.text
    assert reads.database_rows(db) == before


def test_correct_answers_may_have_null_explanation(db, client, content, prepared):
    lesson = prepared.lessons[0]
    rows = prepared.rows[lesson.id, "quiz"]
    for q in rows:
        q.explanation = None
    db.commit()
    data = reads.success(post(client, content.a, submission(lesson, rows)))
    assert data["passed"] and all(result["explanation"] is None for result in data["results"])


def test_retries_append_attempts_and_best_scores_are_per_user(db, client, content, prepared):
    lesson = prepared.lessons[0]
    rows = prepared.rows[lesson.id, "quiz"]
    first = reads.success(post(client, content.a, submission(lesson, rows)))
    before = reads.database_rows(db)
    second = reads.success(post(client, content.a, submission(lesson, rows, 0)))
    other = reads.success(post(client, content.b, submission(lesson, rows, 3)))
    assert len({first["quizAttemptId"], second["quizAttemptId"], other["quizAttemptId"]}) == 3
    assert reads.success(reads.get(client, content.a, lesson))["bestScorePercent"] == 100.0
    assert reads.success(reads.get(client, content.b, lesson))["bestScorePercent"] == 50.0
    for user, score in [(content.a, 100.0), (content.b, 50.0)]:
        listed = reads.success(reads.get(client, user))["items"]
        assert next(item for item in listed if item["id"] == str(lesson.id))["bestScorePercent"] == score
    after = reads.database_rows(db)
    assert all(row in after["quiz_attempts"] for row in before["quiz_attempts"])
    assert all(row in after["quiz_answers"] for row in before["quiz_answers"])
    for name in before.keys() - {"users", "quiz_attempts", "quiz_answers"}:
        assert before[name] == after[name]


@pytest.mark.parametrize("last,current,expected,sent", [(None, 0, 1, 0), (TODAY, 4, 4, 0),
    (TODAY - timedelta(days=1), 4, 5, 6), (TODAY - timedelta(days=3), 4, 1, 6)])
def test_streak_clock_rules_for_valid_failing_and_empty_submissions(db, client, content, prepared, last, current, expected, sent):
    content.a.current_streak, content.a.last_learning_date = current, last
    db.commit()
    lesson = prepared.lessons[0]
    data = reads.success(post(client, content.a, submission(lesson, prepared.rows[lesson.id, "quiz"][:sent], 0)))
    assert not data["passed"] and data["streak"]["current"] == expected
    assert content.a.current_streak == expected and content.a.last_learning_date == TODAY
    assert data["streak"]["lastLearningDate"] == TODAY.isoformat()


@pytest.mark.parametrize("stage", ["answer", "touch", "flush", "commit"])
def test_postgresql_rollback_after_actual_writes_at_each_failure(db, client, content, prepared, monkeypatch, stage):
    lesson = prepared.lessons[0]
    content.a.current_streak, content.a.last_learning_date = 4, TODAY - timedelta(days=1)
    db.commit()
    before = reads.database_rows(db)
    seen = []
    conn = db.connection()

    def observe_and_fail():
        seen.append((conn.scalar(select(func.count()).select_from(QuizAttempt)),
                     conn.scalar(select(func.count()).select_from(QuizAnswer))))
        raise RuntimeError("injected persistence failure")

    def after_write(_conn, _cursor, statement, _parameters, _context, _many):
        normalized = statement.lstrip().upper()
        if stage == "answer" and normalized.startswith("INSERT INTO QUIZ_ANSWERS"):
            observe_and_fail()
        if stage == "flush" and normalized.startswith("UPDATE USERS"):
            observe_and_fail()

    event.listen(conn, "after_cursor_execute", after_write)
    original_touch = streak_service.touch
    if stage == "touch":
        def broken_touch(user, *, today):
            original_touch(user, today=today)
            db.flush()
            observe_and_fail()
        monkeypatch.setattr(streak_service, "touch", broken_touch)
    if stage == "commit":
        def broken_commit():
            db.flush()
            observe_and_fail()
        monkeypatch.setattr(db, "commit", broken_commit)
    try:
        with TestClient(app, raise_server_exceptions=False) as errors_client:
            response = post(errors_client, content.a, submission(lesson, prepared.rows[lesson.id, "quiz"]))
        reads.failure(response, 500, "internal-error")
    finally:
        event.remove(conn, "after_cursor_execute", after_write)
    assert seen and seen[0][0] == 1 and seen[0][1] == 6  # Actual rows existed before rollback.
    assert reads.database_rows(db) == before
    assert (content.a.current_streak, content.a.last_learning_date) == (4, TODAY - timedelta(days=1))


@pytest.mark.parametrize("mixed", [False, True])
def test_concurrent_submits_share_user_lock_and_do_not_double_increment(scratch_engine, monkeypatch, mixed):
    monkeypatch.setattr(vocabulary_submit, "datetime", FixedDatetime)
    with Session(scratch_engine) as setup:
        level = Level(name="Concurrent", order_index=90 + int(mixed))
        setup.add(level)
        setup.flush()
        user = User(username=uuid4().hex, email=uuid4().hex + "@example.test", password_hash="test-only",
                    selected_level_id=level.id, current_streak=4, last_learning_date=TODAY - timedelta(days=1))
        lesson = GrammarLesson(level_id=level.id, title="Concurrent", explanation="Markdown", example="Example", order_index=1)
        topic = Topic(level_id=level.id, name="Concurrent", order_index=1)
        setup.add_all([user, lesson, topic])
        setup.flush()
        questions = [Question(grammar_lesson_id=lesson.id, source="grammar", purpose="quiz", type="multiple_choice",
                              prompt="Choose", explanation="Feedback", payload=quiz.payload("multiple_choice")) for _ in range(2)]
        vocabulary = [Question(topic_id=topic.id, source="vocabulary_quiz", type="multiple_choice", prompt="Choose",
                              payload=quiz.payload("multiple_choice")) for _ in range(5)]
        setup.add_all(questions + vocabulary)
        setup.flush()
        grammar_request = SubmitGrammarQuizRequest.model_validate(submission(lesson, questions))
        vocabulary_request = SubmitVocabularyQuizRequest.model_validate({"topicId": str(topic.id), "answers": [
            {"questionId": str(q.id), "answer": {"type": "multiple_choice", "optionId": "o1"}} for q in vocabulary]})
        user_id = user.id
        setup.commit()
    ready = Barrier(2)

    def submit(index):
        with Session(scratch_engine) as session:
            current = session.get(User, user_id)
            ready.wait(timeout=15)
            if mixed and index == 1:
                return vocabulary_submit.submit_vocabulary_quiz(session, current, vocabulary_request)
            return service.submit_grammar_quiz(session, current, grammar_request)

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = [future.result(timeout=30) for future in [workers.submit(submit, n) for n in range(2)]]
    assert [result.streak.current for result in results] == [5, 5]
    with Session(scratch_engine) as verify:
        attempts = verify.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user_id)).all()
        assert {attempt.id for attempt in attempts} == {result.quiz_attempt_id for result in results}
        assert len(attempts) == 2 and verify.get(User, user_id).current_streak == 5
        assert sorted(len(attempt.answers) for attempt in attempts) == ([2, 5] if mixed else [2, 2])
