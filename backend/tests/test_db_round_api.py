"""Round 1–2 contracts on guarded, migrated PostgreSQL; no application seed/DB writes."""
from __future__ import annotations

import copy
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import MagicMock

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from app.core.dependencies import (
    DbSession,
    get_home_service,
    get_lesson_repository,
    get_lesson_service,
    get_round_repository,
    get_round_service,
    get_vocabulary_repository,
)
from app.core.errors import AppError, ErrorType
from app.core.jwt import create_access_token
from app.database.session import get_db
from app.main import app
from app.models import (
    Activity,
    GrammarLesson,
    Lesson,
    Level,
    Question,
    Topic,
    User,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
    Vocabulary,
)
from app.repositories.lesson_repository import LessonRepository
from app.repositories.round_repository import RoundRepository
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.round import VocabularyActionRequest
from app.services import home_service, lesson_service, round_service, topic_service
from app.services.level_progress_provider import get_user_level_progress
from app.services.streak_service import today_vn
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from tests import test_db_level_progress as d22_db
from tests.conftest import assert_envelope, assert_error
from tests.test_round_schemas import assert_no_answers

scratch_engine = d22_db.scratch_engine
sql_log = d22_db.sql_log


@dataclass
class Content:
    level: Level
    topic: Topic
    locked_topic: Topic
    lesson: Lesson
    rounds: list[Activity]
    locked_round: Activity
    words: list[Vocabulary]
    learn: list[Question]
    choices: list[Question]
    a: User
    b: User


def make_content(db: Session) -> Content:
    suffix = uuid.uuid4().hex
    order = (db.scalar(select(func.max(Level.order_index))) or 0) + 1
    level = Level(id=uuid.uuid4(), name="Round test " + suffix, order_index=order)
    db.add(level)
    db.flush()
    topics = [Topic(id=uuid.uuid4(), level_id=level.id, name="Topic", order_index=n) for n in (1, 2)]
    db.add_all(topics)
    db.flush()
    lessons = [Lesson(id=uuid.uuid4(), topic_id=topic.id, title="Lesson", order_index=1) for topic in topics]
    db.add_all(lessons)
    db.flush()
    rounds = [Activity(id=uuid.uuid4(), lesson_id=lessons[0].id, round_number=n, round_type=kind, title=kind)
              for n, kind in enumerate(("learn", "recognition", "matching", "application", "review"), 1)]
    locked_round = Activity(id=uuid.uuid4(), lesson_id=lessons[1].id, round_number=1, round_type="learn", title="Locked")
    db.add_all([*reversed(rounds), locked_round])
    words = [Vocabulary(id=uuid.uuid4(), topic_id=topics[0].id, level_id=level.id,
                        word=f"apple {n}", meaning="quả táo", part_of_speech="noun", phonetic="/ˈæp.əl/",
                        image_url=f"media/images/apple{n}.v1.png", audio_url=f"media/audio/apple{n}.v1.mp3")
             for n in range(10)]
    users = [User(id=uuid.uuid4(), username=f"round_{n}_{suffix}", email=f"round_{n}_{suffix}@example.test",
                  password_hash="test-only", selected_level_id=level.id,
                  current_streak=4, last_learning_date=today_vn()) for n in (1, 2)]
    db.add_all([*words, *users])
    db.flush()
    learn = [Question(id=uuid.uuid4(), activity_id=rounds[0].id, type="learn_card", source="round",
                      prompt="Learn", explanation="SECRET", payload={"vocabularyId": str(word.id)}) for word in words]
    choices = []
    for n, word in enumerate(words):
        kind = "multiple_choice" if n < 5 else "picture_choice"
        options = [{"id": "a", "text": "quả táo"}, {"id": "b", "text": "quả cam"}] if n < 5 else [
            {"id": "a", "imageUrl": word.image_url}, {"id": "b", "imageUrl": "media/images/orange.v1.png"}]
        choices.append(Question(id=uuid.uuid4(), activity_id=rounds[1].id, type=kind, source="round",
                                prompt="Choose", explanation="SECRET explanation", image_url=word.image_url,
                                audio_url=word.audio_url, payload={"options": options, "correctOptionId": "a"}))
    db.add_all([*learn, *choices])
    db.flush()
    return Content(level, topics[0], topics[1], lessons[0], rounds, locked_round, words, learn, choices, *users)


@pytest.fixture
def db(scratch_engine):
    with scratch_engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                yield session
        finally:
            transaction.rollback()


@pytest.fixture
def content(db):
    content = make_content(db)
    db.commit()  # release setup savepoint, retain outer per-test rollback
    return content


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def headers(user: User):
    return {"Authorization": "Bearer " + create_access_token(user.id), "X-Request-Id": "round-contract"}


def complete_first(db, c, user=None):
    db.add(UserRoundProgress(user_id=(user or c.a).id, round_id=c.rounds[0].id,
                             status="completed", stars=3, best_score=Decimal(100), attempts=2))
    db.flush()
    db.commit()


def answers(c, count=10, *, option="a"):
    return {"answers": [{"questionId": str(question.id), "answer": {"type": question.type, "optionId": option}}
                         for question in c.choices[:count]]}


def error(response, status, kind, field=None, code=None):
    assert response.status_code == status, response.text
    data = response.json()
    assert_error(data, kind, code)
    assert response.headers["X-Request-Id"] == data["error"]["traceId"]
    if field is not None:
        assert data["error"]["errors"][0]["field"] == field
    return data


def success(response):
    assert response.status_code == 200, response.text
    assert_envelope(response.json())
    assert response.headers["X-Request-Id"] == "round-contract"
    return response.json()["data"]


def action(client, c, action="flashcard", word=0, user=None):
    return client.post(f"/api/v1/rounds/{c.rounds[0].id}/vocabulary-action", headers=headers(user or c.a),
                       json={"vocabularyId": str(c.words[word].id), "action": action})


def state(db, c, word=0, user=None):
    db.expire_all()
    row = db.get(UserVocabularyProgress, ((user or c.a).id, c.words[word].id))
    return None if row is None else {
        key: getattr(row, key) for key in ("status", "is_in_flashcard", "repetition_count", "interval",
                                          "ease_factor", "last_reviewed", "next_review", "added_to_flashcard_at")
    }


def saved_state(db, c):
    result = state(db, c)
    assert result is not None
    return result


def test_lesson_actual_five_rounds_metadata_and_user_scope(db, content: Content, client):
    c = content
    complete_first(db, c)
    db.add(UserRoundProgress(user_id=c.b.id, round_id=c.rounds[1].id, status="completed", stars=2, attempts=9))
    db.flush()
    data = success(client.get(f"/api/v1/lessons/{c.lesson.id}", headers=headers(c.a)))
    assert [item["id"] for item in data["rounds"]] == [str(item.id) for item in c.rounds]
    assert [item["status"] for item in data["rounds"]] == ["completed", "unlocked", "locked", "locked", "locked"]
    assert [item["totalQuestions"] for item in data["rounds"]] == [10, 10, 0, 0, 0]
    assert data["rounds"][0]["bestScorePercent"] == 100.0
    assert (data["rounds"][1]["stars"], data["rounds"][1]["attempts"], data["rounds"][1]["bestScorePercent"]) == (0, 0, None)


@pytest.mark.parametrize("endpoint", ["round", "submit", "vocabulary-action", "check", "lesson", "home"])
def test_injected_repositories_share_one_request_session(db, content, client, monkeypatch, endpoint):
    c = content
    complete_first(db, c)
    lesson_repo = MagicMock(wraps=LessonRepository(db))
    round_repo = MagicMock(wraps=RoundRepository(db))
    vocabulary_repo = MagicMock(wraps=VocabularyRepository(db))
    session_lifecycle = []

    def override_db():
        session_lifecycle.append("open")
        try:
            yield db
        finally:
            session_lifecycle.append("close")

    def override_lesson_repository(session: DbSession):
        assert session is db
        return lesson_repo

    def override_round_repository(session: DbSession):
        assert session is db
        return round_repo

    def override_vocabulary_repository(session: DbSession):
        assert session is db
        return vocabulary_repo

    monkeypatch.setitem(app.dependency_overrides, get_db, override_db)
    monkeypatch.setitem(app.dependency_overrides, get_lesson_repository, override_lesson_repository)
    monkeypatch.setitem(app.dependency_overrides, get_round_repository, override_round_repository)
    monkeypatch.setitem(app.dependency_overrides, get_vocabulary_repository, override_vocabulary_repository)

    auth = headers(c.a)
    first_round = c.rounds[0].id
    if endpoint == "round":
        success(client.get(f"/api/v1/rounds/{first_round}", headers=auth))
        round_repo.questions.assert_called_once_with(first_round)
        vocabulary_repo.get_by_ids.assert_called_once()
    elif endpoint == "submit":
        second_round = c.rounds[1].id
        success(client.post(f"/api/v1/rounds/{second_round}/submit", headers=auth, json=answers(c)))
        round_repo.questions.assert_called_once_with(second_round)
    elif endpoint == "vocabulary-action":
        word = c.words[0].id
        success(client.post(f"/api/v1/rounds/{first_round}/vocabulary-action", headers=auth,
                            json={"vocabularyId": str(word), "action": "flashcard"}))
        vocabulary_repo.get_or_create_locked.assert_called_once_with(c.a.id, word)
    elif endpoint == "check":
        question = c.choices[0]
        success(client.post(f"/api/v1/questions/{question.id}/check", headers=auth,
                            json={"answer": {"type": question.type, "optionId": "a"}}))
        round_repo.question_by_id.assert_called_once_with(question.id)
    elif endpoint == "lesson":
        success(client.get(f"/api/v1/lessons/{c.lesson.id}", headers=auth))
        lesson_repo.get_by_id.assert_called_once_with(c.lesson.id)
        round_repo.get_by_lesson.assert_called_once_with(c.lesson.id)
    else:
        success(client.get("/api/v1/home", headers=auth))
        lesson_repo.get_by_topic_id.assert_called_once_with(c.topic.id)
        round_repo.first_incomplete.assert_called_once_with(c.a.id, c.lesson.id)
    assert session_lifecycle == ["open", "close"]


def test_content_routers_use_overridden_services(content, client, monkeypatch):
    c = content
    auth = headers(c.a)
    round_override = MagicMock(spec=round_service.RoundService)
    lesson_override = MagicMock(spec=lesson_service.LessonService)
    home_override = MagicMock(spec=home_service.HomeService)
    monkeypatch.setitem(app.dependency_overrides, get_round_service, lambda: round_override)
    monkeypatch.setitem(app.dependency_overrides, get_lesson_service, lambda: lesson_override)
    monkeypatch.setitem(app.dependency_overrides, get_home_service, lambda: home_override)
    cases = (
        (round_override.get_round, "GET", f"/api/v1/rounds/{c.rounds[0].id}", None),
        (round_override.check_answer, "POST", f"/api/v1/questions/{c.choices[0].id}/check",
         {"answer": {"type": "multiple_choice", "optionId": "a"}}),
        (lesson_override.get_lesson_detail, "GET", f"/api/v1/lessons/{c.lesson.id}", None),
        (home_override.get_home, "GET", "/api/v1/home", None),
    )
    for handler, method, path, body in cases:
        handler.side_effect = AppError(404, ErrorType.NOT_FOUND, "Service override used")
        response = client.request(method, path, headers=auth, json=body)
        error(response, 404, "not-found")
        assert response.json()["error"]["detail"] == "Service override used"
        handler.assert_called_once()


@pytest.mark.parametrize("which", [0, 1])
def test_get_round_safe_shuffle_fixed_set_and_no_mutation(db, content, client, which, monkeypatch):
    monkeypatch.setattr(d22_db.db_guard.settings, "ENV", "dev")  # Only a dev environment may serve HTTP media.
    monkeypatch.setattr(d22_db.db_guard.settings, "MEDIA_BASE_URL", "http://10.0.2.2:8000/static/")
    c = content
    if which:
        complete_first(db, c)
    before = {question.id: copy.deepcopy(question.payload) for question in [*c.learn, *c.choices]}
    for _ in range(3):
        data = success(client.get(f"/api/v1/rounds/{c.rounds[which].id}", headers=headers(c.a)))
        assert data["totalQuestions"] == 10
        assert {question["id"] for question in data["questions"]} == {str(q.id) for q in (c.choices if which else c.learn)}
        assert [question["order"] for question in data["questions"]] == list(range(1, 11))
        assert_no_answers(data)
        for question in data["questions"]:
            if which:
                assert {option["id"] for option in question["options"]} == {"a", "b"}
                assert question["imageUrl"].startswith("http://10.0.2.2:8000/static/media/")
            else:
                word = question["vocabulary"]
                assert word["status"] == "new" and not word["isInFlashcard"]
                assert word["partOfSpeech"] == "noun" and word["phonetic"] and word["audioUrl"]
                assert word["example"] is None
    db.expire_all()
    assert {key: db.get(Question, key).payload for key in before} == before


def test_vocabulary_get_progress_is_per_user(db, content, client):
    c = content
    success(action(client, c, "skip"))
    success(action(client, c, "flashcard", 1, c.b))
    data = success(client.get(f"/api/v1/rounds/{c.rounds[0].id}", headers=headers(c.a)))
    by_id = {q["vocabulary"]["id"]: q["vocabulary"] for q in data["questions"]}
    assert by_id[str(c.words[0].id)]["status"] == "skipped"
    assert by_id[str(c.words[1].id)]["status"] == "new"
    assert db.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 2


@pytest.mark.parametrize("endpoint,method,body", [
    ("/rounds/{round}", "get", None), ("/rounds/{round}/submit", "post", {"answers": []}),
    ("/rounds/{round}/vocabulary-action", "post", {"vocabularyId": str(uuid.uuid4()), "action": "skip"}),
    ("/questions/{question}/check", "post", {"answer": {"type": "multiple_choice", "optionId": "a"}}),
])
def test_auth_required_for_every_endpoint(content, client, endpoint, method, body):
    path = "/api/v1" + endpoint.format(round=content.rounds[0].id, question=content.choices[0].id)
    kwargs = {} if method == "get" else {"json": body}
    error(getattr(client, method)(path, **kwargs), 401, "unauthorized")


@pytest.mark.parametrize("method,suffix,body", [
    ("get", "", None), ("post", "/submit", {"answers": []}),
    ("post", "/vocabulary-action", {"vocabularyId": str(uuid.uuid4()), "action": "skip"}),
])
def test_round_locked_and_missing(content, client, method, suffix, body):
    kwargs = {"headers": headers(content.a)}
    if method == "post":
        kwargs["json"] = body
    for round_id, status, kind in ((content.rounds[1].id, 403, "round-locked"),
                                   (content.locked_round.id, 403, "round-locked"),
                                   (uuid.uuid4(), 404, "not-found")):
        error(getattr(client, method)(f"/api/v1/rounds/{round_id}{suffix}", **kwargs), status, kind)


def test_lesson_locked_and_missing(content, client, db):
    lesson_id = db.scalar(select(Lesson.id).where(Lesson.topic_id == content.locked_topic.id))
    error(client.get(f"/api/v1/lessons/{lesson_id}", headers=headers(content.a)), 403, "topic-locked")
    error(client.get(f"/api/v1/lessons/{uuid.uuid4()}", headers=headers(content.a)), 404, "not-found")


@pytest.mark.parametrize("index", [0, 5])
def test_check_correct_wrong_membership_type_and_no_writes(db, content, client, index):
    c = content
    complete_first(db, c)
    question = c.choices[index]
    before = persisted_state(db, c)
    path = f"/api/v1/questions/{question.id}/check"
    for option, correct in (("a", True), ("b", False)):
        data = success(client.post(path, headers=headers(c.a), json={"answer": {"type": question.type, "optionId": option}}))
        assert data == {"questionId": str(question.id), "isCorrect": correct,
                        "correctAnswer": {"type": question.type, "optionId": "a"}, "explanation": "SECRET explanation"}
    error(client.post(path, headers=headers(c.a), json={"answer": {"type": question.type, "optionId": "foreign"}}),
          422, "validation-error", "answer.optionId", "INVALID_VALUE")
    error(client.post(path, headers=headers(c.a), json={"answer": {"type": "fill_blank", "text": "a"}}),
          422, "validation-error", "answer.type", "INVALID_VALUE")
    assert persisted_state(db, c) == before


def persisted_state(db, c):
    db.expire_all()
    return (
        [(row.user_id, row.round_id, row.status, row.attempts, row.stars, row.best_score, row.updated_at)
         for row in db.scalars(select(UserRoundProgress).order_by(UserRoundProgress.user_id, UserRoundProgress.round_id))],
        [(row.user_id, row.topic_id, row.status, row.stars, row.updated_at) for row in db.scalars(select(UserTopicProgress))],
        [(row.id, row.current_streak, row.last_learning_date) for row in db.scalars(select(User).order_by(User.id))],
        db.scalar(select(func.count()).select_from(UserVocabularyProgress)),
    )


def test_check_locked_missing_learn_and_grammar_level_permission(db, content, client):
    c = content
    body = {"answer": {"type": "multiple_choice", "optionId": "a"}}
    error(client.post(f"/api/v1/questions/{c.choices[0].id}/check", headers=headers(c.a), json=body), 403, "round-locked")
    error(client.post(f"/api/v1/questions/{uuid.uuid4()}/check", headers=headers(c.a), json=body), 404, "not-found")
    error(client.post(f"/api/v1/questions/{c.learn[0].id}/check", headers=headers(c.a), json=body), 422, "validation-error")
    grammar = GrammarLesson(level_id=c.level.id, title="Other source", explanation="Markdown",
                            example="Example", order_index=1)
    other = Question(id=uuid.uuid4(), type="multiple_choice", source="grammar", grammar_lesson=grammar,
                     purpose="practice", prompt="Other source", payload=c.choices[0].payload,
                     explanation="Grammar feedback")
    db.add(other)
    db.flush()
    data = success(client.post(f"/api/v1/questions/{other.id}/check", headers=headers(c.a), json=body))
    assert data["correctAnswer"]["type"] == "multiple_choice"
    # Round lock above remains unchanged; Grammar access is independently Level-based.


@pytest.mark.parametrize("count,expected", [(0, (0, 0.0, False, 0)), (6, (6, 60.0, False, 0)),
                                          (7, (7, 70.0, True, 1)), (8, (8, 80.0, True, 2)), (10, (10, 100.0, True, 3))])
def test_submit_fixed_denominator_and_best_after_retry(db, content, client, count, expected):
    c = content
    complete_first(db, c)
    db.add(UserRoundProgress(user_id=c.a.id, round_id=c.rounds[1].id, status="completed", stars=2,
                             best_score=Decimal(80), attempts=3))
    db.flush()
    before = persisted_state(db, c)
    data = success(client.post(f"/api/v1/rounds/{c.rounds[1].id}/submit", headers=headers(c.a), json=answers(c, count)))
    assert tuple(data[key] for key in ("correctCount", "scorePercent", "passed", "stars")) == expected
    assert data["totalQuestions"] == 10 and len(data["results"]) == 10
    assert sum(result["isCorrect"] for result in data["results"]) == count
    assert {result["questionId"] for result in data["results"]} == {str(q.id) for q in c.choices}
    assert (data["bestStars"], data["bestScorePercent"], data["attempts"], data["isNewBest"]) == (max(2, expected[3]), max(80.0, expected[1]), 4, count > 8)
    assert data["unlocks"] == {"nextRoundId": None, "topicCompleted": False, "nextTopicId": None,
                               "levelCompleted": False, "nextLevelId": None}
    assert data["streak"]["current"] == 4
    assert persisted_state(db, c)[1:] == before[1:]


def test_submit_first_score_and_reset_streak(db, content, client):
    c = content
    complete_first(db, c)
    c.a.last_learning_date = datetime.now(UTC).date() - timedelta(days=3)
    db.flush()
    data = success(client.post(f"/api/v1/rounds/{c.rounds[1].id}/submit", headers=headers(c.a), json=answers(c)))
    assert (data["bestStars"], data["bestScorePercent"], data["attempts"], data["isNewBest"]) == (3, 100.0, 1, True)
    assert data["streak"]["current"] == 1 and data["streak"]["learnedToday"]
    assert db.get(User, c.a.id).current_streak == 1
    assert db.get(UserRoundProgress, (c.a.id, c.rounds[1].id)).status == "completed"


@pytest.mark.parametrize("bad,field", [("duplicate", "answers.1.questionId"), ("foreign", "answers.0.questionId"),
                                      ("type", "answers.0.answer.type"), ("option", "answers.0.answer.optionId"),
                                      ("missing_option", "answers.0.answer.optionId"), ("unknown_type", "answers.0.answer.type")])
def test_submit_input_validation_dot_fields(db, content, client, bad, field):
    c = content
    complete_first(db, c)
    body = answers(c, 1)
    if bad == "duplicate":
        body["answers"].append(copy.deepcopy(body["answers"][0]))
    elif bad == "foreign":
        body["answers"][0]["questionId"] = str(c.learn[0].id)
    elif bad == "type":
        body["answers"][0]["answer"] = {"type": "picture_choice", "optionId": "a"}
    elif bad == "option":
        body["answers"][0]["answer"]["optionId"] = "foreign"
    elif bad == "missing_option":
        del body["answers"][0]["answer"]["optionId"]
    else:
        body["answers"][0]["answer"]["type"] = "bad"
    error(client.post(f"/api/v1/rounds/{c.rounds[1].id}/submit", headers=headers(c.a), json=body),
          422, "validation-error", field)


def test_round_one_unlock_and_lesson_refresh(db, content, client):
    c = content
    path = f"/api/v1/rounds/{c.rounds[0].id}/submit"
    error(client.get(f"/api/v1/rounds/{c.rounds[1].id}", headers=headers(c.a)), 403, "round-locked")
    before = persisted_state(db, c)
    error(client.post(path, headers=headers(c.a), json={"answers": []}), 409, "round-incomplete")
    assert persisted_state(db, c) == before
    error(client.post(path, headers=headers(c.a), json=answers(c, 1)), 422, "validation-error", "answers", "INVALID_VALUE")
    for index in range(9):
        success(action(client, c, "skip", index))
    error(client.post(path, headers=headers(c.a), json={"answers": []}), 409, "round-incomplete")
    success(action(client, c, "skip", 9))
    assert db.get(UserRoundProgress, (c.a.id, c.rounds[0].id)) is None
    data = success(client.post(path, headers=headers(c.a), json={"answers": []}))
    assert (data["totalQuestions"], data["correctCount"], data["scorePercent"], data["stars"], data["results"]) == (10, 10, 100.0, 3, [])
    assert data["unlocks"]["nextRoundId"] == str(c.rounds[1].id)
    lesson = success(client.get(f"/api/v1/lessons/{c.lesson.id}", headers=headers(c.a)))
    assert [(r["status"], r["stars"]) for r in lesson["rounds"][:2]] == [("completed", 3), ("unlocked", 0)]
    topic = success(client.get(f"/api/v1/topics/{c.topic.id}", headers=headers(c.a)))
    assert (topic["roundsCompleted"], topic["roundsTotal"], topic["stars"], topic["progressPercent"]) == (1, 5, 3, 20)
    success(client.get(f"/api/v1/rounds/{c.rounds[1].id}", headers=headers(c.a)))
    error(client.get(f"/api/v1/rounds/{c.rounds[1].id}", headers=headers(c.b)), 403, "round-locked")
    assert c.level.id in get_user_level_progress(db, c.a).progress_level_ids
    assert c.level.id not in get_user_level_progress(db, c.b).progress_level_ids
    error(client.post(path, headers=headers(c.b), json={"answers": []}), 409, "round-incomplete")


def test_open_empty_round_get_and_submit(db, content, client):
    c = content
    db.execute(delete(Question).where(Question.activity_id == c.rounds[0].id))
    data = success(client.get(f"/api/v1/rounds/{c.rounds[0].id}", headers=headers(c.a)))
    assert data["questions"] == [] and data["totalQuestions"] == 0
    error(client.post(f"/api/v1/rounds/{c.rounds[0].id}/submit", headers=headers(c.a), json={"answers": []}), 500, "internal-error")


@pytest.mark.parametrize("bad", ["payload", "media", "vocabulary_relation", "vocabulary_missing"])
def test_server_content_errors_controlled_no_leak(db, content, client, bad):
    c = content
    if bad == "payload":
        c.learn[0].payload = {"vocabularyId": "SECRET invalid"}
    elif bad == "media":
        c.learn[0].audio_url = "https://external.test/SECRET"
    elif bad == "vocabulary_missing":
        c.learn[0].payload = {"vocabularyId": str(uuid.uuid4())}
    else:
        other = Vocabulary(id=uuid.uuid4(), topic_id=c.locked_topic.id, level_id=c.level.id,
                           word="outside", meaning="ngoài", part_of_speech="noun", phonetic="/x/", audio_url="media/x.mp3")
        db.add(other)
        db.flush()
        c.learn[0].payload = {"vocabularyId": str(other.id)}
    db.flush()
    response = client.get(f"/api/v1/rounds/{c.rounds[0].id}", headers=headers(c.a))
    error(response, 500, "internal-error")
    assert "SECRET" not in response.text and "ValidationError" not in response.text


def test_c1_retry_undo_dates_defaults_and_no_bulk_new(db, content, client):
    c = content
    initial = persisted_state(db, c)
    success(action(client, c))
    first = saved_state(db, c)
    assert first["status"] == "in_flashcard" and first["is_in_flashcard"]
    assert (first["repetition_count"], first["interval"], first["ease_factor"]) == (0, 0, Decimal("2.5"))
    assert first["last_reviewed"] is None and first["next_review"] == first["added_to_flashcard_at"]
    success(action(client, c))
    assert state(db, c) == first
    success(action(client, c, "skip"))
    removed = saved_state(db, c)
    assert removed["status"] == "skipped" and not removed["is_in_flashcard"]
    assert all(removed[key] is None for key in ("last_reviewed", "next_review", "added_to_flashcard_at"))
    success(action(client, c, "skip"))
    assert state(db, c) == removed
    success(action(client, c))
    assert saved_state(db, c)["added_to_flashcard_at"] > first["added_to_flashcard_at"]
    assert db.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 1
    assert persisted_state(db, c)[:3] == initial[:3]
    assert state(db, c, user=c.b) is None


@pytest.mark.parametrize("status,repetition,reviewed", [
    ("in_flashcard", 0, True), ("in_flashcard", 2, False), ("learning", 0, True),
    ("review", 2, True), ("mastered", 5, True),
])
def test_c1_preserves_review_history_even_again_zero(db, content, client, status, repetition, reviewed):
    c = content
    now = datetime.now(UTC) - timedelta(days=3)
    db.add(UserVocabularyProgress(user_id=c.a.id, vocabulary_id=c.words[0].id, status=status, is_in_flashcard=True,
                                  repetition_count=repetition, interval=4, ease_factor=Decimal("1.7"),
                                  last_reviewed=now if reviewed else None, next_review=now + timedelta(days=4),
                                  added_to_flashcard_at=now - timedelta(days=1)))
    db.flush()
    before = state(db, c)
    for name in ("skip", "flashcard", "skip"):
        data = success(action(client, c, name))
        assert data["status"] == status and data["isInFlashcard"]
        assert state(db, c) == before


def test_c1_missing_added_date_only_backfilled(db, content, client):
    c = content
    now = datetime.now(UTC)
    db.add(UserVocabularyProgress(user_id=c.a.id, vocabulary_id=c.words[0].id, status="learning", is_in_flashcard=True,
                                  repetition_count=0, interval=1, last_reviewed=now, next_review=now))
    db.flush()
    success(action(client, c))
    saved = saved_state(db, c)
    assert saved["added_to_flashcard_at"] is not None and saved["last_reviewed"] == now and saved["interval"] == 1


def test_action_invalid_enum_foreign_word_and_round_type(db, content, client):
    c = content
    complete_first(db, c)
    error(action(client, c, "bad"), 422, "validation-error", "action", "INVALID_ENUM")
    error(client.post(f"/api/v1/rounds/{c.rounds[0].id}/vocabulary-action", headers=headers(c.a),
                      json={"vocabularyId": str(uuid.uuid4()), "action": "skip"}), 404, "not-found")
    error(client.post(f"/api/v1/rounds/{c.rounds[1].id}/vocabulary-action", headers=headers(c.a),
                      json={"vocabularyId": str(c.words[0].id), "action": "skip"}), 422, "validation-error", "roundId")
    assert db.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 0


def test_action_rollback_on_commit_failure_and_session_reusable(db, content, client, monkeypatch):
    c = content
    with monkeypatch.context() as patch:
        def fail_commit():
            # Exercise an actual PostgreSQL CHECK failure, leaving the Session
            # failed until the service rolls back the whole action transaction.
            row = db.scalar(select(UserVocabularyProgress).where(UserVocabularyProgress.user_id == c.a.id))
            row.interval = -1
            db.flush()
        patch.setattr(db, "commit", fail_commit)
        error(action(client, c), 500, "internal-error")
    assert db.scalar(select(func.count()).select_from(UserVocabularyProgress)) == 0
    success(action(client, c))
    assert saved_state(db, c)["status"] == "in_flashcard"


def test_home_actual_round_progress_isolation_empty_and_submit_advances(db, content, client, monkeypatch):
    c = content
    provider = MagicMock(wraps=get_user_level_progress)
    forbidden = MagicMock(side_effect=AssertionError("Home must reuse its snapshot"))
    monkeypatch.setattr(home_service, "get_user_level_progress", provider)
    monkeypatch.setattr(topic_service, "get_user_level_progress", forbidden)
    def get(user):
        provider.reset_mock()
        data = success(client.get("/api/v1/home", headers=headers(user)))
        provider.assert_called_once()
        forbidden.assert_not_called()
        assert data["flashcardCount"] == 0
        return data["currentTopic"]["round"]
    assert get(c.a) == {"id": str(c.rounds[0].id), "roundNumber": 1, "type": "learn"}
    complete_first(db, c)
    assert get(c.a)["id"] == str(c.rounds[1].id)
    assert get(c.b)["id"] == str(c.rounds[0].id)
    success(client.post(f"/api/v1/rounds/{c.rounds[1].id}/submit", headers=headers(c.a), json=answers(c)))
    assert get(c.a)["id"] == str(c.rounds[2].id)
    db.get(UserRoundProgress, (c.a.id, c.rounds[2].id)).status = "completed"
    for activity in c.rounds[3:]:
        db.add(UserRoundProgress(user_id=c.a.id, round_id=activity.id, status="completed"))
    db.flush()
    assert get(c.a) is None


def test_lesson_and_home_without_activities_never_fabricate_rounds(db, content, client):
    c = content
    db.execute(delete(Question).where(Question.activity_id.in_([item.id for item in c.rounds])))
    db.execute(delete(Activity).where(Activity.lesson_id == c.lesson.id))
    assert success(client.get(f"/api/v1/lessons/{c.lesson.id}", headers=headers(c.a)))["rounds"] == []
    assert success(client.get("/api/v1/home", headers=headers(c.a)))["currentTopic"]["round"] is None


def test_home_and_round_fixed_query_counts_as_content_grows(db, content, monkeypatch):
    c = content
    provider = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(home_service, "get_user_level_progress", provider)
    def measure():
        # Auth query excluded; every service starts with fully loaded CurrentUser.
        with sql_log(db) as statements:
            home_service.get_home(db, c.a)
        home_count = len(statements)
        provider.assert_called_once()
        provider.reset_mock()
        with sql_log(db) as statements:
            round_service.get_round(db, c.a, c.rounds[0].id)
        round_count = len(statements)
        with sql_log(db) as statements:
            lesson_service.get_lesson_detail(db, c.a.id, c.lesson.id)
        lesson_count = len(statements)
        assert all(statement.lstrip().upper().startswith("SELECT") for statement in statements)
        return home_count, round_count, lesson_count
    first = measure()
    for _ in range(3):
        make_content(db)
    # Also grow this Round's question/vocabulary batch. Runtime validation is
    # independent of the D23 seed size, so this detects per-question N+1 reads.
    extra_words = [Vocabulary(id=uuid.uuid4(), topic_id=c.topic.id, level_id=c.level.id,
                             word=f"extra {n}", meaning="từ thêm", part_of_speech="noun",
                             phonetic="/x/", audio_url="media/audio/extra.v1.mp3") for n in range(10)]
    db.add_all(extra_words)
    db.flush()
    db.add_all([Question(id=uuid.uuid4(), activity_id=c.rounds[0].id, type="learn_card", source="round",
                         prompt="Extra", payload={"vocabularyId": str(word.id)}) for word in extra_words])
    db.flush()
    second = measure()
    assert first == second == (10, 12, 12)  # One Vocabulary aggregate added to Home.
    print(f"Round query counts Home/GET Round/GET Lesson={first}; fixed after 3 content groups and 10 to 20 cards")


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("first_action,second_action", [
    ("flashcard", "flashcard"), ("skip", "skip"), ("flashcard", "skip"), ("skip", "flashcard"),
])
def test_concurrent_first_insert_no_duplicates_or_lost_state(scratch_engine, monkeypatch, first_action, second_action, existing):
    # A separate committed fixture is required for independent transaction visibility.
    with Session(scratch_engine, expire_on_commit=False) as setup:
        c = make_content(setup)
        if existing:
            setup.add(UserVocabularyProgress(user_id=c.a.id, vocabulary_id=c.words[0].id))
        setup.commit()
    barrier = Barrier(2)
    lock_order = []
    original = VocabularyRepository.get_or_create_locked
    def simultaneous_insert(self, user_id, vocabulary_id):
        barrier.wait(timeout=10)
        row = original(self, user_id, vocabulary_id)
        lock_order.append(self.db.info["requested_action"])
        return row
    monkeypatch.setattr(VocabularyRepository, "get_or_create_locked", simultaneous_insert)
    def run(name):
        with Session(scratch_engine) as db:
            db.info["requested_action"] = name
            user = db.get(User, c.a.id)
            assert user is not None
            result = round_service.vocabulary_action(db, user, c.rounds[0].id,
                       VocabularyActionRequest(vocabulary_id=c.words[0].id, action=name))
            return result
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, name) for name in (first_action, second_action)]
            results = [future.result(timeout=15) for future in futures]
        assert [result.status for result in results] == [
            "in_flashcard" if name == "flashcard" else "skipped" for name in (first_action, second_action)
        ]
        expected = "in_flashcard" if lock_order[-1] == "flashcard" else "skipped"
        with Session(scratch_engine) as check:
            assert check.scalar(select(func.count()).select_from(UserVocabularyProgress).where(
                UserVocabularyProgress.user_id == c.a.id, UserVocabularyProgress.vocabulary_id == c.words[0].id)) == 1
            saved = check.get(UserVocabularyProgress, (c.a.id, c.words[0].id))
            assert saved is not None
            assert saved.status == expected
            if expected == "in_flashcard":
                assert saved.next_review == saved.added_to_flashcard_at
    finally:
        with Session(scratch_engine) as cleanup:
            ids = [c.a.id, c.b.id]
            cleanup.execute(delete(UserVocabularyProgress).where(UserVocabularyProgress.user_id.in_(ids)))
            cleanup.execute(delete(User).where(User.id.in_(ids)))
            cleanup.execute(delete(Question).where(Question.activity_id.in_([r.id for r in c.rounds])))
            cleanup.execute(delete(Activity).where(Activity.lesson_id.in_(select(Lesson.id).where(Lesson.topic_id.in_(
                [c.topic.id, c.locked_topic.id])))))
            cleanup.execute(delete(Lesson).where(Lesson.topic_id.in_([c.topic.id, c.locked_topic.id])))
            cleanup.execute(delete(Vocabulary).where(Vocabulary.level_id == c.level.id))
            cleanup.execute(delete(Topic).where(Topic.level_id == c.level.id))
            cleanup.execute(delete(Level).where(Level.id == c.level.id))
            cleanup.commit()


def test_fail_then_pass_and_retry_preserves_first_completion(db, content, client):
    c = content
    complete_first(db, c)
    path = f"/api/v1/rounds/{c.rounds[1].id}/submit"
    for attempt, count in enumerate((6, 7, 0), 1):
        data = success(client.post(path, headers=headers(c.a), json=answers(c, count)))
        assert data["attempts"] == attempt
        assert data["unlocks"]["nextRoundId"] == (str(c.rounds[2].id) if attempt == 2 else None)
        saved = db.get(UserRoundProgress, (c.a.id, c.rounds[1].id))
        if attempt == 1:
            assert saved.completed_at is None and saved.status == "unlocked"
        elif attempt == 2:
            first_completed = saved.completed_at
            assert first_completed is not None
        else:
            assert saved.completed_at == first_completed and saved.status == "completed"
            assert (data["stars"], data["bestStars"], data["bestScorePercent"]) == (0, 1, 70)


def test_submit_rolls_back_flushed_progress_unlock_and_streak(db, content, client, monkeypatch):
    c = content
    complete_first(db, c)
    c.a.last_learning_date = today_vn() - timedelta(days=1)
    db.commit()
    before = persisted_state(db, c)
    def fail_commit():
        db.flush()
        raise RuntimeError("simulated commit failure")
    with monkeypatch.context() as patch:
        patch.setattr(db, "commit", fail_commit)
        error(client.post(f"/api/v1/rounds/{c.rounds[1].id}/submit", headers=headers(c.a), json=answers(c)),
              500, "internal-error")
    assert persisted_state(db, c) == before

def test_concurrent_submit_with_existing_flashcards(scratch_engine):
    from app.schemas.round import SubmitRoundRequest

    with Session(scratch_engine, expire_on_commit=False) as setup:
        c = make_content(setup)
        for word in c.words:
            setup.add(UserVocabularyProgress(user_id=c.a.id, vocabulary_id=word.id,
                                             status="in_flashcard", is_in_flashcard=True))
        setup.commit()
    barrier = Barrier(2)

    def submit():
        with Session(scratch_engine) as session:
            user = session.get(User, c.a.id)
            barrier.wait(timeout=15)
            service = round_service.RoundService(session, RoundRepository(session), VocabularyRepository(session))
            return service.submit_round(user, c.rounds[0].id, SubmitRoundRequest(answers=[]))

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(submit) for _ in range(2)]
        results = sorted((request.result(timeout=30) for request in requests), key=lambda r: r.attempts)
    first, retry = results
    assert (first.attempts, first.is_new_best, first.unlocks.next_round_id) == (1, True, c.rounds[1].id)
    assert (retry.attempts, retry.is_new_best, retry.unlocks.next_round_id) == (2, False, None)
    with Session(scratch_engine) as db:
        assert db.get(UserRoundProgress, (c.a.id, c.rounds[0].id)).attempts == 2
        assert db.get(UserRoundProgress, (c.a.id, c.rounds[1].id)).status == "unlocked"
