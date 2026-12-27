"""Sprint 9 HTTP integration and post-commit response-loss simulations on scratch PostgreSQL."""
import os
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi.testclient import TestClient
from sqlalchemy import delete, event, func, select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.seeds.levels import LEVELS
from app.database.session import get_db
from app.main import app
from app.models import GrammarLesson, Level, Question, QuizAnswer, QuizAttempt, User, UserRoundProgress, UserVocabularyProgress
from app.seeds.grammar_seed import build_dataset
from app.services import flashcard_service, grammar_submission_service, home_service, quiz_submission_service
from app.services import learning_statistics_service, round_service, streak_service
from tests import db_guard
from tests import test_db_grammar_api as reads
from tests import test_db_grammar_quiz as quiz
from tests import test_db_level_progress as levels
from tests.conftest import assert_envelope

scratch_engine = levels.scratch_engine
DATA = build_dataset()
NOW = datetime(2026, 12, 2, 17, tzinfo=UTC)
TODAY = streak_service.today_vn(NOW)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz is None else NOW.astimezone(tz)

    for module in [flashcard_service, grammar_submission_service, home_service, quiz_submission_service,
                   learning_statistics_service, round_service, streak_service]:
        monkeypatch.setattr(module, "datetime", Clock)


@pytest.fixture
def catalog(scratch_engine):
    """Commit real fixtures, so independent request/observer transactions can verify durability.

    The imported module fixture exclusively owns a random migrated schema. Unlike
    savepoint fixtures, these tests must see an actual commit from another connection.
    """
    db_guard.assert_scratch(scratch_engine.url, db_guard.real_url().database)
    with Session(scratch_engine, expire_on_commit=False) as db:
        schema = db.scalar(text("SELECT current_schema()"))
        assert schema.startswith("d22_") and schema != "public"
        assert db.scalar(text("SELECT count(*) FROM users")) == 0
        parents = [Level(**values) for values in LEVELS]
        db.add_all(parents)
        db.flush()
        groups = [[levels.add_topic(db, parent, order, size=5) for order in range(1, 4)] for parent in parents]
        topic, activities, words = groups[0][0]
        users = [User(id=uuid4(), username=f"acceptance_{n}", email=f"acceptance_{n}@example.test",
                      password_hash="test-only", selected_level_id=parents[0].id,
                      current_streak=4, last_learning_date=TODAY - timedelta(days=1)) for n in range(2)]
        db.add_all(users)
        db.flush()
        db.add(UserRoundProgress(user_id=users[0].id, round_id=activities[0].id,
                                 status="completed", stars=3, best_score=Decimal("100.0"), attempts=1))
        db.add(UserVocabularyProgress(user_id=users[0].id, vocabulary_id=words[1].id, status="skipped"))
        db.add_all([Question(source="round", activity_id=activities[0].id, type="learn_card", prompt="Learn",
                             payload={"vocabularyId": str(word.id)}) for word in words])
        db.add_all([GrammarLesson(**row) for row in DATA.lessons])
        db.flush()
        db.add_all([Question(**row) for row in DATA.questions])
        vocabulary = [Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Choose",
                               payload={"options": [{"id": "v1", "text": "right"}, {"id": "v2", "text": "wrong"}],
                                        "correctOptionId": "v1"}) for _ in range(20)]
        db.add_all(vocabulary)
        db.commit()
        value = SimpleNamespace(engine=scratch_engine, schema=schema, a=users[0], b=users[1], levels=parents,
                                topic=topic, activity=activities[0], word=words[0], questions={str(q["id"]): q for q in DATA.questions},
                                lessons=DATA.lessons, request_pids=[])
    try:
        yield value
    finally:
        # Only this test module's owned random schema is cleared between committed cases.
        # The outer fixture drops that same schema. Never touch public/application data.
        with scratch_engine.begin() as connection:
            db_guard.assert_scratch(scratch_engine.url, db_guard.real_url().database)
            assert connection.scalar(text("SELECT current_schema()")) == schema
            assert connection.scalar(text("SELECT current_database()")) == scratch_engine.url.database
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(delete(table))


@pytest.fixture
def client(catalog, monkeypatch):
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: "test-only-sprint9-acceptance-" * 3)

    def request_session():
        with Session(catalog.engine, expire_on_commit=False) as db:
            catalog.request_pids.append(db.scalar(text("SELECT pg_backend_pid()")))
            yield db

    def forbid_application_connection(*args, **kwargs):
        pytest.fail("Application DB connection attempted")

    monkeypatch.setattr("app.database.session.engine.connect", forbid_application_connection)
    monkeypatch.setitem(app.dependency_overrides, get_db, request_session)
    with TestClient(app, raise_server_exceptions=False) as value:
        yield value


def request(client, user, path, *, method="GET", body=None, trace="sprint9-acceptance", **params):
    headers = levels.auth(user) if user else {}
    if trace is not None:
        headers["X-Request-Id"] = trace
    response = client.request(method, f"/api/v1/{path}", headers=headers, params=params,
                              **({"json": body} if body is not None else {}))
    assert response.headers["content-type"].split(";")[0] == "application/json"
    assert response.headers["X-Request-Id"]
    if trace is not None:
        assert response.headers["X-Request-Id"] == trace
    assert_envelope(response.json(), ok=response.status_code < 400)
    if response.status_code >= 400:
        error = response.json()["error"]
        assert set(error) == {"type", "detail", "traceId", "errors"}
        assert error["traceId"] == response.headers["X-Request-Id"] and error["detail"]
    return response


def get(client, user, path, **params):
    return reads.success(request(client, user, path, **params))


def answer(row, correct=True):
    if row["type"] == "fill_blank":
        return {"type": row["type"], "text": row["payload"]["acceptedAnswers"][0] if correct else "~invalid-answer~"}
    chosen = row["payload"]["correctOptionId"]
    if not correct:
        chosen = next(option["id"] for option in row["payload"]["options"] if option["id"] != chosen)
    return {"type": row["type"], "optionId": chosen}


def submit_body(catalog, lesson, *, sent=None):
    rows = [q for q in catalog.questions.values() if q["grammar_lesson_id"] == lesson["id"] and q["purpose"] == "quiz"]
    return {"grammarLessonId": str(lesson["id"]), "answers": [
        {"questionId": str(row["id"]), "answer": answer(row)} for row in (rows if sent is None else rows[:sent])]}, rows


def snapshot(catalog):
    with Session(catalog.engine) as db:
        return reads.database_rows(db)


@contextmanager
def sql_log(engine):
    statements, commits = [], []

    def record(_connection, _cursor, statement, _params, _context, _many):
        statements.append(statement)

    def commit(connection):
        commits.append(connection)

    event.listen(engine, "before_cursor_execute", record)
    event.listen(engine, "commit", commit)
    try:
        yield statements, commits
    finally:
        event.remove(engine, "before_cursor_execute", record)
        event.remove(engine, "commit", commit)


def test_manifest_list_detail_get_and_practice_check_are_one_read_only_flow(catalog, client):
    with Session(catalog.engine) as db, db.begin():
        db.get(User, catalog.a.id).selected_level_id = None
    before = snapshot(catalog)
    seen = set()
    with sql_log(catalog.engine) as (statements, commits):
        listing = get(client, catalog.a, "grammar", page=1, limit=100)
        assert listing["total"] == len(listing["items"]) == 6
        for lesson in listing["items"]:
            detail = get(client, catalog.a, f"grammar/{lesson['id']}")
            assert (detail["practiceQuestionCount"], detail["quizQuestionCount"]) == (5, 10)
            assert detail["bestScorePercent"] is None and detail["explanation"].startswith("## ")
            for mode in ["practice", "quiz"]:
                data = get(client, catalog.a, f"grammar/{lesson['id']}/quiz", mode=mode)
                repeated = get(client, catalog.a, f"grammar/{lesson['id']}/quiz", **({"mode": mode} if mode == "practice" else {}))
                ids = {item["id"] for item in data["questions"]}
                assert data["mode"] == repeated["mode"] == mode
                assert data["totalQuestions"] == len(ids) == len(data["questions"]) == (5 if mode == "practice" else 10)
                assert ids == {item["id"] for item in repeated["questions"]} and not seen.intersection(ids)
                seen.update(ids)
                quiz.assert_public(data)
                for item in data["questions"]:
                    row = catalog.questions[item["id"]]
                    assert row["purpose"] == mode and str(row["grammar_lesson_id"]) == lesson["id"]
                    if mode == "practice":
                        for correct in [True, False]:
                            feedback = reads.success(request(client, catalog.a, f"questions/{item['id']}/check",
                                method="POST", body={"answer": answer(row, correct)}))
                            assert feedback["isCorrect"] is correct and feedback["correctAnswer"]["type"] == row["type"]
                            assert set(feedback) == {"questionId", "isCorrect", "correctAnswer", "explanation"}
                            if not correct:
                                assert feedback["explanation"].strip()
        assert len(seen) == 90 and all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
        assert not commits
    assert snapshot(catalog) == before


def assert_statistics(catalog, client, *, attempted, average):
    home = get(client, catalog.a, "home")
    profile = get(client, catalog.a, "profile")
    progress = get(client, catalog.a, "progress")
    level_items = get(client, catalog.a, "levels")["items"]
    assert home["totalStars"] == profile["totalStars"] == progress["totalStars"] == 3
    assert home["maxStars"] == profile["maxStars"] == progress["maxStars"] == sum(item["maxStars"] for item in level_items) == 135
    selected = next(item for item in level_items if item["id"] == str(catalog.levels[0].id))
    assert home["level"] == profile["level"]
    assert home["level"]["stars"] == selected["stars"] == 3
    assert home["level"]["progressPercent"] == progress["levels"][0]["progressPercent"] == 6.7
    assert home["streak"]["current"] == profile["currentStreak"] == 5
    assert home["flashcardCount"] == progress["vocabulary"]["inFlashcard"]
    assert home["reviewCount"] == progress["vocabulary"]["dueToday"]
    assert progress["grammar"] == {"lessonsTotal": 6, "lessonsAttempted": attempted, "averageBestScorePercent": average}
    with Session(catalog.engine) as db:
        attempts = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == catalog.a.id)
                             .order_by(QuizAttempt.completed_at.desc(), QuizAttempt.id.desc()).limit(10)).all()
        assert [item["id"] for item in progress["recentQuizzes"]] == [str(row.id) for row in attempts]
    return home, profile, progress


def test_quiz_history_blank_partial_empty_text_stats_and_srs_cross_modules(catalog, client):
    first, second = catalog.lessons[:2]
    full, rows = submit_body(catalog, first)
    assert {row["type"] for row in rows} == {"multiple_choice", "sentence_correction", "sentence_completion", "fill_blank"}
    requests = [full, submit_body(catalog, first, sent=3)[0], submit_body(catalog, first, sent=0)[0]]
    blank = next(row for row in rows if row["type"] == "fill_blank")
    requests += [{"grammarLessonId": str(first["id"]), "answers": [{"questionId": str(blank["id"]),
                  "answer": {"type": "fill_blank", "text": ""}}]}, submit_body(catalog, second, sent=0)[0]]
    for body, correct in zip(requests, [10, 3, 0, 0, 0], strict=True):
        result = reads.success(request(client, catalog.a, "grammar/quiz/submit", method="POST", body=body))
        assert result["totalQuestions"] == len(result["results"]) == 10 and result["correctCount"] == correct
        assert result["scorePercent"] == correct * 10 and result["passed"] is (correct >= 7)
        with Session(catalog.engine) as db:
            attempt = db.get(QuizAttempt, result["quizAttemptId"])
            saved = db.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id)).all()
            assert len(saved) == len(body["answers"])
            assert {str(row.question_id): row.answer for row in saved} == {item["questionId"]: item["answer"] for item in body["answers"]}
        for feedback in result["results"]:
            assert feedback["correctAnswer"]["type"] == catalog.questions[feedback["questionId"]]["type"]
            if not feedback["isCorrect"]:
                assert feedback["explanation"].strip()
    home, profile, progress = assert_statistics(catalog, client, attempted=2, average=50.0)
    assert home["currentTopic"]["isNew"] is False and home["currentTopic"]["round"]["roundNumber"] == 2
    assert progress["vocabulary"]["learned"] == 1 and home["flashcardCount"] == 0
    assert get(client, catalog.a, f"grammar/{first['id']}")["bestScorePercent"] == 100
    assert get(client, catalog.b, f"grammar/{first['id']}")["bestScorePercent"] is None
    assert get(client, catalog.b, "progress")["recentQuizzes"] == []
    selected = get(client, catalog.a, "vocabulary/quiz", topicId=str(catalog.topic.id), count=5)["questions"]
    vocabulary_body = {"topicId": str(catalog.topic.id), "answers": [{"questionId": q["id"],
                        "answer": {"type": "multiple_choice", "optionId": "v1"}} for q in selected]}
    reads.success(request(client, catalog.a, "vocabulary/quiz/submit", method="POST", body=vocabulary_body))
    assert {item["kind"] for item in get(client, catalog.a, "progress")["recentQuizzes"]} == {"grammar_quiz", "vocabulary_quiz"}
    reads.success(request(client, catalog.a, f"rounds/{catalog.activity.id}/vocabulary-action", method="POST",
                          body={"vocabularyId": str(catalog.word.id), "action": "flashcard"}))
    assert get(client, catalog.a, "flashcards/review")["total"] == 1
    reads.success(request(client, catalog.a, "flashcards/review", method="POST", body={"vocabularyId": str(catalog.word.id), "rating": "good"}))
    home, profile, progress = assert_statistics(catalog, client, attempted=2, average=50.0)
    assert home["reviewCount"] == get(client, catalog.a, "flashcards/review")["total"] == 0
    assert (progress["vocabulary"]["learned"], home["flashcardCount"]) == (2, 1)


class ResponseLost(ConnectionError):
    """Test-only transport boundary after the actual app has completed its response."""


class DropCompletedResponse:
    def __init__(self, application, path):
        self.application, self.path = application, path
        self.completed = False
        self.status = None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.path:
            return await self.application(scope, receive, send)

        async def discard(message):
            if message["type"] == "http.response.start":
                self.status = message["status"]
            elif message["type"] == "http.response.body" and not message.get("more_body", False):
                self.completed = True

        await self.application(scope, receive, discard)
        assert self.status == 200 and self.completed, "Only a completed successful response may be lost"
        raise ResponseLost("Simulated response lost after commit; this is not a network E2E test")


@pytest.mark.parametrize("kind", ["grammar", "vocabulary", "review"])
def test_committed_write_survives_lost_response_and_retry_is_a_new_operation(catalog, client, srs_algorithm, kind):
    if kind == "grammar":
        path, body = "grammar/quiz/submit", submit_body(catalog, catalog.lessons[0])[0]
    elif kind == "vocabulary":
        questions = get(client, catalog.a, "vocabulary/quiz", topicId=str(catalog.topic.id), count=5)["questions"]
        path, body = "vocabulary/quiz/submit", {"topicId": str(catalog.topic.id), "answers": [
            {"questionId": q["id"], "answer": {"type": "multiple_choice", "optionId": "v1"}} for q in questions]}
    else:
        reads.success(request(client, catalog.a, f"rounds/{catalog.activity.id}/vocabulary-action", method="POST",
                              body={"vocabularyId": str(catalog.word.id), "action": "flashcard"}))
        path, body = "flashcards/review", {"vocabularyId": str(catalog.word.id), "rating": "good"}
    lost = DropCompletedResponse(app, "/api/v1/" + path)
    with TestClient(lost) as transport:
        with pytest.raises(ResponseLost):
            transport.post("/api/v1/" + path, headers=levels.auth(catalog.a), json=body)
    assert lost.completed and lost.status == 200
    request_pid = catalog.request_pids[-1]
    with Session(catalog.engine) as observer:
        assert observer.scalar(text("SELECT pg_backend_pid()")) != request_pid
        user = observer.get(User, catalog.a.id)
        assert (user.current_streak, user.last_learning_date) == (5, TODAY)
        if kind == "review":
            card = observer.get(UserVocabularyProgress, (catalog.a.id, catalog.word.id))
            assert (card.repetition_count, card.interval, card.last_reviewed) == (1, {"fsrs": 2, "sm2": 1}[srs_algorithm], NOW)
        else:
            [first] = observer.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id)).all()
            first_id = first.id
            assert first.total_questions == len(body["answers"]) and first.score_percent == 100
            assert observer.scalar(select(func.count()).select_from(QuizAnswer).where(QuizAnswer.attempt_id == first.id)) == len(body["answers"])
    retry = reads.success(request(client, catalog.a, path, method="POST", body=body))
    with Session(catalog.engine) as observer:
        user = observer.get(User, catalog.a.id)
        assert (user.current_streak, user.last_learning_date) == (5, TODAY)
        if kind == "review":
            card = observer.get(UserVocabularyProgress, (user.id, catalog.word.id))
            assert (card.repetition_count, card.interval, card.last_reviewed) == (2, {"fsrs": 2, "sm2": 6}[srs_algorithm], NOW)
        else:
            attempts = observer.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id)).all()
            assert len(attempts) == 2 and str(first_id) != retry["quizAttemptId"]
            assert {str(row.id) for row in attempts} == {item["id"] for item in get(client, catalog.a, "progress")["recentQuizzes"]}
            expected_kind = "grammar_quiz" if kind == "grammar" else "vocabulary_quiz"
            for row in attempts:
                assert row.kind == expected_kind and row.completed_at == NOW
                assert row.total_questions == row.correct_count == len(body["answers"]) and row.score_percent == 100
                answers = observer.scalars(select(QuizAnswer).where(QuizAnswer.attempt_id == row.id)).all()
                assert {str(item.question_id): item.answer for item in answers} == {
                    item["questionId"]: item["answer"] for item in body["answers"]}
            if kind == "grammar":
                assert get(client, catalog.a, "progress")["grammar"] == {
                    "lessonsTotal": 6, "lessonsAttempted": 1, "averageBestScorePercent": 100.0}


@pytest.mark.parametrize("trace", [None, "acceptance-valid-request-id"])
@pytest.mark.parametrize("case", ["unauthorized", "locked", "missing", "validation", "empty", "clock", "overflow"])
def test_http_error_metadata_content_type_and_safe_envelopes(catalog, client, case, trace):
    method, body, user = "GET", None, catalog.a
    path, params = "grammar", {}
    expected = {"unauthorized": (401, "unauthorized"), "locked": (403, "level-locked"),
                "missing": (404, "not-found"), "validation": (422, "validation-error"),
                "empty": (500, "internal-error"), "clock": (500, "internal-error"), "overflow": (500, "internal-error")}
    if case == "unauthorized":
        user = None
    elif case == "locked":
        path = f"grammar/{catalog.lessons[-1]['id']}/quiz"
    elif case == "missing":
        path = f"grammar/{uuid4()}"
    elif case == "validation":
        path, params = f"grammar/{catalog.lessons[0]['id']}/quiz", {"mode": "invalid"}
    elif case == "empty":
        with Session(catalog.engine) as db:
            empty = GrammarLesson(id=uuid4(), level_id=catalog.levels[0].id, title="Empty set",
                                  order_index=3, explanation="Markdown", example="Example")
            db.add(empty)
            db.commit()
            empty_id = empty.id
        assert get(client, user, f"grammar/{empty_id}/quiz") == {"grammarLessonId": str(empty_id),
                "mode": "quiz", "totalQuestions": 0, "questions": []}
        path, method, body = "grammar/quiz/submit", "POST", {"grammarLessonId": str(empty_id), "answers": []}
    else:
        with Session(catalog.engine) as db:
            db.add(UserVocabularyProgress(user_id=user.id, vocabulary_id=catalog.word.id,
                   status="in_flashcard", is_in_flashcard=True, repetition_count=2147483647 if case == "overflow" else 0,
                   interval=1, last_reviewed=NOW + timedelta(microseconds=1) if case == "clock" else None))
            db.commit()
        path, method, body = "flashcards/review", "POST", {"vocabularyId": str(catalog.word.id), "rating": "good"}
    before = snapshot(catalog)
    response = request(client, user, path, method=method, body=body, trace=trace, **params)
    reads.failure(response, *expected[case])
    error = response.json()["error"]
    assert bool(error["errors"]) if case == "validation" else error["errors"] is None
    assert not any(value in response.text for value in ["Traceback", "SELECT ", "UPDATE ", "acceptedAnswers", "correctOptionId", "psycopg", "backwards"])
    assert snapshot(catalog) == before
