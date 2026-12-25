"""Review queue HTTP contract against an isolated in-memory SQL database."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.core.config import settings
from app.core.jwt import create_access_token
from app.database.session import get_db
from app.main import app
from app.models import User, UserVocabularyProgress, Vocabulary
from app.services import flashcard_service
from tests.conftest import assert_envelope, assert_error

PATH = "/api/v1/flashcards/review"
NOW = datetime(2026, 10, 4, 10, tzinfo=timezone.utc)
EARLIER = NOW - timedelta(days=1)
USER_ID = UUID(int=101)
OTHER_ID = UUID(int=102)


class FixedClock(datetime):
    instant = NOW

    @classmethod
    def now(cls, tz=None):
        return cls.instant.astimezone(tz)


@pytest.fixture
def client(monkeypatch, srs_fsrs):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    metadata = MetaData()
    with engine.begin() as connection:
        for model in (User, Vocabulary, UserVocabularyProgress):
            table = model.__table__.to_metadata(metadata)
            # PostgreSQL-only CHECK, unrelated to the read query exercised here.
            for constraint in list(table.constraints):
                if str(constraint.name).endswith("ease_factor_min_finite"):
                    table.constraints.remove(constraint)
            connection.execute(CreateTable(table, include_foreign_key_constraints=[]))

    with Session(engine) as session:
        for user_id in (USER_ID, OTHER_ID):
            session.add(User(id=user_id, username=user_id.hex, email=f"{user_id.hex}@example.test",
                             password_hash="test-only"))
        for number in range(1, 8):
            session.add(Vocabulary(
                id=UUID(int=number), topic_id=UUID(int=201), level_id=UUID(int=202),
                word=f"word {number}", meaning="meaning", part_of_speech="noun",
                phonetic="/wɜːd/", audio_url="media/audio/word.v1.mp3",
            ))

        def add_card(number, due, *, owner=USER_ID, in_flashcard=True, reviewed=None):
            session.add(UserVocabularyProgress(
                user_id=owner, vocabulary_id=UUID(int=number), is_in_flashcard=in_flashcard,
                status=("review" if reviewed else "in_flashcard") if in_flashcard else "skipped",
                next_review=due, last_reviewed=reviewed, added_to_flashcard_at=due if in_flashcard else None,
                repetition_count=2 if reviewed else 0, interval=6 if reviewed else 0,
            ))

        add_card(3, EARLIER, reviewed=EARLIER - timedelta(days=6))
        add_card(2, NOW)  # C1 initializes next_review to the instant the card was added.
        add_card(1, NOW)
        add_card(4, NOW + timedelta(microseconds=1))
        add_card(5, None)
        add_card(6, EARLIER, in_flashcard=False)
        add_card(7, EARLIER, owner=OTHER_ID)
        session.commit()

    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def record_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement)

    monkeypatch.setattr(flashcard_service, "datetime", FixedClock)
    monkeypatch.setattr(settings, "MEDIA_BASE_URL", "https://example.test/static/")

    def db_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, db_session)
    try:
        with TestClient(app) as test_client:
            yield test_client
        assert all(statement.lstrip().startswith("SELECT ") for statement in statements)
    finally:
        engine.dispose()


def headers(user_id=USER_ID):
    return {"Authorization": f"Bearer {create_access_token(str(user_id))}"}


def fetch(client, *, user_id=USER_ID, **params):
    response = client.get(PATH, params=params, headers=headers(user_id))
    assert response.status_code == 200
    body = response.json()
    assert_envelope(body)
    return body["data"]


def test_due_flashcards_contract(client):
    data = fetch(client)
    assert set(data) == {"items", "total", "page", "limit", "totalPages"}
    assert (data["page"], data["limit"], data["total"], data["totalPages"]) == (1, 20, 3, 1)
    first, boundary, other_boundary = data["items"]
    assert [item["vocabulary"]["id"] for item in data["items"]] == [str(UUID(int=i)) for i in (3, 1, 2)]
    assert first["nextReviewAt"] == "2026-10-03T10:00:00Z"
    assert first["lastReviewedAt"] == "2026-09-27T10:00:00Z"
    assert first["repetitionCount"] == 2 and first["intervalDays"] == 6
    assert first["vocabulary"]["status"] == "review"
    assert boundary["nextReviewAt"] == other_boundary["nextReviewAt"] == "2026-10-04T10:00:00Z"
    assert boundary["lastReviewedAt"] is None and boundary["repetitionCount"] == 0
    assert boundary["vocabulary"]["status"] == "in_flashcard"
    assert boundary["vocabulary"]["isInFlashcard"] is True
    assert boundary["vocabulary"]["audioUrl"] == "https://example.test/static/media/audio/word.v1.mp3"
    assert boundary["vocabulary"]["imageUrl"] is None
    assert type(boundary["easeFactor"]) is float and boundary["easeFactor"] == 2.5
    assert set(boundary) == {
        "vocabulary", "repetitionCount", "intervalDays", "easeFactor", "lastReviewedAt", "nextReviewAt",
        "retrievability", "memoryLevel", "intervalPreview",
    }
    assert (boundary["retrievability"], boundary["memoryLevel"]) == (None, "not_reviewed")
    assert boundary["intervalPreview"] == {"again": 0, "hard": 1, "good": 2, "easy": 8}
    assert set(boundary["vocabulary"]) == {
        "id", "topicId", "levelId", "word", "meaning", "partOfSpeech", "phonetic", "example",
        "imageUrl", "audioUrl", "status", "isInFlashcard",
    }
    assert fetch(client, user_id=OTHER_ID)["total"] == 1


def test_page_order_and_totals(client):
    for page, word_id in enumerate((3, 1, 2), start=1):
        data = fetch(client, page=page, limit=1)
        assert (data["page"], data["limit"], data["total"], data["totalPages"]) == (page, 1, 3, 3)
        assert [item["vocabulary"]["id"] for item in data["items"]] == [str(UUID(int=word_id))]
    assert fetch(client, page=4, limit=1) == {"items": [], "total": 3, "page": 4, "limit": 1, "totalPages": 3}


def test_no_cards_due(client, monkeypatch):
    monkeypatch.setattr(FixedClock, "instant", EARLIER - timedelta(seconds=1))
    assert fetch(client) == {"items": [], "total": 0, "page": 1, "limit": 20, "totalPages": 0}


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [("limit", 101, "MAX_VALUE"), ("limit", 0, "MIN_VALUE"), ("page", 0, "MIN_VALUE")],
)
def test_invalid_pagination(client, field, value, code):
    response = client.get(PATH, params={field: value}, headers=headers())
    assert response.status_code == 422
    assert_error(response.json(), "validation-error", code)
    assert response.json()["error"]["errors"][0]["field"] == field
    assert response.json()["error"]["traceId"] == response.headers["X-Request-Id"]


def test_requires_authentication(client):
    response = client.get(PATH)
    assert response.status_code == 401
    assert_error(response.json(), "unauthorized")
