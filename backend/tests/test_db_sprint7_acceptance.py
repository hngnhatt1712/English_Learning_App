"""Sprint 7 HTTP acceptance with official content in isolated, migrated PostgreSQL."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text

from app.database.seeds.levels import seed_levels
from app.models import Activity, Lesson, Question, Topic, User, UserRoundProgress, UserTopicProgress, UserVocabularyProgress, Vocabulary
from app.schemas.question_payload import (
    FillBlankPayload, MatchingPayload, PictureChoicePayload, TextChoicePayload, TokenSequencePayload, validate_payload,
)
from app.seeds import content_seed, sprint5_seed, sprint6_seed, sprint7_seed
from app.seeds.content_data import LEVEL_ID_BY_ORDER
from app.services import streak_service
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_level_progress as scratch
from tests import test_db_round_api as rounds
from tests.test_round_schemas import assert_no_answers

scratch_engine = scratch.scratch_engine
db = scratch.db
client = rounds.client


@pytest.fixture
def official(db):
    seed_levels(db)
    content_seed.run(db, apply=True)
    sprint5_seed.run(db, apply=True)
    sprint6_seed.run(db, apply=True)
    plans = sprint7_seed.run(db, apply=True)
    assert sum(len(plan.inserts) for plan in plans) == 54
    db.commit()
    assert not any(plan.inserts for plan in sprint7_seed.run(db, apply=True))
    db.commit()
    assert db.scalar(text("SELECT version_num FROM alembic_version")) == content_seed.get_head_revision()
    topic_groups = [
        list(db.scalars(select(Topic).where(Topic.level_id == LEVEL_ID_BY_ORDER[index]).order_by(Topic.order_index)))
        for index in (1, 2, 3)
    ]
    users = [
        User(id=uuid4(), username=f"accept_{uuid4().hex[:12]}", email=f"{uuid4().hex}@example.test",
             password_hash="test-only", selected_level_id=LEVEL_ID_BY_ORDER[1],
             current_streak=2, last_learning_date=date(2026, 11, 27))
        for _ in range(2)
    ]
    db.add_all(users)
    db.commit()
    return topic_groups, users


def correct_answer(question):
    payload = validate_payload(question.type, question.payload)
    if isinstance(payload, MatchingPayload):
        return {"type": question.type, "pairs": [p.model_dump(by_alias=True) for p in payload.correct_pairs]}
    if isinstance(payload, (TextChoicePayload, PictureChoicePayload)):
        return {"type": question.type, "optionId": payload.correct_option_id}
    if isinstance(payload, FillBlankPayload):
        return {"type": question.type, "text": payload.accepted_answers[0]}
    assert isinstance(payload, TokenSequencePayload)
    return {"type": question.type, "tokenIds": payload.accepted_sequences[0]}


def entries(db, activity):
    return [
        {"questionId": str(q.id), "answer": correct_answer(q)}
        for q in db.scalars(select(Question).where(Question.activity_id == activity.id).order_by(Question.id))
    ]


def read(client, user, path):
    return rounds.success(client.get(f"/api/v1/{path}", headers=rounds.headers(user)))


def submit(client, user, activity, answers):
    return rounds.success(client.post(
        f"/api/v1/rounds/{activity.id}/submit", headers=rounds.headers(user), json={"answers": answers},
    ))


def assert_statistics(db, client, user, topic, expected_topic):
    levels = read(client, user, "levels")["items"]
    level = next(row for row in levels if row["id"] == str(topic.level_id))
    topics = read(client, user, f"topics?levelId={topic.level_id}")["items"]
    summary = next(row for row in topics if row["id"] == str(topic.id))
    detail = read(client, user, f"topics/{topic.id}")
    assert summary == {key: value for key, value in detail.items() if key != "lessons"}
    assert detail["stars"] == expected_topic
    progress = read(client, user, "progress")
    saved_total = db.scalar(select(func.coalesce(func.sum(UserRoundProgress.stars), 0)).where(UserRoundProgress.user_id == user.id))
    assert progress["totalStars"] == saved_total
    progress_level = next(row for row in progress["levels"] if row["levelId"] == str(topic.level_id))
    assert progress_level["stars"] == level["stars"]
    assert next(row for row in progress_level["topics"] if row["topicId"] == str(topic.id))["stars"] == expected_topic
    home = read(client, user, "home")
    if home["level"]["id"] == level["id"]:
        assert home["level"]["stars"] == level["stars"]


def test_review_check_supports_every_seeded_type(db, official, client):
    groups, (user, _) = official
    topic = groups[0][0]
    activities = db.scalars(select(Activity).join(Lesson).where(Lesson.topic_id == topic.id).order_by(Activity.round_number)).all()
    db.add_all(UserRoundProgress(user_id=user.id, round_id=a.id, status="completed", attempts=1) for a in activities[:4])
    db.commit()
    for question in db.scalars(select(Question).where(Question.activity_id == activities[4].id)):
        answer = correct_answer(question)
        if question.type == "matching":
            answer = {"type": "matching", **answer["pairs"][0]}
        result = rounds.success(client.post(
            f"/api/v1/questions/{question.id}/check", headers=rounds.headers(user), json={"answer": answer},
        ))
        assert result["isCorrect"]
    assert db.get(UserRoundProgress, (user.id, activities[4].id)) is None


def test_all_nine_topics_through_http_rounds_retry_and_level_unlock(db, official, client, monkeypatch):
    groups, (user, other) = official
    monkeypatch.setattr(streak_service, "today_vn", lambda now=None: date(2026, 11, 28))
    assert read(client, user, "progress")["totalStars"] == 0
    for level_index, topics in enumerate(groups):
        level_id = topics[0].level_id
        if level_index:
            rounds.success(client.put("/api/v1/profile", headers=rounds.headers(user), json={"selectedLevelId": str(level_id)}))
        for topic_index, topic in enumerate(topics):
            activities = db.scalars(select(Activity).join(Lesson).where(Lesson.topic_id == topic.id).order_by(Activity.round_number)).all()
            assert len(activities) == 5
            home = read(client, user, "home")["currentTopic"]
            assert home["id"] == str(topic.id) and home["isNew"]
            assert home["round"]["id"] == str(activities[0].id)
            # Access checks happen before recording a submission.
            response = client.post(f"/api/v1/rounds/{activities[4].id}/submit", headers=rounds.headers(user), json={"answers": []})
            rounds.error(response, 403, "round-locked")
            assert db.get(UserRoundProgress, (user.id, activities[4].id)) is None
            for activity in activities[:4]:
                if activity.round_number == 1:
                    for word in db.scalars(select(Vocabulary).where(Vocabulary.topic_id == topic.id)):
                        rounds.success(client.post(
                            f"/api/v1/rounds/{activity.id}/vocabulary-action", headers=rounds.headers(user),
                            json={"vocabularyId": str(word.id), "action": "skip"},
                        ))
                    answers = []
                else:
                    answers = entries(db, activity)
                result = submit(client, user, activity, answers)
                assert (result["scorePercent"], result["stars"], result["attempts"]) == (100, 3, 1)
                assert result["unlocks"] == {
                    "nextRoundId": str(activities[activity.round_number].id), "topicCompleted": False,
                    "nextTopicId": None, "levelCompleted": False, "nextLevelId": None,
                }
                lesson = read(client, user, f"lessons/{activity.lesson_id}")
                assert [r["status"] for r in lesson["rounds"]] == (
                    ["completed"] * activity.round_number + ["unlocked"] + ["locked"] * (4 - activity.round_number)
                )
                home = read(client, user, "home")["currentTopic"]
                assert not home["isNew"] and home["round"]["id"] == str(activities[activity.round_number].id)
                saved = db.get_one(UserRoundProgress, (user.id, activity.id))
                assert saved.stars == 3 and saved.completed_at is not None
                assert_statistics(db, client, user, topic, activity.round_number * 3)

            review = activities[4]
            detail = read(client, user, f"rounds/{review.id}")
            assert len(detail["questions"]) == 6 and detail["totalQuestions"] == 10
            assert_no_answers(detail["questions"])
            canonical = entries(db, review)
            failed = submit(client, user, review, [])
            assert failed["attempts"] == 1 and not failed["passed"]
            assert db.get(UserTopicProgress, (user.id, topic.id)) is None
            home = read(client, user, "home")["currentTopic"]
            assert not home["isNew"] and home["round"]["id"] == str(review.id)
            almost = [{"questionId": row["questionId"], "answer": dict(row["answer"])} for row in canonical]
            matching = next(row for row in almost if row["answer"]["type"] == "matching")
            pairs = matching["answer"]["pairs"]
            matching["answer"]["attempts"] = [{"leftId": pairs[0]["leftId"], "rightId": pairs[1]["rightId"]}, pairs[0]]
            passed = submit(client, user, review, almost)
            assert (passed["correctCount"], passed["totalQuestions"], passed["scorePercent"], passed["stars"], passed["attempts"]) == (9, 10, 90, 2, 2)
            expected = {
                "nextRoundId": None, "topicCompleted": True,
                "nextTopicId": str(topics[topic_index + 1].id) if topic_index < 2 else None,
                "levelCompleted": topic_index == 2,
                "nextLevelId": str(groups[level_index + 1][0].level_id) if topic_index == 2 and level_index < 2 else None,
            }
            assert passed["unlocks"] == expected
            completed_at = db.get_one(UserRoundProgress, (user.id, review.id)).completed_at
            assert db.get_one(UserTopicProgress, (user.id, topic.id)).stars == 14
            assert_statistics(db, client, user, topic, 14)
            for answers, best in (([], 2), (canonical, 3)):
                retry = submit(client, user, review, answers)
                assert retry["bestStars"] == best
                assert retry["unlocks"] == {
                    "nextRoundId": None, "topicCompleted": False, "nextTopicId": None,
                    "levelCompleted": False, "nextLevelId": None,
                }
                saved = db.get_one(UserRoundProgress, (user.id, review.id))
                assert saved.completed_at == completed_at and saved.status == "completed"
                assert saved.attempts == retry["attempts"]
                assert_statistics(db, client, user, topic, 12 + best)
            assert saved.attempts == 4 and saved.best_score == Decimal("100")
            assert db.get_one(UserTopicProgress, (user.id, topic.id)).stars == 15
            snapshot = get_user_level_progress(db, user)
            assert snapshot.stats_by_level_id[level_id].topics_completed == topic_index + 1
            assert (level_id in snapshot.completed_level_ids) == (topic_index == 2)
            assert user.selected_level_id == level_id
            assert read(client, other, "progress")["totalStars"] == 0
            assert read(client, other, "home")["currentTopic"]["isNew"]
            if topic_index < 2:
                assert read(client, user, "home")["currentTopic"]["isNew"]
            else:
                assert read(client, user, "home")["currentTopic"] is None
            print(f"HTTP Topic {level_index+1}.{topic_index+1}: R1-4 100%; R5 fail/90%/fail/100%; stars=15; unlocks={expected}")
    assert read(client, user, "progress")["totalStars"] == 135
    assert all(row["status"] == "completed" for row in read(client, user, "levels")["items"])
    assert (user.current_streak, user.last_learning_date) == (3, date(2026, 11, 28))


def test_d22_round_submit_evidence_survives_switching_level(db, official, client):
    groups, (user, _) = official
    user.selected_level_id = groups[2][0].level_id
    db.commit()
    topic = groups[2][0]
    activity = db.scalars(select(Activity).join(Lesson).where(Lesson.topic_id == topic.id, Activity.round_number == 1)).one()
    for word in db.scalars(select(Vocabulary).where(Vocabulary.topic_id == topic.id)):
        rounds.success(client.post(f"/api/v1/rounds/{activity.id}/vocabulary-action", headers=rounds.headers(user),
                                   json={"vocabularyId": str(word.id), "action": "skip"}))
    submit(client, user, activity, [])
    # Remove Vocabulary evidence in this fixture so the provider must use the submitted Round.
    db.execute(delete(UserVocabularyProgress).where(UserVocabularyProgress.user_id == user.id))
    db.commit()
    assert db.get(UserTopicProgress, (user.id, topic.id)) is None
    rounds.success(client.put("/api/v1/profile", headers=rounds.headers(user),
                              json={"selectedLevelId": str(groups[0][0].level_id)}))
    assert [row["status"] for row in read(client, user, "levels")["items"]] == ["unlocked", "locked", "unlocked"]
