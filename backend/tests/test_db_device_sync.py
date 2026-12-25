"""S10-BE-11: real HTTP auth and committed read-after-write on guarded PostgreSQL.

No CurrentUser override, shared savepoint, FCM transport or TCP application server.
Only immutable synthetic content is seeded; learning writes use the public API.
"""
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime
from threading import Barrier, Lock
from time import monotonic
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database.base import Base
from app.database.seeds.levels import LEVELS
from app.database.session import get_db
from app.main import app
from app.models import (
    DeviceToken,
    GrammarLesson,
    Level,
    NotificationSettings,
    Question,
    QuizAnswer,
    QuizAttempt,
    User,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
)
from app.seeds.grammar_seed import build_dataset
from app.services import (
    flashcard_service,
    grammar_submission_service,
    home_service,
    learning_statistics_service,
    quiz_submission_service,
    round_service,
    streak_service,
)
from tests import test_db_notification_storage as guarded
from tests.conftest import assert_envelope, assert_error
from tests.test_db_auth_credentials import NEW, OLD, freeze, login
from tests.test_db_level_progress import add_topic
from tests.test_db_matching_api import matching_entry, matching_question
from tests.test_db_round4_api import CANONICAL, entry, make_application_questions
from tests.test_db_sprint9_acceptance import answer

scratch_target = guarded.scratch_target
isolated = guarded.isolated
NOW = datetime(2026, 12, 5, 0, 15, 0, 654321, tzinfo=UTC)
DEFAULTS = {"dailyReminderEnabled": True, "reminderTime": "20:00", "reviewReminderEnabled": True}


def call(client, method, path, body=None, *, status=200, error=None, **params):
    response = client.request(method, "/api/v1/" + path, params=params,
                              **({"json": body} if body is not None else {}))
    assert response.status_code == status, f"{method} {path}: HTTP {response.status_code}"
    payload = response.json()
    assert_envelope(payload, ok=status < 400)
    assert response.headers["X-Request-Id"] == client.headers["X-Request-Id"]
    if error:
        assert_error(payload, error)
        assert payload["error"]["traceId"] == response.headers["X-Request-Id"]
    return payload["data"]


def get(client, path, **params):
    return call(client, "GET", path, **params)


def observe(s, read):
    """Always open a new connection/transaction, after the HTTP write returned."""
    with Session(s.engine) as db:
        assert db.scalar(text("SHOW transaction_isolation")) == "read committed"
        return read(db)


def personal(s, user_id):
    """Snapshot all owned storage, including child quiz answers and notification audit."""
    with Session(s.engine) as db:
        result = {}
        for table in Base.metadata.sorted_tables:
            if table.name == "users":
                predicate = table.c.id == user_id
            elif "user_id" in table.c:
                predicate = table.c.user_id == user_id
            elif table.name == "quiz_answers":
                predicate = table.c.attempt_id.in_(select(QuizAttempt.id).where(QuizAttempt.user_id == user_id))
            else:
                continue
            result[table.name] = sorted((tuple(row) for row in db.execute(select(table).where(predicate))), key=repr)
        return result


def reads(client):
    return {path: get(client, path) for path in (
        "home", "profile", "levels", "progress", "flashcards", "flashcards/review", "notifications/settings",
    )}


def untouched(s):
    mutable = {"users", "device_tokens", "notification_settings", "user_round_progress", "user_topic_progress",
               "user_vocabulary_progress", "review_logs", "quiz_attempts", "quiz_answers"}
    with Session(s.engine) as db:
        return {table.name: sorted((tuple(row) for row in db.execute(select(table))), key=repr)
                for table in Base.metadata.sorted_tables if table.name not in mutable}


@pytest.fixture
def sync(isolated, monkeypatch):
    freeze(monkeypatch, NOW)
    # One fixed aware cutoff across auth, streak, SRS, statistics and quiz timestamps.
    from app.core import jwt as jwt_core
    for module in (flashcard_service, grammar_submission_service, home_service,
                   learning_statistics_service, quiz_submission_service, round_service, streak_service):
        monkeypatch.setattr(module, "datetime", jwt_core.datetime)
    with isolated("head") as (engine, _), ExitStack() as stack:
        with Session(engine, expire_on_commit=False) as db, db.begin():
            levels = [Level(**values) for values in LEVELS]
            db.add_all(levels)
            db.flush()
            groups = [[add_topic(db, level, order, size=5) for order in range(1, 4)] for level in levels]
            bodies = {}
            for group in groups:
                for topic, activities, words in group:
                    db.add_all(Question(source="round", activity_id=activities[0].id, type="learn_card",
                                        prompt="Learn", payload={"vocabularyId": str(word.id)}) for word in words)
                    choice = Question(id=uuid4(), source="round", activity_id=activities[1].id,
                                      type="multiple_choice", prompt="Choose", payload={
                                          "options": [{"id": "a", "text": "right"}, {"id": "b", "text": "wrong"}],
                                          "correctOptionId": "a"})
                    match = matching_question(activities[2].id)
                    db.add_all([choice, match])
                    application = make_application_questions(db, activities[3].id)
                    review = Question(id=uuid4(), source="round", activity_id=activities[4].id,
                                      type="multiple_choice", prompt="Review", payload=choice.payload)
                    db.add(review)
                    bodies.update({activities[0].id: {"answers": []},
                                   activities[1].id: {"answers": [entry(choice, optionId="a")]},
                                   activities[2].id: {"answers": [matching_entry(match)]},
                                   activities[3].id: {"answers": [entry(q, **CANONICAL[k]) for k, q in application.items()]},
                                   activities[4].id: {"answers": [entry(review, optionId="a")]}})
            topic = groups[0][0][0]
            vocabulary = [Question(id=uuid4(), source="vocabulary_quiz", topic_id=topic.id,
                                  type="multiple_choice", prompt="Choose", payload={
                                      "options": [{"id": "a", "text": "right"}, {"id": "b", "text": "wrong"}],
                                      "correctOptionId": "a"}) for _ in range(20)]
            dataset = build_dataset()
            db.add_all([*vocabulary, *(GrammarLesson(**row) for row in dataset.lessons)])
            db.flush()
            db.add_all(Question(**row) for row in dataset.questions)
            prefix = uuid4().hex[:8]
            users = [User(username=f"sync_{prefix}_{i}", email=f"sync_{prefix}_{i}@example.com",
                          password_hash=hash_password(OLD)) for i in range(2)]
            db.add_all(users)
            db.flush()
        s = SimpleNamespace(engine=engine, groups=groups, levels=levels, bodies=bodies, users=users,
                            dataset=dataset, vocabulary=vocabulary, barrier=None, pids=[], sessions=[], lock=Lock())

        def request_session():
            with Session(engine, expire_on_commit=False) as db:
                pid = db.scalar(text("SELECT pg_backend_pid()"))
                with s.lock:
                    s.sessions.append(db)  # retain identities; don't confuse Python id reuse with session reuse
                    s.pids.append(pid)
                gate = s.barrier
                if gate is not None:
                    gate.wait(timeout=15)
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, request_session)
        clients = [stack.enter_context(TestClient(app, raise_server_exceptions=False)) for _ in range(3)]
        for label, client, user in zip("ABC", clients, (users[0], users[0], users[1]), strict=True):
            token = login(client, user.username)
            client.headers.update({"Authorization": "Bearer " + token, "X-Request-Id": "sync-" + label})
        s.a, s.b, s.c = clients
        s.tokens = [f"synthetic-sync-{prefix}-{label}" for label in "ABC"]
        for client, token in zip(clients, s.tokens, strict=True):
            call(client, "POST", "notifications/device-token", {"fcmToken": token, "platform": "android"})
        assert observe(s, lambda db: db.scalar(select(func.count()).select_from(DeviceToken))) == 3
        assert observe(s, lambda db: {(row[0], row[1]) for row in db.execute(select(DeviceToken.fcm_token, DeviceToken.user_id))}) == {
            (s.tokens[0], users[0].id), (s.tokens[1], users[0].id), (s.tokens[2], users[1].id)}
        call(s.c, "PUT", "profile", {"selectedLevelId": str(levels[0].id)})
        assert observe(s, lambda db: db.get_one(User, users[1].id).selected_level_id) == levels[0].id
        call(s.c, "PUT", "notifications/settings", {
            "dailyReminderEnabled": False, "reminderTime": "06:31", "reviewReminderEnabled": True})
        s.c_db, s.c_http = personal(s, users[1].id), reads(s.c)
        assert s.c_http["levels"]["items"][1]["status"] == "locked"
        preserved = untouched(s)
        yield s
        assert personal(s, users[1].id) == s.c_db
        assert reads(s.c) == s.c_http
        assert untouched(s) == preserved  # content, reset state and all dispatch ledger/audit remain unchanged
        assert len({id(db) for db in s.sessions}) == len(s.sessions)


def select_first(s):
    call(s.a, "PUT", "profile", {"selectedLevelId": str(s.levels[0].id)})
    assert observe(s, lambda db: db.get_one(User, s.users[0].id).selected_level_id) == s.levels[0].id


def action(s, word, action_name, client=None):
    activity = s.groups[0][0][1][0]
    result = call(client or s.a, "POST", f"rounds/{activity.id}/vocabulary-action",
                  {"vocabularyId": str(word.id), "action": action_name})
    saved = observe(s, lambda db: db.get_one(UserVocabularyProgress, (s.users[0].id, word.id)).status)
    assert saved == result["status"]
    return result


def parity(s, *, stars, learned_today):
    home, profile, levels, progress = (get(s.b, p) for p in ("home", "profile", "levels", "progress"))
    assert home["totalStars"] == profile["totalStars"] == progress["totalStars"] == stars
    assert home["maxStars"] == profile["maxStars"] == progress["maxStars"] == sum(x["maxStars"] for x in levels["items"])
    assert home["level"] == profile["level"]
    for item, aggregate in zip(levels["items"], progress["levels"], strict=True):
        assert item["id"] == aggregate["levelId"]
        for key in ("stars", "maxStars", "status", "topicsCompleted", "topicsTotal"):
            assert item[key] == aggregate[key]
        if home["level"] is not None and item["id"] == home["level"]["id"]:
            assert home["level"]["stars"] == item["stars"]
            assert home["level"]["progressPercent"] == aggregate["progressPercent"]
    assert home["streak"]["current"] == profile["currentStreak"] == int(learned_today)
    assert home["streak"]["learnedToday"] is learned_today
    assert home["reviewCount"] == progress["vocabulary"]["dueToday"] == get(s.b, "flashcards/review")["total"]
    assert home["flashcardCount"] == progress["vocabulary"]["inFlashcard"] == get(s.b, "flashcards")["total"]
    return home, progress


def test_rounds_topic_and_level_unlock_read_after_commit(sync):
    s = sync
    baseline = get(s.b, "home")
    assert baseline["level"] is None and baseline["currentTopic"] is None
    select_first(s)
    home, _ = parity(s, stars=0, learned_today=False)
    assert home["currentTopic"]["isNew"] is True
    stars = 0
    for topic_index, (topic, activities, words) in enumerate(s.groups[0]):
        for word in words:
            call(s.a, "POST", f"rounds/{activities[0].id}/vocabulary-action",
                 {"vocabularyId": str(word.id), "action": "skip"})
        assert observe(s, lambda db, words=words: db.scalar(select(func.count()).select_from(UserVocabularyProgress).where(
            UserVocabularyProgress.user_id == s.users[0].id,
            UserVocabularyProgress.vocabulary_id.in_([word.id for word in words]),
            UserVocabularyProgress.status == "skipped"))) == len(words)
        for index, activity in enumerate(activities):
            before = get(s.b, f"rounds/{activity.id}")
            assert before["status"] == "unlocked" and before["attempts"] == 0
            result = call(s.a, "POST", f"rounds/{activity.id}/submit", s.bodies[activity.id])
            assert (result["scorePercent"], result["stars"], result["passed"]) == (100.0, 3, True)
            assert observe(s, lambda db, activity=activity: (
                db.get_one(UserRoundProgress, (s.users[0].id, activity.id)).attempts,
                db.get_one(UserRoundProgress, (s.users[0].id, activity.id)).stars,
                db.get_one(UserRoundProgress, (s.users[0].id, activity.id)).status,
            )) == (1, 3, "completed")
            saved = get(s.b, f"rounds/{activity.id}")
            assert (saved["bestScorePercent"], saved["stars"], saved["status"], saved["attempts"]) == (100.0, 3, "completed", 1)
            stars += result["stars"]
            home, progress = parity(s, stars=stars, learned_today=True)
            if index < 4:
                assert result["unlocks"]["nextRoundId"] == str(activities[index + 1].id)
                assert get(s.b, f"rounds/{activities[index + 1].id}")["status"] == "unlocked"
                assert home["currentTopic"]["round"]["id"] == str(activities[index + 1].id)
                assert home["currentTopic"]["isNew"] is False
            else:
                assert result["unlocks"]["topicCompleted"] is True
                assert observe(s, lambda db, topic=topic: db.get_one(UserTopicProgress, (s.users[0].id, topic.id)).status) == "completed"
                assert progress["levels"][0]["topics"][topic_index]["status"] == "completed"
                if topic_index < 2:
                    following = s.groups[0][topic_index + 1]
                    assert result["unlocks"]["nextTopicId"] == str(following[0].id)
                    assert home["currentTopic"]["id"] == str(following[0].id)
                    assert home["currentTopic"]["isNew"] is True
                else:
                    assert result["unlocks"]["levelCompleted"] is True
                    assert result["unlocks"]["nextLevelId"] == str(s.levels[1].id)
                    assert home["currentTopic"] is None
                    assert progress["levels"][1]["status"] == "unlocked"
    call(s.b, "PUT", "profile", {"selectedLevelId": str(s.levels[1].id)})
    assert observe(s, lambda db: db.get_one(User, s.users[0].id).selected_level_id) == s.levels[1].id
    assert get(s.a, "home")["currentTopic"]["id"] == str(s.groups[1][0][0].id)
    # A later failed retry is a distinct attempt and cannot lower the persisted best.
    activity = s.groups[0][0][1][1]
    result = call(s.a, "POST", f"rounds/{activity.id}/submit", {"answers": []})
    assert (result["scorePercent"], result["stars"], result["bestStars"]) == (0.0, 0, 3)
    assert observe(s, lambda db: db.get_one(UserRoundProgress, (s.users[0].id, activity.id)).attempts) == 2
    saved = get(s.b, f"rounds/{activity.id}")
    assert (saved["bestScorePercent"], saved["stars"], saved["attempts"], saved["status"]) == (100.0, 3, 2, "completed")
    parity(s, stars=stars, learned_today=True)


def test_flashcard_skip_undo_review_and_counters(sync, srs_algorithm):
    s = sync
    select_first(s)
    word, skipped = s.groups[0][0][2][:2]
    assert get(s.b, "flashcards")["total"] == 0
    action(s, word, "flashcard")
    home, progress = parity(s, stars=0, learned_today=False)
    assert progress["vocabulary"]["learned"] == progress["vocabulary"]["inFlashcard"] == home["reviewCount"] == 1
    assert get(s.b, "flashcards")["items"][0]["status"] == "in_flashcard"
    call(s.c, "POST", "flashcards/review", {"vocabularyId": str(word.id), "rating": "good"},
         status=404, error="not-found")
    action(s, word, "skip", s.b)  # O16 undo only before a review
    assert get(s.a, "flashcards")["total"] == 0
    action(s, word, "flashcard")
    action(s, skipped, "skip")
    result = call(s.a, "POST", "flashcards/review", {"vocabularyId": str(word.id), "rating": "good"})
    assert (result["status"], result["repetitionCount"], result["intervalDays"]) == (
        "learning", 1, {"fsrs": 2, "sm2": 1}[srs_algorithm])
    due = {"fsrs": "2026-12-06T17:00:00", "sm2": "2026-12-05T17:00:00"}[srs_algorithm]
    assert result["nextReviewAt"] == due + "Z"
    saved = observe(s, lambda db: db.get_one(UserVocabularyProgress, (s.users[0].id, word.id)))
    assert saved.next_review.isoformat() == due + "+00:00" and saved.last_reviewed == NOW
    library = get(s.b, "flashcards")["items"][0]
    assert library["status"] == result["status"] and library["nextReviewAt"] == result["nextReviewAt"]
    _, progress = parity(s, stars=0, learned_today=True)
    assert {k: progress["vocabulary"][k] for k in ("learned", "inFlashcard", "skipped", "learning", "dueToday")} == {
        "learned": 2, "inFlashcard": 1, "skipped": 1, "learning": 1, "dueToday": 0}
    before = personal(s, s.users[0].id)
    assert action(s, word, "skip", s.b)["status"] == "learning"  # reviewed card cannot be undone
    assert personal(s, s.users[0].id) == before
    assert get(s.a, "flashcards")["total"] == 1


def vocabulary_body(s):
    data = get(s.a, "vocabulary/quiz", topicId=str(s.groups[0][0][0].id))
    rows = {str(q.id): q for q in s.vocabulary}
    return {"topicId": str(s.groups[0][0][0].id), "answers": [
        entry(rows[q["id"]], optionId="a") for q in data["questions"]]}


def grammar_body(s):
    lesson = s.dataset.lessons[0]
    rows = [q for q in s.dataset.questions if q["grammar_lesson_id"] == lesson["id"] and q["purpose"] == "quiz"]
    return {"grammarLessonId": str(lesson["id"]), "answers": [
        {"questionId": str(row["id"]), "answer": answer(row)} for row in rows]}


def assert_attempt(s, result):
    saved = observe(s, lambda db: db.get_one(QuizAttempt, UUID(result["quizAttemptId"])))
    assert saved.user_id == s.users[0].id and float(saved.score_percent) == result["scorePercent"]
    assert saved.completed_at == NOW


def test_both_quiz_sources_history_best_order_limit_and_stateless_checks(sync):
    s = sync
    select_first(s)
    before = personal(s, s.users[0].id)
    practice = get(s.a, f"grammar/{s.dataset.lessons[0]['id']}/quiz", mode="practice")
    rows = {str(row["id"]): row for row in s.dataset.questions}
    q = practice["questions"][0]
    call(s.a, "POST", f"questions/{q['id']}/check", {"answer": answer(rows[q["id"]])})
    vocab = vocabulary_body(s)
    first = vocab["answers"][0]
    call(s.b, "POST", f"questions/{first['questionId']}/check", {"answer": first["answer"]})
    assert personal(s, s.users[0].id) == before
    results = []
    summaries = {}
    sent_counts = {}
    grammar = grammar_body(s)
    for index in range(12):
        kind, body = ("grammar", grammar) if index % 2 else ("vocabulary", vocab)
        if index == 3:
            body = {**grammar, "answers": []}  # a later zero does not lower the best
        result = call(s.a if index % 2 else s.b, "POST", f"{kind}/quiz/submit", body)
        assert result["scorePercent"] == (0.0 if index == 3 else 100.0)
        assert_attempt(s, result)
        results.append(result["quizAttemptId"])
        summaries[result["quizAttemptId"]] = result
        sent_counts[result["quizAttemptId"]] = len(body["answers"])
        if index == 3:
            assert result["totalQuestions"] == len(grammar["answers"]) and result["correctCount"] == 0
        expected = observe(s, lambda db: [str(value) for value in db.scalars(select(QuizAttempt.id).where(
            QuizAttempt.user_id == s.users[0].id).order_by(QuizAttempt.completed_at.desc(), QuizAttempt.id.desc()).limit(10))])
        history = get(s.b if index % 2 else s.a, "progress")["recentQuizzes"]
        assert [item["id"] for item in history] == expected
        for item in history:
            persisted = summaries[item["id"]]
            for field in ("kind", "totalQuestions", "correctCount", "scorePercent", "completedAt"):
                assert item[field] == persisted[field]
            assert item["title"] == (s.dataset.lessons[0]["title"] if item["kind"] == "grammar_quiz" else s.groups[0][0][0].name)
        if kind == "grammar":
            assert get(s.b, f"grammar/{s.dataset.lessons[0]['id']}")["bestScorePercent"] == 100.0
    with Session(s.engine) as db:
        stored = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == s.users[0].id)
                            .order_by(QuizAttempt.completed_at.desc(), QuizAttempt.id.desc())).all()
        assert len(stored) == len(set(results)) == 12
        expected = [str(row.id) for row in stored[:10]]
        assert db.scalar(select(func.count()).select_from(QuizAnswer)) == sum(sent_counts.values())
        for row in stored:
            assert db.scalar(select(func.count()).select_from(QuizAnswer).where(
                QuizAnswer.attempt_id == row.id)) == sent_counts[str(row.id)]
    progress = get(s.b, "progress")
    assert [item["id"] for item in progress["recentQuizzes"]] == expected
    assert {item["kind"] for item in progress["recentQuizzes"]} == {"grammar_quiz", "vocabulary_quiz"}
    assert progress["grammar"]["lessonsAttempted"] == 1 and progress["grammar"]["averageBestScorePercent"] == 100.0
    assert get(s.b, f"grammar/{s.dataset.lessons[0]['id']}")["bestScorePercent"] == 100.0
    assert get(s.c, f"grammar/{s.dataset.lessons[0]['id']}")["bestScorePercent"] is None
    parity(s, stars=0, learned_today=True)


def test_profile_partial_settings_replacement_defaults_failures(sync):
    s = sync
    assert get(s.b, "notifications/settings") == DEFAULTS
    assert observe(s, lambda db: db.get(NotificationSettings, s.users[0].id)) is None
    assert get(s.b, "profile")["level"] is None
    name = "sync_changed_" + uuid4().hex[:8]
    call(s.a, "PUT", "profile", {"username": name})
    assert observe(s, lambda db: db.get_one(User, s.users[0].id).username) == name
    assert get(s.b, "profile")["username"] == name and get(s.b, "profile")["level"] is None
    call(s.b, "PUT", "profile", {"selectedLevelId": str(s.levels[0].id)})
    assert observe(s, lambda db: db.get_one(User, s.users[0].id).selected_level_id) == s.levels[0].id
    assert get(s.a, "profile")["username"] == name and get(s.a, "profile")["level"]["id"] == str(s.levels[0].id)
    for writer, reader, payload in (
        (s.a, s.b, {"dailyReminderEnabled": False, "reminderTime": "07:05", "reviewReminderEnabled": True}),
        (s.b, s.a, {"dailyReminderEnabled": True, "reminderTime": "23:59", "reviewReminderEnabled": False}),
    ):
        assert call(writer, "PUT", "notifications/settings", payload) == payload
        assert observe(s, lambda db: (db.get_one(NotificationSettings, s.users[0].id).daily_reminder_enabled,
                                     db.get_one(NotificationSettings, s.users[0].id).reminder_time,
                                     db.get_one(NotificationSettings, s.users[0].id).review_reminder_enabled)) == tuple(payload.values())
        assert get(reader, "notifications/settings") == payload
    before = personal(s, s.users[0].id)
    call(s.a, "PUT", "profile", {"selectedLevelId": str(s.levels[1].id)}, status=403, error="level-locked")
    call(s.a, "PUT", "profile", {"username": None}, status=422, error="validation-error")
    for payload in ({"dailyReminderEnabled": True}, {**DEFAULTS, "reminderTime": "24:00"},
                    {**DEFAULTS, "dailyReminderEnabled": "false"}):
        call(s.b, "PUT", "notifications/settings", payload, status=422, error="validation-error")
    old = s.a.headers.pop("Authorization")
    try:
        call(s.a, "PUT", "notifications/settings", DEFAULTS, status=401, error="unauthorized")
    finally:
        s.a.headers["Authorization"] = old
    assert personal(s, s.users[0].id) == before


def test_logout_and_password_rotation_keep_learning_and_other_device(sync):
    s = sync
    select_first(s)
    action(s, s.groups[0][0][2][0], "flashcard")
    for word in s.groups[0][0][2][1:]:
        action(s, word, "skip")
    activity = s.groups[0][0][1][0]
    call(s.a, "POST", f"rounds/{activity.id}/submit", s.bodies[activity.id])
    assert observe(s, lambda db: db.get_one(UserRoundProgress, (s.users[0].id, activity.id)).status) == "completed"
    assert_attempt(s, call(s.b, "POST", "vocabulary/quiz/submit", vocabulary_body(s)))
    payload = {"dailyReminderEnabled": False, "reminderTime": "09:08", "reviewReminderEnabled": False}
    call(s.a, "PUT", "notifications/settings", payload)
    assert observe(s, lambda db: db.get_one(NotificationSettings, s.users[0].id).daily_reminder_enabled) is False
    learning = {k: v for k, v in personal(s, s.users[0].id).items() if k not in ("users", "device_tokens")}
    call(s.a, "POST", "auth/logout", {"fcmToken": s.tokens[0]})
    assert observe(s, lambda db: db.scalars(select(DeviceToken.fcm_token).where(DeviceToken.user_id == s.users[0].id)).all()) == [s.tokens[1]]
    assert get(s.a, "auth/me")["id"] == str(s.users[0].id)  # logout does not revoke JWT
    assert get(s.b, "flashcards")["total"] == 1
    binding = personal(s, s.users[0].id)["device_tokens"]
    result = call(s.a, "PUT", "auth/change-password", {"currentPassword": OLD, "newPassword": NEW})
    assert observe(s, lambda db: db.get_one(User, s.users[0].id).auth_version) == 1
    for client in (s.a, s.b):
        call(client, "GET", "auth/me", status=401, error="unauthorized")
        call(client, "GET", "progress", status=401, error="unauthorized")
    s.a.headers["Authorization"] = "Bearer " + result["accessToken"]
    assert get(s.a, "auth/me")["id"] == str(s.users[0].id)
    assert get(s.a, "notifications/settings") == payload
    call(s.b, "POST", "auth/login", {"identifier": s.users[0].username, "password": OLD}, status=401, error="invalid-credentials")
    s.b.headers["Authorization"] = "Bearer " + login(s.b, s.users[0].username, NEW)
    assert get(s.b, "flashcards")["total"] == 1 and get(s.b, "notifications/settings") == payload
    assert get(s.b, "progress") == get(s.a, "progress")
    assert observe(s, lambda db: db.scalar(select(func.count()).select_from(DeviceToken).where(DeviceToken.user_id == s.users[0].id))) == 1
    assert personal(s, s.users[0].id)["device_tokens"] == binding
    assert {k: v for k, v in personal(s, s.users[0].id).items() if k not in ("users", "device_tokens")} == learning


def reaches_holder(graph, pid, holder_pid, seen):
    if pid == holder_pid:
        return True
    if pid in seen:
        return False
    return any(reaches_holder(graph, parent, holder_pid, seen | {pid}) for parent in graph.get(pid, ()))


def concurrent(s, operations, *, block_user=False):
    start = len(s.pids)
    s.barrier = Barrier(2)
    try:
        with Session(s.engine) as holder, ThreadPoolExecutor(max_workers=2) as workers:
            holder_pid = None
            if block_user:
                holder.scalar(select(User).where(User.id == s.users[0].id).with_for_update())
                holder_pid = holder.scalar(text("SELECT pg_backend_pid()"))
            futures = [workers.submit(operation) for operation in operations]
            try:
                if block_user:
                    # Verify both HTTP transactions really wait on this owned row lock.
                    # No clock sleeps or simulated repository calls.
                    deadline = monotonic() + 10
                    with s.engine.connect() as observer:
                        while True:
                            with s.lock:
                                pids = list(s.pids[start:])
                            if len(pids) == 2:
                                graph = {pid: set(observer.scalar(text("SELECT pg_blocking_pids(:pid)"),
                                                                  {"pid": pid})) for pid in pids}

                                # The second waiter can be soft-blocked by the first
                                # waiter (tuple-lock queue), rather than directly by
                                # holder. Both must have a real path to holder.
                                if all(reaches_holder(graph, pid, holder_pid, set()) for pid in pids):
                                    break
                            assert monotonic() < deadline, "Both submit requests must wait on the real PostgreSQL lock"
            finally:
                holder.rollback()
            results = [future.result(timeout=30) for future in futures]
    finally:
        s.barrier = None
    assert len(s.pids[start:]) == 2 and len(set(s.pids[start:])) == 2
    return results


def test_concurrent_independent_domains_and_two_submits(sync):
    s = sync
    select_first(s)
    name = "sync_parallel_" + uuid4().hex[:8]
    settings = {"dailyReminderEnabled": False, "reminderTime": "08:09", "reviewReminderEnabled": True}
    concurrent(s, [lambda: call(s.a, "PUT", "profile", {"username": name}),
                   lambda: call(s.b, "PUT", "notifications/settings", settings)])
    assert observe(s, lambda db: (db.get_one(User, s.users[0].id).username,
                                 db.get_one(NotificationSettings, s.users[0].id).daily_reminder_enabled)) == (name, False)
    assert get(s.b, "profile")["username"] == name and get(s.a, "notifications/settings") == settings
    body = vocabulary_body(s)
    results = concurrent(s, [lambda: call(s.a, "POST", "vocabulary/quiz/submit", body),
                             lambda: call(s.b, "POST", "vocabulary/quiz/submit", body)], block_user=True)
    assert len({result["quizAttemptId"] for result in results}) == 2
    for result in results:
        assert_attempt(s, result)
    assert observe(s, lambda db: db.scalar(select(func.count()).select_from(QuizAttempt).where(QuizAttempt.user_id == s.users[0].id))) == 2
    assert {item["id"] for item in get(s.b, "progress")["recentQuizzes"]} == {r["quizAttemptId"] for r in results}
    parity(s, stars=0, learned_today=True)


def test_concurrent_settings_are_one_complete_replacement(sync):
    s = sync
    payloads = [
        {"dailyReminderEnabled": False, "reminderTime": "01:02", "reviewReminderEnabled": True},
        {"dailyReminderEnabled": True, "reminderTime": "22:23", "reviewReminderEnabled": False},
    ]
    results = concurrent(s, [lambda: call(s.a, "PUT", "notifications/settings", payloads[0]),
                             lambda: call(s.b, "PUT", "notifications/settings", payloads[1])])
    assert results == payloads
    committed = observe(s, lambda db: (db.get_one(NotificationSettings, s.users[0].id).daily_reminder_enabled,
                                      db.get_one(NotificationSettings, s.users[0].id).reminder_time,
                                      db.get_one(NotificationSettings, s.users[0].id).review_reminder_enabled))
    assert committed in [tuple(payload.values()) for payload in payloads]
    assert get(s.a, "notifications/settings") == get(s.b, "notifications/settings") in payloads
