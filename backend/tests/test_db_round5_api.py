"""Final Review submit contracts on isolated PostgreSQL with mixed test content."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Level, Question, Topic, User, UserRoundProgress, UserTopicProgress
from app.repositories.round_repository import RoundRepository
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.round import SubmitRoundRequest
from app.services import round_service
from app.services.level_progress_provider import get_user_level_progress
from app.services.streak_service import today_vn
from tests import test_db_matching_api as matching_api
from tests import test_db_round4_api as round4_api
from tests import test_db_round_api as round_api

scratch_engine = round_api.scratch_engine
db = round_api.db
client = round_api.client
content = round_api.content


@pytest.fixture
def review_path(db, content):
    db.add_all(
        UserRoundProgress(
            user_id=content.a.id, round_id=activity.id, status="completed",
            attempts=1, stars=3, best_score=Decimal("100.0"),
        )
        for activity in content.rounds[:4]
    )
    db.commit()
    return f"/api/v1/rounds/{content.rounds[4].id}"


@pytest.fixture
def review(db, content, review_path):
    round_id = content.rounds[4].id
    matching = matching_api.matching_question(round_id)
    choices = [
        Question(
            id=uuid4(), source="round", activity_id=round_id, type=question.type,
            prompt=question.prompt, payload=deepcopy(question.payload),
        )
        for question in (content.choices[0], content.choices[5])
    ]
    db.add_all([matching, *choices])
    application = round4_api.make_application_questions(db, round_id)
    db.commit()
    singles = [
        *(round4_api.entry(question, optionId="a") for question in choices),
        *(round4_api.entry(question, **round4_api.CANONICAL[key]) for key, question in application.items()),
    ]
    return matching, singles


def test_review_submit_scores_units_and_keeps_best_after_retry(db, content, client, review_path, review):
    matching, singles = review
    round_id = content.rounds[4].id
    auth = round_api.headers(content.a)
    last_learning_date = today_vn() - timedelta(days=2)
    content.a.last_learning_date = last_learning_date
    db.commit()
    metadata = round_api.success(client.get(review_path, headers=auth))
    # Seven questions form eleven units: five matching pairs and six single-unit questions.
    assert len(metadata["questions"]) == 7
    assert (metadata["status"], metadata["totalQuestions"]) == ("unlocked", 11)

    corrected = matching_api.matching_entry(matching)
    corrected["answer"]["attempts"] = [
        {"leftId": "l1", "rightId": "r1"},
        corrected["answer"]["pairs"][0],
    ]
    first_completed_at = None
    for attempt, (submitted, expected, flags) in enumerate((
        ([matching_api.matching_entry(matching)], (5, 45.4, False, 0, 45.4, 0, True), [True] * 5),
        ([corrected, *singles[:-1]], (9, 81.8, True, 2, 81.8, 2, True), [False, True, True, True, True]),
        (singles, (6, 54.5, False, 0, 81.8, 2, False), [False] * 5),
        ([matching_api.matching_entry(matching), *singles], (11, 100.0, True, 3, 100.0, 3, True), [True] * 5),
    ), 1):
        result = round_api.success(client.post(f"{review_path}/submit", headers=auth, json={"answers": submitted}))
        assert result["roundId"] == str(round_id)
        assert result["totalQuestions"] == 11
        assert result["passThresholdPercent"] == 70
        assert tuple(result[key] for key in (
            "correctCount", "scorePercent", "passed", "stars", "bestScorePercent", "bestStars", "isNewBest",
        )) == expected
        assert result["unlocks"] == {
            "nextRoundId": None, "topicCompleted": attempt == 2,
            "nextTopicId": str(content.locked_topic.id) if attempt == 2 else None,
            "levelCompleted": False, "nextLevelId": None,
        }
        assert result["streak"] == {
            "current": 1, "lastLearningDate": today_vn().isoformat(), "learnedToday": True,
        }
        results = {item["questionId"]: item for item in result["results"]}
        assert len(results) == 7
        matching_api.assert_pair_feedback(results[str(matching.id)], matching, flags)
        answered_ids = {item["questionId"] for item in submitted}
        for single in singles:
            feedback = results[single["questionId"]]
            assert feedback["isCorrect"] == (single["questionId"] in answered_ids)
            assert "pairResults" not in feedback

        db.expire_all()
        saved = db.get_one(UserRoundProgress, (content.a.id, round_id))
        assert saved.attempts == result["attempts"] == attempt
        assert (saved.best_score, saved.stars) == (Decimal(str(expected[4])), expected[5])
        assert saved.status == ("unlocked" if attempt == 1 else "completed")
        if attempt == 2:
            first_completed_at = saved.completed_at
            assert first_completed_at is not None and first_completed_at.utcoffset() == timedelta(0)
        assert saved.completed_at == first_completed_at
        assert (content.a.current_streak, content.a.last_learning_date) == (1, today_vn())
        topic = db.get(UserTopicProgress, (content.a.id, content.topic.id))
        if attempt == 1:
            assert topic is None
        else:
            assert (topic.status, topic.stars) == ("completed", 12 + expected[5])


def test_locked_review_is_rejected_before_loading_questions(db, content, client, review_path, review, monkeypatch):
    def unexpected_questions(*args):
        pytest.fail("Locked review attempted to load questions")

    monkeypatch.setattr(RoundRepository, "questions", unexpected_questions)
    response = client.post(f"{review_path}/submit", headers=round_api.headers(content.b), json={"answers": []})
    round_api.error(response, 403, "round-locked")
    assert db.get(UserRoundProgress, (content.b.id, content.rounds[4].id)) is None


def test_empty_review_is_internal_error_without_progress(db, content, client, review_path):
    auth = round_api.headers(content.a)
    data = round_api.success(client.get(review_path, headers=auth))
    assert (data["status"], data["totalQuestions"], data["questions"]) == ("unlocked", 0, [])
    response = client.post(f"{review_path}/submit", headers=auth, json={"answers": []})
    round_api.error(response, 500, "internal-error")
    assert db.get(UserRoundProgress, (content.a.id, content.rounds[4].id)) is None


def test_review_rejects_foreign_duplicate_and_wrong_type_answers(db, content, client, review_path, review):
    matching, singles = review
    choice = singles[0]
    foreign = round4_api.entry(content.choices[0], optionId="a")
    wrong_type = {"questionId": str(matching.id), "answer": choice["answer"]}
    for submitted, field in (
        ([foreign], "answers.0.questionId"),
        ([choice, choice], "answers.1.questionId"),
        ([wrong_type], "answers.0.answer.type"),
    ):
        response = client.post(
            f"{review_path}/submit", headers=round_api.headers(content.a), json={"answers": submitted},
        )
        round_api.error(response, 422, "validation-error", field, "INVALID_VALUE")
        assert db.get(UserRoundProgress, (content.a.id, content.rounds[4].id)) is None


@pytest.mark.parametrize("kind,payload", [("learn_card", None), ("matching", {"left": []})])
def test_review_rejects_invalid_stored_content(db, content, client, review_path, kind, payload):
    round_id = content.rounds[4].id
    db.add(Question(
        id=uuid4(), source="round", activity_id=round_id, type=kind, prompt="Invalid review content",
        payload=payload if payload is not None else {"vocabularyId": str(content.words[0].id)},
    ))
    db.commit()
    response = client.post(f"{review_path}/submit", headers=round_api.headers(content.a), json={"answers": []})
    round_api.error(response, 500, "internal-error")
    assert db.get(UserRoundProgress, (content.a.id, round_id)) is None


@pytest.mark.parametrize("position,following,already_open", [
    (2, True, False), (3, True, False), (3, False, False), (3, True, True),
])
def test_review_topic_and_level_transitions(
    db, content, client, review_path, review, position, following, already_open,
):
    c = content
    # Move the fixture's current Topic to the middle or end of a three-Topic Level.
    c.locked_topic.order_index = 10
    db.flush()
    c.topic.order_index = position
    db.flush()
    c.locked_topic.order_index = 3 if position == 2 else 2
    first = Topic(id=uuid4(), level_id=c.level.id, name="Preceding", order_index=1)
    db.add(first)
    db.flush()
    preceding = [first] if position == 2 else [first, c.locked_topic]
    db.add_all(UserTopicProgress(user_id=c.a.id, topic_id=t.id, status="completed", stars=0) for t in preceding)
    next_level = None
    if following:
        next_level = Level(id=uuid4(), name="Following", order_index=c.level.order_index + 1)
        db.add(next_level)
        db.flush()
        if already_open:
            evidence = Topic(id=uuid4(), level_id=next_level.id, name="Prior evidence", order_index=1)
            db.add(evidence)
            db.flush()
            db.add(UserTopicProgress(user_id=c.a.id, topic_id=evidence.id, status="unlocked", stars=0))
    db.commit()
    stale = get_user_level_progress(db, c.a)
    assert c.level.id not in stale.completed_level_ids
    matching, singles = review
    body = {"answers": [matching_api.matching_entry(matching), *singles]}
    data = round_api.success(client.post(f"{review_path}/submit", headers=round_api.headers(c.a), json=body))
    assert data["unlocks"] == {
        "nextRoundId": None, "topicCompleted": True,
        "nextTopicId": str(c.locked_topic.id) if position == 2 else None,
        "levelCompleted": position == 3,
        "nextLevelId": str(next_level.id) if position == 3 and following and not already_open else None,
    }
    topics = round_api.success(client.get(f"/api/v1/topics?levelId={c.level.id}", headers=round_api.headers(c.a)))["items"]
    detail = round_api.success(client.get(f"/api/v1/topics/{c.topic.id}", headers=round_api.headers(c.a)))
    assert detail["status"] == "completed" and detail["stars"] == 15 and detail["roundsCompleted"] == 5
    assert next(t for t in topics if t["id"] == str(c.topic.id))["status"] == detail["status"]
    if position == 2:
        assert next(t for t in topics if t["id"] == str(c.locked_topic.id))["status"] == "unlocked"
    levels = round_api.success(client.get("/api/v1/levels", headers=round_api.headers(c.a)))["items"]
    assert next(l for l in levels if l["id"] == str(c.level.id))["status"] == ("completed" if position == 3 else "unlocked")
    if next_level:
        assert next(l for l in levels if l["id"] == str(next_level.id))["status"] == ("unlocked" if position == 3 or already_open else "locked")
    assert c.a.selected_level_id == c.level.id
    repeat = round_api.success(client.post(f"{review_path}/submit", headers=round_api.headers(c.a), json=body))
    assert repeat["unlocks"] == dict.fromkeys(["nextRoundId", "nextTopicId", "nextLevelId"]) | {
        "topicCompleted": False, "levelCompleted": False,
    }
    assert db.get(UserTopicProgress, (c.b.id, c.topic.id)) is None


def test_review_rollback_after_flushed_topic_round_and_streak(db, content, client, review_path, review, monkeypatch):
    matching, singles = review
    content.a.last_learning_date = today_vn() - timedelta(days=1)
    db.commit()
    before = (content.a.current_streak, content.a.last_learning_date)

    def fail_commit():
        db.flush()
        assert db.get_one(UserTopicProgress, (content.a.id, content.topic.id)).status == "completed"
        assert db.get_one(UserRoundProgress, (content.a.id, content.rounds[4].id)).attempts == 1
        assert content.a.current_streak == before[0] + 1
        raise RuntimeError("Injected failure after all writes")

    with monkeypatch.context() as patch:
        patch.setattr(db, "commit", fail_commit)
        response = client.post(f"{review_path}/submit", headers=round_api.headers(content.a),
                               json={"answers": [matching_api.matching_entry(matching), *singles]})
        round_api.error(response, 500, "internal-error")
    db.expire_all()
    assert db.get(UserTopicProgress, (content.a.id, content.topic.id)) is None
    assert db.get(UserRoundProgress, (content.a.id, content.rounds[4].id)) is None
    assert (content.a.current_streak, content.a.last_learning_date) == before


def test_concurrent_review_submits_keep_attempts_and_emit_one_completion(scratch_engine):
    with Session(scratch_engine, expire_on_commit=False) as setup:
        c = round_api.make_content(setup)
        user_id, other_id, topic_id, round_id = c.a.id, c.b.id, c.topic.id, c.rounds[4].id
        c.a.last_learning_date = today_vn() - timedelta(days=1)
        streak_before = c.a.current_streak
        setup.add(UserRoundProgress(user_id=user_id, round_id=c.rounds[3].id, status="completed", stars=3, attempts=1))
        question = matching_api.matching_question(round_id)
        setup.add(question)
        setup.commit()
        body = SubmitRoundRequest.model_validate({"answers": [matching_api.matching_entry(question)]})
    ready = Barrier(2)

    def submit():
        with Session(scratch_engine) as session:
            user = session.get_one(User, user_id)
            # Load a snapshot before acquiring the user lock to exercise stale request state.
            get_user_level_progress(session, user)
            service = round_service.RoundService(session, RoundRepository(session), VocabularyRepository(session))
            ready.wait(timeout=15)
            return service.submit_round(user, round_id, body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit) for _ in range(2)]
        results = sorted((future.result(timeout=30) for future in futures), key=lambda r: r.attempts)
    assert [r.attempts for r in results] == [1, 2]
    assert [r.unlocks.topic_completed for r in results] == [True, False]
    assert [r.unlocks.next_topic_id for r in results] == [c.locked_topic.id, None]
    with Session(scratch_engine) as session:
        saved = session.get_one(UserRoundProgress, (user_id, round_id))
        assert (saved.attempts, saved.stars, saved.status) == (2, 3, "completed")
        assert saved.completed_at is not None
        assert session.scalar(select(func.count()).select_from(UserTopicProgress).where(
            UserTopicProgress.user_id == user_id, UserTopicProgress.topic_id == topic_id,
        )) == 1
        assert session.get_one(UserTopicProgress, (user_id, topic_id)).stars == 6
        user = session.get_one(User, user_id)
        assert (user.current_streak, user.last_learning_date) == (streak_before + 1, today_vn())
        assert session.get(UserTopicProgress, (other_id, topic_id)) is None
        assert session.get(UserRoundProgress, (other_id, round_id)) is None
