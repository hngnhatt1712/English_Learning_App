"""Vocabulary Quiz GET contract on guarded PostgreSQL fixtures."""
from copy import deepcopy
from uuid import UUID, uuid4

import pytest
from app.core.config import settings
from app.models import Question
from app.services import quiz_service

from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content
client = rounds.client
PATH = "/api/v1/vocabulary/quiz"
PAYLOADS = {
    "multiple_choice": {
        "options": [{"id": "o1", "text": "first"}, {"id": "o2", "text": "second"}],
        "correctOptionId": "o1",
    },
    "picture_choice": {
        "options": [{"id": "o1", "imageUrl": "media/image/first.png"},
                    {"id": "o2", "imageUrl": "media/image/second.png"}],
        "correctOptionId": "o1",
    },
    "fill_blank": {"sentence": "I see a ___.", "wordBank": ["cat", "dog"], "acceptedAnswers": ["cat"]},
    "translate": {
        "sourceText": "mèo", "direction": "vi_to_en", "acceptedAnswers": ["cat"],
        "tokens": [{"id": "t1", "text": "cat"}, {"id": "t2", "text": "dog"}],
        "acceptedSequences": [["t1"]],
    },
}


@pytest.fixture
def pool(db, content):
    c = content
    types = list(PAYLOADS)
    rows = []
    for index in range(24):
        kind = types[index % len(types)]
        payload = deepcopy(PAYLOADS[kind])
        if index == 6:
            payload["wordBank"] = None
        rows.append(Question(
            id=UUID(int=index + 100), source="vocabulary_quiz", topic_id=c.topic.id,
            type=kind, prompt="Quiz prompt", explanation="Internal explanation", payload=payload,
        ))
    db.add_all([*rows, Question(
        id=uuid4(), source="vocabulary_quiz", topic_id=c.locked_topic.id,
        type="multiple_choice", prompt="Other Topic", payload=PAYLOADS["multiple_choice"],
    ), Question(
        id=uuid4(), source="vocabulary_quiz", topic_id=c.topic.id,
        type="sentence_order", prompt="Unsupported type",
        payload={"tokens": [{"id": "t1", "text": "cat"}], "acceptedSequences": [["t1"]]},
    )])
    db.commit()
    return c, rows


def assert_public(value):
    if isinstance(value, dict):
        for key, child in value.items():
            assert not key.startswith(("correct", "accepted"))
            assert key not in {"payload", "isCorrect", "explanation"}
            assert_public(child)
    elif isinstance(value, list):
        for child in value:
            assert_public(child)


@pytest.mark.parametrize(("query", "size"), [({}, 10), ({"count": 5}, 5), ({"count": 20}, 20)])
def test_pick_and_shuffle_distinct_public_questions(pool, client, db, monkeypatch, query, size):
    c, rows = pool
    before = {str(row.id): deepcopy(row.payload) for row in rows}

    def sample(population, count):
        assert {question.id for question, _ in population} == {row.id for row in rows}
        # Repeatable nontrivial selection, deliberately with no quota per type.
        return population[2:count + 2][::-1]

    monkeypatch.setattr(quiz_service.random, "sample", sample)
    monkeypatch.setattr(quiz_service.random, "shuffle", list.reverse)
    result = rounds.success(client.get(PATH, headers=rounds.headers(c.a), params={"topicId": c.topic.id, **query}))
    assert_public(result)
    assert set(result) == {"topicId", "totalQuestions", "questions"}
    assert result["topicId"] == str(c.topic.id)
    assert result["totalQuestions"] == len(result["questions"]) == size
    ids = [item["id"] for item in result["questions"]]
    assert ids == [str(row.id) for row in rows[2:size + 2][::-1]]
    assert len(set(ids)) == size
    assert {item["type"] for item in result["questions"]} == set(PAYLOADS)
    for order, item in enumerate(result["questions"], 1):
        assert item["order"] == order
        assert item["audioUrl"] is item["imageUrl"] is None
        original = before[item["id"]]
        if "options" in item:
            expected = [option.copy() for option in original["options"][::-1]]
            for option in expected:
                if "imageUrl" in option:
                    option["imageUrl"] = settings.MEDIA_BASE_URL + option["imageUrl"]
            assert item["options"] == expected
        if "tokens" in item:
            assert item["tokens"] == original["tokens"][::-1]
        if "wordBank" in item:
            bank = original["wordBank"]
            assert item["wordBank"] == (None if bank is None else bank[::-1])
    assert not db.new and not db.dirty and not db.deleted
    assert {str(row.id): row.payload for row in rows} == before
    assert c.a.current_streak == 4


@pytest.mark.parametrize(("query", "field", "code"), [
    ({"topicId": None}, "topicId", "REQUIRED"),
    ({"topicId": "invalid"}, "topicId", "INVALID_FORMAT"),
    ({"count": 4}, "count", "MIN_VALUE"),
    ({"count": 21}, "count", "MAX_VALUE"),
])
def test_validation(client, content, query, field, code):
    params = {"topicId": content.topic.id, **query}
    rounds.error(client.get(PATH, headers=rounds.headers(content.a),
                            params={key: value for key, value in params.items() if value is not None}),
                 422, "validation-error", field, code)


def test_auth_and_topic_checked_before_loading_pool(client, content, monkeypatch):
    def unexpected_pool(*_args):
        pytest.fail("No pool access before authorization")

    monkeypatch.setattr(quiz_service, "get_vocabulary_quiz_pool", unexpected_pool)
    c = content
    rounds.error(client.get(PATH, params={"topicId": c.topic.id}), 401, "unauthorized")
    for topic, status, error in ((c.locked_topic.id, 403, "topic-locked"), (uuid4(), 404, "not-found")):
        rounds.error(client.get(PATH, headers=rounds.headers(c.a), params={"topicId": topic}), status, error)


def test_o12_counts_only_valid_questions(client, pool, db):
    c, rows = pool
    for row in rows[4:-1]:
        row.payload = {"internal": "PRIVATE_PAYLOAD"}
    rows[-1].image_url = "https://example.test/invalid.png"
    db.commit()
    response = client.get(PATH, headers=rounds.headers(c.a), params={"topicId": c.topic.id, "count": 5})
    rounds.error(response, 422, "validation-error", "count", "INVALID_VALUE")
    assert "PRIVATE_PAYLOAD" not in response.text
