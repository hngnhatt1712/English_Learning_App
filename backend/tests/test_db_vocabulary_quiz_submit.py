"""HTTP contract and transaction tests on guarded, migrated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from app.models import (
    GrammarLesson,
    Question,
    QuizAnswer,
    QuizAttempt,
    User,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
)
from app.schemas.quiz import SubmitVocabularyQuizRequest
from app.services import streak_service
from app.services.quiz_submission_service import submit_vocabulary_quiz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests import test_db_round_api as rounds
from tests import test_db_vocabulary_quiz as quiz

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content
client = rounds.client
pool = quiz.pool
PATH = "/api/v1/vocabulary/quiz/submit"


def submission(topic, rows, correct):
    items = []
    for index, row in enumerate(rows):
        right = index < correct
        if row.type == "translate":
            answer = {"type": row.type, "tokenIds": ["t1" if right else "t2"]}
        elif row.type == "fill_blank":
            answer = {"type": row.type, "text": " Cat " if right else ""}
        else:
            answer = {"type": row.type, "optionId": "o1" if right else "o2"}
        items.append({"questionId": str(row.id), "answer": answer})
    return {"topicId": str(topic.id), "answers": items}


def counts(db, *models):
    return [db.scalar(select(func.count()).select_from(model)) for model in models]


def post(client, user, body):
    return client.post(PATH, headers=rounds.headers(user), json=body)


def test_feedback_and_history_preserve_order_and_original_answer(pool, db, client):
    c, rows = pool
    body = submission(c.topic, [rows[i] for i in (7, 0, 2, 3, 1)], 4)
    body["answers"][0]["answer"] = {"type": "translate", "text": "   CAT  "}
    headers = rounds.headers(c.a)
    rounds.complete_first(db, c)
    rounds.success(rounds.action(client, c))
    db.add(UserTopicProgress(user_id=c.a.id, topic_id=c.topic.id, status="unlocked", stars=3))
    db.commit()
    progress = (UserTopicProgress, UserRoundProgress, UserVocabularyProgress)
    initial = [db.execute(select(model.__table__)).all() for model in progress]
    lesson_url = f"/api/v1/lessons/{c.lesson.id}"
    topics_query = {"levelId": str(c.level.id)}
    lesson_before = rounds.success(client.get(lesson_url, headers=headers))
    topics_before = rounds.success(client.get("/api/v1/topics", headers=headers, params=topics_query))
    expected = [rounds.success(client.post(
        f"/api/v1/questions/{item['questionId']}/check", headers=rounds.headers(c.a), json={"answer": item["answer"]},
    )) for item in body["answers"]]
    result = rounds.success(post(client, c.a, body))
    assert set(result) == {"quizAttemptId", "kind", "totalQuestions", "correctCount", "scorePercent",
                           "passed", "results", "completedAt", "streak"}
    assert result["results"] == expected
    assert expected[0]["correctAnswer"] == {"type": "translate", "tokenIds": ["t1"]}
    db.expire_all()
    attempt = db.get(QuizAttempt, UUID(result["quizAttemptId"]))
    assert attempt.user_id == c.a.id and attempt.topic_id == c.topic.id and attempt.grammar_lesson_id is None
    assert attempt.kind == result["kind"] == "vocabulary_quiz"
    assert result["completedAt"].endswith("Z")
    assert attempt.completed_at == datetime.fromisoformat(result["completedAt"])
    assert result["streak"] == {"current": c.a.current_streak, "lastLearningDate": c.a.last_learning_date.isoformat(),
                                "learnedToday": True}
    assert (attempt.total_questions, attempt.correct_count, attempt.score_percent) == (5, 4, Decimal("80.0"))
    assert (result["totalQuestions"], result["correctCount"], result["scorePercent"], result["passed"]) == (5, 4, 80, True)
    stored = {str(row.question_id): (row.answer, row.is_correct) for row in attempt.answers}
    assert stored == {item["questionId"]: (item["answer"], feedback["isCorrect"])
                      for item, feedback in zip(body["answers"], expected, strict=True)}
    ids = [attempt.id]
    for user in (c.b, c.a):
        attempt_id = UUID(rounds.success(post(client, user, body))["quizAttemptId"])
        assert db.get(QuizAttempt, attempt_id).user_id == user.id
        ids.append(attempt_id)
    assert len(set(ids)) == 3
    assert [db.execute(select(model.__table__)).all() for model in progress] == initial
    assert rounds.success(client.get(lesson_url, headers=headers)) == lesson_before
    assert rounds.success(client.get("/api/v1/topics", headers=headers, params=topics_query)) == topics_before


@pytest.mark.parametrize(("length", "correct", "percent", "passed"), [
    (19, 13, 68.4, False), (10, 7, 70.0, True), (20, 20, 100.0, True),
])
def test_score_on_direct_submit(pool, db, client, length, correct, percent, passed):
    c, rows = pool
    c.a.last_learning_date = streak_service.today_vn() - timedelta(days=1)
    db.commit()
    with rounds.sql_log(db) as statements:
        result = rounds.success(post(client, c.a, submission(c.topic, rows[:length], correct)))
    pool_reads = [sql for sql in statements if "FROM questions " in " ".join(sql.split())]
    assert len(pool_reads) == 1 and "questions.id IN (" in pool_reads[0]
    assert (result["totalQuestions"], result["correctCount"], result["scorePercent"], result["passed"]) == (
        length, correct, percent, passed)
    db.expire_all()
    attempt = db.get(QuizAttempt, UUID(result["quizAttemptId"]))
    assert (attempt.total_questions, attempt.correct_count, attempt.score_percent) == (length, correct, Decimal(str(percent)))
    assert len(attempt.answers) == length and result["streak"]["current"] == c.a.current_streak == 5


def test_rejections_leave_no_history_or_streak(pool, db, client):
    c, rows = pool
    yesterday = streak_service.today_vn() - timedelta(days=1)
    c.a.last_learning_date = yesterday
    lesson = GrammarLesson(level_id=c.level.id, title="Grammar fixture", explanation="Markdown",
                           example="Example", order_index=1)
    grammar = Question(id=uuid4(), source="grammar", grammar_lesson=lesson, purpose="quiz",
                       type="multiple_choice", prompt="Grammar", payload=quiz.PAYLOADS["multiple_choice"])
    db.add(grammar)
    db.commit()
    before = counts(db, QuizAttempt, QuizAnswer)

    def rejected(response, status=422, kind="validation-error", field=None, code=None):
        error = rounds.error(response, status, kind, field, code)
        assert error["data"] is None and "correctAnswer" not in response.text
        assert counts(db, QuizAttempt, QuizAnswer) == before
        db.refresh(c.a)
        assert (c.a.current_streak, c.a.last_learning_date) == (4, yesterday)

    body = submission(c.topic, rows[:5], 5)
    rejected(client.post(PATH, json=body), 401, "unauthorized")
    rejected(post(client, c.a, {**body, "topicId": "bad"}), field="topicId", code="INVALID_FORMAT")
    rejected(post(client, c.a, {**body, "topicId": str(uuid4())}), 404, "not-found")
    rejected(post(client, c.a, {**body, "topicId": str(c.locked_topic.id)}), 403, "topic-locked")
    for length, code in ((4, "MIN_LENGTH"), (21, "MAX_LENGTH")):
        rejected(post(client, c.a, submission(c.topic, rows[:length], length)), field="answers", code=code)

    other = db.scalar(select(Question.id).where(Question.topic_id == c.locked_topic.id))
    unsupported = db.scalar(select(Question.id).where(Question.topic_id == c.topic.id, Question.type == "sentence_order"))
    foreign_ids = [other, unsupported, uuid4(), grammar.id, c.choices[0].id, rows[0].id]
    for question_id in foreign_ids:
        body["answers"][4]["questionId"] = str(question_id)
        rejected(post(client, c.a, body), field="answers.4.questionId", code="INVALID_VALUE")
    body["answers"][4]["questionId"] = "bad"
    rejected(post(client, c.a, body), field="answers.4.questionId", code="INVALID_FORMAT")
    body = submission(c.topic, rows[:5], 5)
    for index, answer, suffix, code in [
        (2, {"type": "picture_choice", "optionId": "o1"}, "type", "INVALID_VALUE"),
        (1, {"type": "picture_choice", "optionId": "outside"}, "optionId", "INVALID_VALUE"),
        (3, {"type": "translate", "tokenIds": ["outside"]}, "tokenIds", "INVALID_VALUE"),
        (3, {"type": "translate", "tokenIds": ["t1", "t1"]}, "tokenIds", "INVALID_FORMAT"),
        (3, {"type": "translate", "tokenIds": ["t1"], "text": "cat"}, "text", "INVALID_VALUE"),
        (3, {"type": "translate"}, "text", "REQUIRED"),
        (2, {"type": "fill_blank", "text": "cat", "isCorrect": True}, "isCorrect", "INVALID_VALUE"),
    ]:
        body = submission(c.topic, rows[:5], 5)
        body["answers"][index]["answer"] = answer
        rejected(post(client, c.a, body), field=f"answers.{index}.answer.{suffix}", code=code)


def test_rollback_after_flushed_attempt_answers_and_streak(pool, db, client, monkeypatch):
    c, rows = pool
    yesterday = streak_service.today_vn() - timedelta(days=1)
    c.a.last_learning_date = yesterday
    db.commit()
    before = counts(db, QuizAttempt, QuizAnswer)
    observed = []

    touch = streak_service.touch

    def fail_during_streak(user, *, today):
        touch(user, today=today)
        db.flush()
        observed.append((*counts(db, QuizAttempt, QuizAnswer), c.a.current_streak))
        raise RuntimeError("simulated streak failure after flush")

    monkeypatch.setattr(streak_service, "touch", fail_during_streak)
    rounds.error(post(client, c.a, submission(c.topic, rows[:5], 5)), 500, "internal-error")
    assert observed == [(before[0] + 1, before[1] + 5, 5)]
    db.expire_all()
    assert counts(db, QuizAttempt, QuizAnswer) == before
    assert (c.a.current_streak, c.a.last_learning_date) == (4, yesterday)


def test_concurrent_submits_keep_both_attempts(scratch_engine):
    with Session(scratch_engine) as setup:
        c = rounds.make_content(setup)
        user_id = c.a.id
        c.a.last_learning_date = streak_service.today_vn() - timedelta(days=1)
        questions = [Question(id=uuid4(), topic_id=c.topic.id, source="vocabulary_quiz", type="multiple_choice",
                              prompt="Choose", payload=quiz.PAYLOADS["multiple_choice"]) for _ in range(5)]
        setup.add_all(questions)
        request = SubmitVocabularyQuizRequest.model_validate(submission(c.topic, questions, 5))
        setup.commit()

    ready = Barrier(2)

    def submit():
        with Session(scratch_engine) as session:
            user = session.get(User, user_id)
            assert user is not None
            ready.wait(timeout=15)
            return submit_vocabulary_quiz(session, user, request)

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(submit) for _ in range(2)]
        results = [future.result(timeout=30) for future in futures]
    assert [result.streak.current for result in results] == [5, 5]
    with Session(scratch_engine) as session:
        attempts = session.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user_id)).all()
        assert len(attempts) == 2 and all(len(a.answers) == 5 for a in attempts)
        assert {a.id for a in attempts} == {r.quiz_attempt_id for r in results}
        user = session.get(User, user_id)
        assert user is not None and user.current_streak == 5
