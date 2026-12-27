"""Progress contract and batched read coverage on isolated PostgreSQL."""
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.dependencies import get_progress_service
from app.main import app
from app.models import Activity, Level, Question, UserRoundProgress, UserTopicProgress
from app.schemas.progress import ProgressDto
from app.services import progress_service
from tests import test_db_level_progress as d22
from tests import test_db_round_api as rounds

scratch_engine = d22.scratch_engine
db = d22.db
content = d22.content
client = rounds.client


def get(client, user):
    return rounds.success(client.get("/api/v1/progress", headers=rounds.headers(user)))


def assert_shared_views(client, user, data):
    auth = rounds.headers(user)
    levels = rounds.success(client.get("/api/v1/levels", headers=auth))["items"]
    for actual, expected in zip(data["levels"], levels, strict=True):
        assert actual["levelId"] == expected["id"]
        for key in ("name", "status", "stars", "maxStars", "topicsCompleted", "topicsTotal"):
            assert actual[key] == expected[key]
        topics = rounds.success(client.get(f"/api/v1/topics?levelId={expected['id']}", headers=auth))["items"]
        for topic, standard in zip(actual["topics"], topics, strict=True):
            assert topic["topicId"] == standard["id"]
            for key in ("name", "status", "stars", "maxStars", "roundsCompleted", "roundsTotal"):
                assert topic[key] == standard[key]
            detail = rounds.success(client.get(f"/api/v1/topics/{standard['id']}", headers=auth))
            assert all(detail[key] == topic[key] for key in topic if key != "topicId")


@pytest.mark.parametrize("authorization", [None, "Bearer invalid"])
def test_progress_requires_authentication(client, authorization):
    headers = {"X-Request-Id": "round-contract"}
    if authorization:
        headers["Authorization"] = authorization
    rounds.error(client.get("/api/v1/progress", headers=headers), 401, "unauthorized")


def test_new_user_full_contract_shape_and_order(db, content, client):
    with d22.sql_log(db) as queries:
        data = get(client, content.a)
    assert all(query.lstrip().upper().startswith("SELECT") for query in queries)
    assert set(data) == {"totalStars", "maxStars", "levels", "vocabulary", "grammar", "recentQuizzes"}
    assert (data["totalStars"], data["maxStars"]) == (0, 135)
    assert [row["levelId"] for row in data["levels"]] == [str(level.id) for level in content.levels]
    for index, level in enumerate(data["levels"]):
        assert set(level) == {
            "levelId", "name", "status", "stars", "maxStars", "progressPercent",
            "topicsCompleted", "topicsTotal", "roundsCompleted", "roundsTotal", "topics",
        }
        assert [t["topicId"] for t in level["topics"]] == [str(t.id) for t in content.topics[index]]
        assert (level["stars"], level["maxStars"], level["progressPercent"]) == (0, 45, 0)
        assert (level["topicsCompleted"], level["topicsTotal"], level["roundsCompleted"], level["roundsTotal"]) == (0, 3, 0, 15)
        for topic in level["topics"]:
            assert set(topic) == {"topicId", "name", "status", "stars", "maxStars", "roundsCompleted", "roundsTotal"}
            assert (topic["stars"], topic["maxStars"], topic["roundsCompleted"], topic["roundsTotal"]) == (0, 15, 0, 5)
    assert data["vocabulary"] == {"learned": 0, "inFlashcard": 0, "learning": 0, "review": 0, "mastered": 0, "skipped": 0, "dueToday": 0}
    assert data["grammar"] == {"lessonsTotal": 0, "lessonsAttempted": 0, "averageBestScorePercent": None}
    assert data["recentQuizzes"] == []
    ProgressDto.model_validate(data)
    assert_shared_views(client, content.a, data)


def test_round_one_submit_and_lower_retry_keep_progress_stars(db, content, client):
    c = content
    topic = c.topics[0][0]
    first = c.rounds[topic.id][0]
    word = c.words[topic.id][0]
    second = Activity(id=uuid4(), lesson_id=first.lesson_id, round_number=2, round_type="recognition", title="Recognition")
    card = Question(id=uuid4(), activity_id=first.id, source="round", type="learn_card", prompt="Learn",
                    payload={"vocabularyId": str(word.id)})
    choice = Question(id=uuid4(), activity_id=second.id, source="round", type="multiple_choice", prompt="Choose",
                      payload={"options": [{"id": "a", "text": "Right"}, {"id": "b", "text": "Wrong"}], "correctOptionId": "a"})
    db.add_all([second, card, choice])
    db.commit()
    auth = rounds.headers(c.a)
    rounds.success(client.post(f"/api/v1/rounds/{first.id}/vocabulary-action", headers=auth,
                               json={"vocabularyId": str(word.id), "action": "skip"}))
    rounds.success(client.post(f"/api/v1/rounds/{first.id}/submit", headers=auth, json={"answers": []}))
    data = get(client, c.a)
    assert data["totalStars"] == data["levels"][0]["stars"] == data["levels"][0]["topics"][0]["stars"] == 3
    assert data["levels"][0]["progressPercent"] == 6.7
    assert data["levels"][0]["roundsCompleted"] == 1
    assert_shared_views(client, c.a, data)
    path = f"/api/v1/rounds/{second.id}/submit"
    rounds.success(client.post(path, headers=auth, json={
        "answers": [{"questionId": str(choice.id), "answer": {"type": "multiple_choice", "optionId": "a"}}],
    }))
    before = get(client, c.a)
    failed = rounds.success(client.post(path, headers=auth, json={"answers": []}))
    assert failed["stars"] == 0 and failed["bestStars"] == 3
    after = get(client, c.a)
    assert before == after and after["totalStars"] == 6
    assert_shared_views(client, c.a, after)


def test_multiple_topics_levels_and_users_do_not_multiply_stars(db, content, client):
    c = content
    expected = ((0, 0, 3), (0, 1, 2), (1, 2, 1), (2, 0, 3))
    for level, topic, stars in expected:
        t = c.topics[level][topic]
        db.add(UserRoundProgress(user_id=c.a.id, round_id=c.rounds[t.id][0].id, status="completed", stars=stars))
        db.add(UserTopicProgress(user_id=c.a.id, topic_id=t.id, status="completed", stars=15))
        db.add(UserRoundProgress(user_id=c.b.id, round_id=c.rounds[t.id][0].id, status="completed", stars=3))
    db.commit()
    data = get(client, c.a)
    assert data["totalStars"] == 9
    assert [level["stars"] for level in data["levels"]] == [5, 1, 3]
    assert get(client, c.b)["totalStars"] == 12
    assert_shared_views(client, c.a, data)


@pytest.mark.parametrize("recorded", [0, 1, 5])
def test_completed_topic_missing_rounds_uses_shared_legacy_rule(db, content, client, recorded):
    c = content
    topic = c.topics[0][0]
    first = c.rounds[topic.id][0]
    activities = [first]
    for number, kind in enumerate(("recognition", "matching", "application", "review"), 2):
        activities.append(Activity(id=uuid4(), lesson_id=first.lesson_id, round_number=number, round_type=kind, title=kind))
    db.add_all(activities[1:])
    db.flush()
    db.add(UserTopicProgress(user_id=c.a.id, topic_id=topic.id, status="completed", stars=11))
    db.add_all(UserRoundProgress(user_id=c.a.id, round_id=r.id, status="completed", stars=2, best_score=Decimal(80))
               for r in activities[:recorded])
    db.commit()
    data = get(client, c.a)
    t = data["levels"][0]["topics"][0]
    assert t["status"] == "completed" and t["roundsCompleted"] == recorded
    assert data["totalStars"] == t["stars"] == (recorded * 2 if recorded else 11)
    assert data["levels"][0]["roundsCompleted"] == recorded
    assert db.scalar(select(func.count()).select_from(UserRoundProgress).where(UserRoundProgress.user_id == c.a.id)) == recorded
    assert_shared_views(client, c.a, data)


def test_progress_queries_are_batched_and_snapshot_is_reused(db, content, client, monkeypatch):
    c = content
    calls = []
    provider = progress_service.get_user_level_progress

    def snapshot(*args):
        calls.append(1)
        return provider(*args)

    monkeypatch.setattr(progress_service, "get_user_level_progress", snapshot)
    measured = []
    for expanded in (False, True):
        if expanded:
            for index in range(4, 16):
                level = Level(id=uuid4(), name=f"Level {index}", order_index=index)
                db.add(level)
                db.flush()
                for order in range(1, 7):
                    _topic, activities, _words = d22.add_topic(db, level, order, size=5)
                    db.add_all(UserRoundProgress(user_id=c.a.id, round_id=r.id, status="completed", stars=1) for r in activities)
            db.flush()
        calls.clear()
        with d22.sql_log(db) as statements:
            data = get(client, c.a)
        measured.append(len(d22.business_reads_after_auth(statements)))
        assert all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
        assert calls == [1]
        assert len(data["levels"]) == (15 if expanded else 3)
        assert data["totalStars"] == (360 if expanded else 0)
    # Seven Level/Topic reads, two learning aggregates and one limited history batch.
    assert measured == [10, 10]  # Fresh av/User lookup is asserted separately, warm or cold.
    print(f"Progress business SELECT counts with 3/15 Levels and 9/81 Topics: {measured}; auth +1 each")


def test_progress_openapi_and_service_dependency_override(client, content):
    document = app.openapi()
    schema = document["components"]["schemas"]
    route = document["paths"]["/api/v1/progress"]["get"]
    assert route["security"] == [{"BearerAuth": []}]
    envelope_name = route["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    assert {"$ref": "#/components/schemas/ProgressDto"} in schema[envelope_name]["properties"]["data"]["anyOf"]
    for name in ("ProgressDto", "ProgressLevelDto", "ProgressTopicDto", "VocabularyStatsDto", "GrammarStatsDto", "QuizSummaryDto"):
        assert name in schema
        assert set(schema[name]["required"]) == set(schema[name]["properties"])
    original = get(client, content.a)

    class Stub:
        def get_progress(self, user):
            assert user.id == content.a.id
            return ProgressDto.model_validate(original)

    app.dependency_overrides[get_progress_service] = lambda: Stub()
    try:
        assert get(client, content.a) == original
    finally:
        app.dependency_overrides.pop(get_progress_service, None)
