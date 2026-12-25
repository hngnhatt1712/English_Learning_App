"""Vocabulary catalog contract against PostgreSQL with real Topic and Level state."""
from uuid import uuid4

import pytest
from app.core.config import settings
from app.models import Level, Topic, UserTopicProgress, UserVocabularyProgress
from sqlalchemy import event

from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content
client = rounds.client
PATH = "/api/v1/vocabulary"


def fetch(client, user, **query):
    return rounds.success(client.get(PATH, headers=rounds.headers(user), params=query))


@pytest.fixture
def catalog(db, content):
    c = content
    other = Level(id=uuid4(), name="Locked catalog level", order_index=c.level.order_index + 1)
    db.add(other)
    db.flush()
    topic = Topic(id=uuid4(), level_id=other.id, name="Locked by level", order_index=1)
    db.add(topic)
    db.flush()
    for word, label in zip(c.words, ["Zulu", "alpha", "Alpha", "Beta", "Carrot"], strict=False):
        word.word = label
    c.words[0].meaning = "dấu 50%_"
    c.words[1].meaning = "nghĩa HẸP"
    c.words[2].meaning = "nghĩa HẸP"
    c.words[1].example = "An example"
    c.words[1].image_url = None
    c.words[8].topic_id = c.locked_topic.id
    c.words[9].topic_id, c.words[9].level_id = topic.id, other.id
    db.add(UserVocabularyProgress(
        user_id=c.a.id, vocabulary_id=c.words[1].id, is_in_flashcard=True, status="in_flashcard",
    ))
    db.commit()
    return c, topic


def test_filters_dto_and_missing_progress(catalog, client, db):
    c, _ = catalog
    query = {"topicId": str(c.topic.id), "levelId": str(c.level.id), "search": " HẸP ", "status": "new"}
    assert [item["id"] for item in fetch(client, c.a, **query)["items"]] == [str(c.words[2].id)]
    assert fetch(client, c.b, **query)["total"] == 2
    saved = fetch(client, c.a, **{**query, "status": "in_flashcard"})["items"]
    word = c.words[1]
    assert saved == [{
        "id": str(word.id), "topicId": str(c.topic.id), "levelId": str(c.level.id),
        "word": "alpha", "meaning": "nghĩa HẸP", "partOfSpeech": "noun", "phonetic": word.phonetic,
        "example": "An example", "imageUrl": None, "audioUrl": settings.MEDIA_BASE_URL + word.audio_url,
        "status": "in_flashcard", "isInFlashcard": True,
    }]
    missing = next(item for item in fetch(client, c.b, **query)["items"] if item["id"] == str(word.id))
    assert (missing["status"], missing["isInFlashcard"]) == ("new", False)
    assert fetch(client, c.b, search="hep")["total"] == 0
    for search in ("%_", "_", "%"):
        assert [item["id"] for item in fetch(client, c.b, search=search)["items"]] == [str(c.words[0].id)]
    assert fetch(client, c.b, search="   ")["total"] == 8
    assert not db.new and not db.dirty and not db.deleted
    assert c.a.current_streak == c.b.current_streak == 4


def test_access_errors_and_empty_intersection(catalog, client, db):
    c, locked_level = catalog
    for topic in (c.locked_topic, locked_level):
        # An explicit locked Topic takes precedence over a nonexistent Level.
        rounds.error(client.get(PATH, headers=rounds.headers(c.a), params={
            "topicId": str(topic.id), "levelId": str(uuid4()),
        }), 403, "topic-locked")
    for query in ({"topicId": str(uuid4())}, {"levelId": str(uuid4())}):
        rounds.error(client.get(PATH, headers=rounds.headers(c.a), params=query), 404, "not-found")
    for query in (
        {"levelId": str(locked_level.level_id)},
        {"topicId": str(c.topic.id), "levelId": str(locked_level.level_id)},
    ):
        assert fetch(client, c.a, **query) == {"items": [], "total": 0, "page": 1, "limit": 20, "totalPages": 0}
    db.add(UserTopicProgress(user_id=c.a.id, topic_id=c.topic.id, status="completed", stars=0))
    db.commit()
    assert fetch(client, c.a, topicId=str(c.topic.id))["total"] == 8
    assert fetch(client, c.a, topicId=str(c.locked_topic.id))["total"] == 1
    assert fetch(client, c.b)["total"] == 8


@pytest.mark.parametrize(("query", "field", "code"), [
    ({"topicId": "invalid"}, "topicId", "INVALID_FORMAT"),
    ({"levelId": "invalid"}, "levelId", "INVALID_FORMAT"),
    ({"sort": "name"}, "sort", "INVALID_ENUM"),
    ({"status": "unknown"}, "status", "INVALID_ENUM"),
    ({"limit": 101}, "limit", "MAX_VALUE"),
])
def test_invalid_queries(content, client, query, field, code):
    rounds.error(client.get(PATH, headers=rounds.headers(content.a), params=query),
                 422, "validation-error", field, code)


def test_bearer_required(client):
    rounds.error(client.get(PATH), 401, "unauthorized")


@pytest.mark.parametrize("sort", ["word", "-word"])
def test_stable_pages(catalog, client, sort):
    c, _ = catalog
    words = sorted(c.words[:8], key=lambda word: str(word.id))
    words.sort(key=lambda word: word.word.lower(), reverse=sort == "-word")
    expected = [str(word.id) for word in words]
    actual = []
    for page in range(1, 6):
        data = fetch(client, c.a, sort=sort, page=page, limit=2)
        assert (data["total"], data["page"], data["totalPages"]) == (8, page, 4)
        actual.extend(item["id"] for item in data["items"])
        if page == 5:
            assert data["items"] == []
    assert actual == expected


def test_query_count_does_not_grow_with_page_size(catalog, client, scratch_engine):
    c, _ = catalog
    queries = []

    def record(_conn, _cursor, statement, _params, _context, _many):
        queries.append(statement)

    event.listen(scratch_engine, "before_cursor_execute", record)
    try:
        results = []
        for limit in (1, 8):
            queries.clear()
            assert len(fetch(client, c.a, limit=limit)["items"]) == limit
            results.append(sum(query.lstrip().upper().startswith("SELECT") for query in queries))
            assert all(query.lstrip().split()[0].upper() not in {"INSERT", "UPDATE", "DELETE"} for query in queries)
    finally:
        event.remove(scratch_engine, "before_cursor_execute", record)
    assert 0 < results[0] == results[1], results
