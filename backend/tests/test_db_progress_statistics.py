"""Cross-endpoint Round/Topic/Level star consistency on migrated PostgreSQL."""
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import UserRoundProgress, UserTopicProgress
from app.services import home_service, level_service, topic_service
from app.services.level_progress_provider import get_user_level_progress
from tests import test_db_level_progress as d22
from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
client = rounds.client
content = rounds.content


def level_and_home(client, content, expected):
    auth = rounds.headers(content.a)
    levels = rounds.success(client.get("/api/v1/levels", headers=auth))["items"]
    level = next(item for item in levels if item["id"] == str(content.level.id))
    home = rounds.success(client.get("/api/v1/home", headers=auth))
    assert level["stars"] == home["level"]["stars"] == expected
    assert home["level"]["progressPercent"] == round(expected / level["maxStars"] * 100, 1)


def test_round_submit_updates_all_star_views_and_lower_retry_keeps_best(db, content, client):
    c = content
    auth = rounds.headers(c.a)
    level_and_home(client, c, 0)
    for index in range(len(c.words)):
        rounds.success(rounds.action(client, c, word=index))
    rounds.success(client.post(f"/api/v1/rounds/{c.rounds[0].id}/submit", headers=auth, json={"answers": []}))
    assert db.get(UserTopicProgress, (c.a.id, c.topic.id)) is None
    detail = rounds.success(client.get(f"/api/v1/topics/{c.topic.id}", headers=auth))
    assert (detail["stars"], detail["roundsCompleted"], detail["progressPercent"]) == (3, 1, 20)
    metadata = rounds.success(client.get(f"/api/v1/rounds/{c.rounds[0].id}", headers=auth))
    assert metadata["stars"] == 3
    level_and_home(client, c, 3)

    path = f"/api/v1/rounds/{c.rounds[1].id}/submit"
    rounds.success(client.post(path, headers=auth, json=rounds.answers(c)))
    failed = rounds.success(client.post(path, headers=auth, json={"answers": []}))
    assert (failed["stars"], failed["bestStars"]) == (0, 3)
    metadata = rounds.success(client.get(f"/api/v1/rounds/{c.rounds[1].id}", headers=auth))
    assert metadata["stars"] == 3
    detail = rounds.success(client.get(f"/api/v1/topics/{c.topic.id}", headers=auth))
    listed = rounds.success(client.get(f"/api/v1/topics?levelId={c.level.id}", headers=auth))["items"]
    assert next(item for item in listed if item["id"] == str(c.topic.id)) == {
        key: value for key, value in detail.items() if key != "lessons"
    }
    assert (detail["stars"], detail["roundsCompleted"], detail["progressPercent"]) == (6, 2, 40)
    level_and_home(client, c, 6)


@pytest.mark.parametrize("recorded", [0, 1, 5])
def test_legacy_completed_topic_statistics_share_fallback(db, content, client, recorded):
    c = content
    db.add(UserTopicProgress(user_id=c.a.id, topic_id=c.topic.id, status="completed", stars=7))
    db.add_all(UserRoundProgress(user_id=c.a.id, round_id=r.id, status="completed",
                                stars=2, attempts=1, best_score=Decimal("80"))
               for r in c.rounds[:recorded])
    db.commit()
    auth = rounds.headers(c.a)
    detail = rounds.success(client.get(f"/api/v1/topics/{c.topic.id}", headers=auth))
    listed = rounds.success(client.get(f"/api/v1/topics?levelId={c.level.id}", headers=auth))["items"]
    assert next(item for item in listed if item["id"] == str(c.topic.id)) == {
        key: value for key, value in detail.items() if key != "lessons"
    }
    assert detail["status"] == "completed"
    assert (detail["roundsCompleted"], detail["roundsTotal"], detail["progressPercent"]) == (recorded, 5, recorded * 20)
    expected = recorded * 2 if recorded else 7
    assert detail["stars"] == expected
    level_and_home(client, c, expected)
    assert db.scalar(select(func.count()).select_from(UserRoundProgress).where(UserRoundProgress.user_id == c.a.id)) == recorded
    assert db.get_one(UserTopicProgress, (c.a.id, c.topic.id)).stars == 7


def test_level_aggregate_counts_each_round_once_and_isolates_user_and_level(db, content, client):
    c = content
    # Add another Topic/Level with five rounds, using the existing fixture builder.
    other = rounds.make_content(db)
    db.add_all([
        UserRoundProgress(user_id=c.a.id, round_id=c.rounds[0].id, status="completed", stars=3),
        UserRoundProgress(user_id=c.a.id, round_id=c.rounds[1].id, status="completed", stars=2),
        UserRoundProgress(user_id=c.a.id, round_id=c.locked_round.id, status="completed", stars=1),
        UserTopicProgress(user_id=c.a.id, topic_id=c.topic.id, status="completed", stars=15),
        UserRoundProgress(user_id=c.b.id, round_id=c.rounds[0].id, status="completed", stars=3),
        UserRoundProgress(user_id=c.a.id, round_id=other.rounds[0].id, status="completed", stars=2),
    ])
    db.commit()
    snapshot = get_user_level_progress(db, c.a)
    assert snapshot.stats_by_level_id[c.level.id].stars == 6
    assert snapshot.stats_by_level_id[other.level.id].stars == 2
    assert get_user_level_progress(db, c.b).stats_by_level_id[c.level.id].stars == 3
    level_and_home(client, c, 6)


def test_statistics_queries_stay_batched_as_topics_grow(db, content):
    c = content
    measurements = []
    for expanded in (False, True):
        if expanded:
            for order in range(3, 16):
                topic, activities, _words = d22.add_topic(db, c.level, order, size=5)
                db.add_all(UserRoundProgress(user_id=c.a.id, round_id=r.id, status="completed", stars=2)
                           for r in activities)
            db.flush()
        queries = []
        operations = (
            lambda: get_user_level_progress(db, c.a),
            lambda: level_service.list_levels(db, c.a),
            lambda: home_service.get_home(db, c.a),
            lambda: topic_service.list_topics(db, c.a.id, c.level.id),
            lambda: topic_service.get_topic_detail(db, c.a.id, c.topic.id),
        )
        for operation in operations:
            with d22.sql_log(db) as statements:
                operation()
            assert all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
            queries.append(len(statements))
        measurements.append(queries)
    assert measurements[0] == measurements[1]
    assert measurements[0][:3] == [4, 4, 10]  # Home adds one batched Vocabulary aggregate.
    print(f"Statistics SELECT counts provider/Level/Home/Topic list/detail: {measurements}")
