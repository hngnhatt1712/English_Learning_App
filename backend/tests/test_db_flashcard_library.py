"""C3 contract tests on guarded, migrated scratch PostgreSQL."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.core.config import settings
from app.models import Level, Topic, UserVocabularyProgress
from tests import test_db_round_api as rounds

scratch_engine = rounds.scratch_engine
db = rounds.db
content = rounds.content
client = rounds.client
PATH = "/api/v1/flashcards"
ADDED = datetime(2026, 10, 4, tzinfo=timezone.utc)
FUTURE = datetime(2099, 10, 5, tzinfo=timezone.utc)


@pytest.fixture
def library(db, content):
    c = content
    level = Level(id=uuid4(), name="Second library level", order_index=c.level.order_index + 1)
    db.add(level)
    db.flush()
    equal_order = Topic(id=UUID(int=(1 << 128) - 1), level_id=level.id, name="Other Level", order_index=1)
    db.add(equal_order)
    db.flush()

    labels = [
        ("Zulu", "từ thứ nhất"), ("alpha", "nghĩa HẸP"), ("Alpha", "nghĩa rộng"),
        ("beta", "dấu 50%_ /"), ("Carrot", "hẹp"), ("delta", "dấu 50ab"),
        ("Echo", "từ cuối"), ("removed", "hẹp"), ("foreign", "hẹp"),
    ]
    for i, (word, meaning) in enumerate(labels):
        c.words[i].word, c.words[i].meaning = word, meaning
    c.words[1].example = "An example"
    c.words[3].image_url = None
    for i in (4, 5):
        c.words[i].topic_id, c.words[i].level_id = equal_order.id, level.id
    c.words[6].topic_id = c.locked_topic.id
    db.flush()

    for i, days in enumerate((1, 3, 3, None, 5, 2, 7, 8, 9)):
        db.add(UserVocabularyProgress(
            user_id=c.b.id if i == 8 else c.a.id, vocabulary_id=c.words[i].id,
            is_in_flashcard=i != 7, status="skipped" if i == 7 else "in_flashcard",
            added_to_flashcard_at=ADDED + timedelta(days=days) if days is not None else None,
            next_review=FUTURE if i != 3 else None,
        ))
    db.commit()
    return c, equal_order


def fetch(client, user, **query):
    return rounds.success(client.get(PATH, headers=rounds.headers(user), params=query))


def item_ids(data):
    return [item["id"] for item in data["items"]]


def test_default_groups_topics_and_returns_exact_dto(library, client, srs_fsrs):
    c, equal_order = library
    data = fetch(client, c.a)
    tied = sorted(str(c.words[i].id) for i in (1, 2))
    assert item_ids(data) == [*tied, *(str(c.words[i].id) for i in (0, 3, 4, 5, 6))]
    assert (data["total"], data["page"], data["limit"], data["totalPages"]) == (7, 1, 20, 1)
    item = data["items"][3]
    assert item == {
        "id": str(c.words[3].id), "topicId": str(c.topic.id), "topicName": c.topic.name,
        "word": "beta", "meaning": "dấu 50%_ /", "partOfSpeech": "noun",
        "phonetic": c.words[3].phonetic, "example": None, "imageUrl": None,
        "audioUrl": settings.MEDIA_BASE_URL + c.words[3].audio_url,
        "addedAt": None, "status": "in_flashcard", "nextReviewAt": None,
        "intervalDays": None, "retrievability": None, "memoryLevel": "not_reviewed",
    }
    assert data["items"][4]["topicName"] == equal_order.name
    assert data["items"][4]["nextReviewAt"] == "2099-10-05T00:00:00Z"
    assert data["items"][4]["addedAt"] == "2026-10-09T00:00:00Z"
    assert item_ids(fetch(client, c.b)) == [str(c.words[8].id)]


@pytest.mark.parametrize(("sort", "order"), [
    ("-addedAt", (6, 4, (1, 2), 5, 0, 3)),
    ("addedAt", (0, 5, (1, 2), 4, 6, 3)),
    ("word", ((1, 2), 3, 4, 5, 6, 0)),
])
def test_explicit_sort_and_stable_pages(library, client, sort, order):
    c, _ = library
    ids = [str(word.id) for word in c.words]
    expected = []
    for entry in order:
        expected.extend(sorted(ids[i] for i in entry) if isinstance(entry, tuple) else [ids[entry]])
    actual = []
    for page in range(1, 9):
        data = fetch(client, c.a, sort=sort, page=page, limit=1)
        assert (data["total"], data["page"], data["limit"], data["totalPages"]) == (7, page, 1, 7)
        actual.extend(item_ids(data))
    assert actual == expected


def test_filters_combine_and_escape_literal_search(library, client):
    c, _ = library
    assert fetch(client, c.a, topicId=str(c.topic.id))["total"] == 4
    assert set(item_ids(fetch(client, c.a, search=" HẸP "))) == {str(c.words[i].id) for i in (1, 4)}
    assert not fetch(client, c.a, search="hep")["items"]
    assert set(item_ids(fetch(client, c.a, search="AlPhA"))) == {str(c.words[i].id) for i in (1, 2)}
    for search in ("%", "_", "50%_ /"):
        assert item_ids(fetch(client, c.a, search=search)) == [str(c.words[3].id)]
    assert fetch(client, c.a, search="   ")["total"] == 7
    data = fetch(client, c.a, topicId=str(c.topic.id), search="hẹp", sort="word", page=1, limit=1)
    assert item_ids(data) == [str(c.words[1].id)]
    assert (data["total"], data["totalPages"]) == (1, 1)
    assert item_ids(fetch(client, c.a, topicId=str(c.locked_topic.id))) == [str(c.words[6].id)]
    assert fetch(client, c.b, topicId=str(c.locked_topic.id)) == {
        "items": [], "total": 0, "page": 1, "limit": 20, "totalPages": 0,
    }


@pytest.mark.parametrize(("query", "field", "code"), [
    ({"sort": "-word"}, "sort", "INVALID_ENUM"),
    ({"limit": 101}, "limit", "MAX_VALUE"),
    ({"page": 0}, "page", "MIN_VALUE"),
    ({"topicId": "bad-id"}, "topicId", "INVALID_FORMAT"),
    ({"search": "x" * 51}, "search", "MAX_LENGTH"),
])
def test_validation_errors(client, content, query, field, code):
    response = client.get(PATH, headers=rounds.headers(content.a), params=query)
    rounds.error(response, 422, "validation-error", field, code)


def test_auth_and_unknown_topic(client, content):
    rounds.error(client.get(PATH), 401, "unauthorized")
    response = client.get(PATH, headers=rounds.headers(content.a), params={"topicId": str(uuid4())})
    rounds.error(response, 404, "not-found")
