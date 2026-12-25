"""Home Topic started state from user-owned Round records on PostgreSQL."""
import pytest
from sqlalchemy import delete

from app.models import Activity, Question, UserRoundProgress, UserTopicProgress
from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
client = rounds.client
content = rounds.content


def current(client, user):
    return rounds.success(client.get("/api/v1/home", headers=rounds.headers(user)))["currentTopic"]


@pytest.mark.parametrize("status,attempts,is_new,round_index", [
    (None, 0, True, 0),
    ("unlocked", 0, True, 0),
    ("locked", 0, True, 0),
    ("unlocked", 1, False, 0),
    ("completed", 0, False, 1),
])
def test_started_state_and_first_incomplete_round(db, content, client, status, attempts, is_new, round_index):
    c = content
    if status:
        db.add(UserRoundProgress(user_id=c.a.id, round_id=c.rounds[0].id, status=status, attempts=attempts))
        db.commit()
    with rounds.sql_log(db) as queries:
        topic = current(client, c.a)
    assert topic["isNew"] is is_new
    assert topic["round"]["id"] == str(c.rounds[round_index].id)
    assert all(query.lstrip().upper().startswith("SELECT") for query in queries)


def test_other_user_and_other_topic_do_not_count_as_started(db, content, client):
    c = content
    db.add_all([
        UserRoundProgress(user_id=c.b.id, round_id=c.rounds[0].id, status="completed", attempts=1),
        UserRoundProgress(user_id=c.a.id, round_id=c.locked_round.id, status="unlocked", attempts=1),
        # Topic progress alone is never evidence of a Round submit.
        UserTopicProgress(user_id=c.a.id, topic_id=c.topic.id, status="unlocked", stars=3),
    ])
    db.commit()
    topic = current(client, c.a)
    assert topic["id"] == str(c.topic.id) and topic["isNew"]
    assert topic["round"]["id"] == str(c.rounds[0].id)
    assert not current(client, c.b)["isNew"]


def test_real_submit_advances_round_and_fail_keeps_started(db, content, client):
    c = content
    auth = rounds.headers(c.a)
    path = f"/api/v1/rounds/{c.rounds[0].id}/submit"
    rounds.error(client.post(path, headers=auth, json={"answers": []}), 409, "round-incomplete")
    assert current(client, c.a)["isNew"]
    for index in range(len(c.words)):
        rounds.success(rounds.action(client, c, action="skip", word=index))
    assert current(client, c.a)["isNew"]  # Card actions have not submitted a Round.
    result = rounds.success(client.post(path, headers=auth, json={"answers": []}))
    assert result["passed"]
    topic = current(client, c.a)
    assert not topic["isNew"] and topic["round"]["id"] == str(c.rounds[1].id)
    result = rounds.success(client.post(
        f"/api/v1/rounds/{c.rounds[1].id}/submit", headers=auth, json={"answers": []},
    ))
    assert not result["passed"] and result["attempts"] == 1
    topic = current(client, c.a)
    assert not topic["isNew"] and topic["round"]["id"] == str(c.rounds[1].id)


def test_next_topic_without_submits_is_new(db, content, client):
    c = content
    db.add(UserTopicProgress(user_id=c.a.id, topic_id=c.topic.id, status="completed", stars=15))
    db.add_all(UserRoundProgress(user_id=c.a.id, round_id=r.id, status="completed", attempts=1) for r in c.rounds)
    db.add(UserRoundProgress(user_id=c.a.id, round_id=c.locked_round.id, status="unlocked", attempts=0))
    db.commit()
    topic = current(client, c.a)
    assert topic["id"] == str(c.locked_topic.id) and topic["isNew"]
    assert topic["round"]["id"] == str(c.locked_round.id)


@pytest.mark.parametrize("case", ["empty", "all_rounds_completed", "all_topics_completed", "no_selected_level"])
def test_nullable_current_round_and_topic(db, content, client, case):
    c = content
    if case == "empty":
        db.execute(delete(Question).where(Question.activity_id.in_([r.id for r in c.rounds])))
        db.execute(delete(Activity).where(Activity.lesson_id == c.lesson.id))
    elif case == "all_rounds_completed":
        db.add_all(UserRoundProgress(user_id=c.a.id, round_id=r.id, status="completed", attempts=0) for r in c.rounds)
    elif case == "all_topics_completed":
        db.add_all(UserTopicProgress(user_id=c.a.id, topic_id=t.id, status="completed", stars=0)
                   for t in (c.topic, c.locked_topic))
    else:
        c.a.selected_level_id = None
    db.commit()
    topic = current(client, c.a)
    if case in {"all_topics_completed", "no_selected_level"}:
        assert topic is None
    else:
        assert topic["round"] is None
        assert topic["isNew"] == (case == "empty")
