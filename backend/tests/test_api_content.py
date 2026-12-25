"""Contract tests for content APIs using real services and mocked repositories."""
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from app.api import lessons, levels, profile, topics
from app.core.dependencies import get_current_user, get_lesson_repository
from app.core.errors import register_handlers
from app.database.session import get_db
from app.models.lesson import Lesson
from app.models.level import Level
from app.models.progress import UserTopicProgress
from app.models.topic import Topic
from app.models.user import User
from app.repositories.lesson_repository import LessonRepository
from app.repositories.level_repository import LevelRepository
from app.repositories.topic_repository import LevelTopicProgress, TopicRepository
from app.repositories.user_repository import UserRepository
from app.schemas.lesson import RoundDto
from app.services import (
    level_progress_provider,
    level_service,
    profile_service,
    topic_service,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from tests.conftest import assert_envelope, assert_error
from tests.factories import stored_user

TOPIC_KEYS = {"id", "levelId", "name", "description", "orderIndex", "status", "stars",
              "maxStars", "roundsCompleted", "roundsTotal", "progressPercent", "themeKey"}
LESSON_KEYS = {"id", "topicId", "title", "description", "orderIndex"}


@dataclass
class Context:
    client: TestClient
    app: FastAPI
    db: MagicMock
    user: User
    levels: list[Level]
    topics: list[Topic]
    lessons: list[Lesson]
    topic_repo: MagicMock
    lesson_repo: MagicMock


@pytest.fixture
def ctx(monkeypatch: pytest.MonkeyPatch) -> Context:
    db = MagicMock(spec=Session)
    level_rows = [Level(id=uuid.UUID(int=i), name=f"Level {i}", order_index=i) for i in range(1, 4)]
    user = stored_user(
        id=uuid.UUID(int=100), selected_level_id=level_rows[0].id,
        username="learner", email="learner@example.com", current_streak=0,
        last_learning_date=None, created_at=datetime.now(UTC),
    )
    topic_rows = [
        Topic(id=uuid.UUID(int=10), level_id=level_rows[0].id, name="First", order_index=1, theme_key="food"),
        Topic(id=uuid.UUID(int=11), level_id=level_rows[0].id, name="Second", order_index=2, theme_key=""),
        Topic(id=uuid.UUID(int=12), level_id=level_rows[1].id, name="Third", order_index=1, theme_key=None),
    ]
    lesson_rows = [
        Lesson(id=uuid.UUID(int=20 + i), topic_id=topic.id, title=topic.name, order_index=1)
        for i, topic in enumerate(topic_rows)
    ]
    level_repo = MagicMock(spec=LevelRepository)
    level_repo.get_all.return_value = list(reversed(level_rows))
    topic_repo = MagicMock(spec=TopicRepository)
    topic_repo.get_counts_by_level.return_value = {level_rows[0].id: 2, level_rows[1].id: 1}
    topic_repo.get_progress_totals_by_level.return_value = {}
    topic_repo.get_by_level_id.side_effect = lambda key: [t for t in reversed(topic_rows) if t.level_id == key]
    topic_repo.get_by_id.side_effect = lambda key: next((t for t in topic_rows if t.id == key), None)
    topic_repo.get_progress_by_topic_ids.return_value = {}
    topic_repo.round_totals.return_value = {}
    lesson_repo = MagicMock(spec=LessonRepository)
    lesson_repo.get_by_id.side_effect = lambda key: next((v for v in lesson_rows if v.id == key), None)
    lesson_repo.get_by_topic_id.side_effect = lambda key: [v for v in lesson_rows if v.topic_id == key]
    user_repo = MagicMock(spec=UserRepository)
    user_repo.get_by_id.return_value = user
    user_repo.get_by_username.return_value = None
    def select_level(user_id: uuid.UUID, level_id: uuid.UUID) -> User:
        assert user_id == user.id
        user.selected_level_id = level_id
        return user
    user_repo.update_selected_level.side_effect = select_level
    level_repo.get_by_id.side_effect = lambda key: next((v for v in level_rows if v.id == key), None)
    monkeypatch.setattr(level_service, "LevelRepository", lambda _db: level_repo)
    monkeypatch.setattr(level_progress_provider, "LevelRepository", lambda _db: level_repo)
    monkeypatch.setattr(level_progress_provider, "TopicRepository", lambda _db: topic_repo)
    monkeypatch.setattr(topic_service, "TopicRepository", lambda _db: topic_repo)
    monkeypatch.setattr(topic_service, "UserRepository", lambda _db: user_repo)
    monkeypatch.setattr(topic_service, "LessonRepository", lambda _db: lesson_repo)
    monkeypatch.setattr(profile_service, "LevelRepository", lambda _db: level_repo)
    monkeypatch.setattr(profile_service, "UserRepository", lambda _db: user_repo)
    app = FastAPI()
    register_handlers(app)
    for router in (levels.router, topics.router, lessons.router, profile.router):
        app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_lesson_repository] = lambda: lesson_repo
    return Context(TestClient(app), app, db, user, level_rows, topic_rows, lesson_rows, topic_repo, lesson_repo)


def _error(response: Response, code: int, error_type: str) -> None:
    assert response.status_code == code
    assert_error(response.json(), error_type)
    assert response.headers["X-Request-Id"] == response.json()["error"]["traceId"]


def test_levels_real_statistics_and_completion(ctx: Context) -> None:
    ctx.topic_repo.get_progress_totals_by_level.return_value = {
        ctx.levels[0].id: LevelTopicProgress(2, 2, 24)
    }
    response = ctx.client.get("/api/v1/levels", headers={"X-Request-Id": "content-test"})
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "content-test"
    assert_envelope(response.json())
    items = response.json()["data"]["items"]
    assert [v["orderIndex"] for v in items] == [1, 2, 3]
    assert set(items[0]) == {"id", "name", "description", "orderIndex", "status", "stars", "maxStars", "topicsCompleted", "topicsTotal"}
    assert [(v["topicsTotal"], v["maxStars"], v["stars"]) for v in items] == [(2, 30, 24), (1, 15, 0), (0, 0, 0)]
    assert [v["status"] for v in items] == ["completed", "unlocked", "locked"]
    assert items[0]["topicsCompleted"] == 2
    ctx.topic_repo.get_progress_totals_by_level.assert_called_once_with(ctx.user.id)


def test_topics_shape_order_stars_and_theme_fallback(ctx: Context) -> None:
    ctx.topic_repo.get_progress_by_topic_ids.return_value = {
        ctx.topics[0].id: UserTopicProgress(user_id=ctx.user.id, topic_id=ctx.topics[0].id, status="completed", stars=12)
    }
    response = ctx.client.get(f"/api/v1/topics?levelId={ctx.levels[0].id}")
    assert response.status_code == 200
    assert response.headers["X-Request-Id"]
    assert_envelope(response.json())
    items = response.json()["data"]["items"]
    assert [v["orderIndex"] for v in items] == [1, 2]
    assert [v["stars"] for v in items] == [12, 0]
    assert [v["themeKey"] for v in items] == ["food", "default"]
    for item in items:
        assert set(item) == TOPIC_KEYS
        assert item["description"] is None
        assert (item["maxStars"], item["roundsCompleted"], item["roundsTotal"], item["progressPercent"]) == (15, 0, 5, 0.0)


@pytest.mark.parametrize("query", ["", "?levelId=bad", "?level_id=bad"])
def test_topics_invalid_query(ctx: Context, query: str) -> None:
    _error(ctx.client.get("/api/v1/topics" + query), 422, "validation-error")


def test_topics_unknown_level(ctx: Context) -> None:
    _error(ctx.client.get(f"/api/v1/topics?levelId={uuid.uuid4()}"), 404, "not-found")


def test_locked_level_and_empty_level(ctx: Context) -> None:
    response = ctx.client.get(f"/api/v1/topics?levelId={ctx.levels[1].id}")
    assert response.status_code == 200
    item = response.json()["data"]["items"][0]
    assert item["status"] == "locked"
    assert item["themeKey"] == "default"
    empty = ctx.client.get(f"/api/v1/topics?levelId={ctx.levels[2].id}")
    assert empty.status_code == 200
    assert empty.json()["data"] == {"items": []}


@pytest.mark.parametrize("index", [0, 1, 2])
def test_topic_detail_including_locked_topics(ctx: Context, index: int) -> None:
    topic = ctx.topics[index]
    ctx.topic_repo.get_progress_by_topic_ids.return_value = {
        topic.id: UserTopicProgress(user_id=ctx.user.id, topic_id=topic.id, status="unlocked", stars=7)
    }
    response = ctx.client.get(f"/api/v1/topics/{ctx.topics[index].id}")
    assert response.status_code == 200
    assert_envelope(response.json())
    data = response.json()["data"]
    assert set(data) == TOPIC_KEYS | {"lessons"}
    assert data["status"] == ("unlocked" if index == 0 else "locked")
    assert len(data["lessons"]) == 1
    assert set(data["lessons"][0]) == LESSON_KEYS
    assert data["lessons"][0]["id"] == str(ctx.lessons[index].id)
    assert data["themeKey"] == ("food" if index == 0 else "default")
    assert (data["roundsTotal"], data["roundsCompleted"], data["progressPercent"], data["maxStars"], data["stars"]) == (5, 0, 0.0, 15, 7)
    items = ctx.client.get(f"/api/v1/topics?levelId={topic.level_id}").json()["data"]["items"]
    listed = next(item for item in items if item["id"] == str(topic.id))
    assert listed == {key: value for key, value in data.items() if key != "lessons"}
    ctx.db.flush.assert_not_called()
    ctx.db.commit.assert_not_called()


def test_topic_without_lessons(ctx: Context) -> None:
    ctx.lessons.clear()
    response = ctx.client.get(f"/api/v1/topics/{ctx.topics[0].id}")
    assert response.status_code == 200
    assert response.json()["data"]["lessons"] == []


@pytest.mark.parametrize("resource", ["topics", "lessons"])
def test_detail_not_found_and_uuid_validation(ctx: Context, resource: str) -> None:
    _error(ctx.client.get(f"/api/v1/{resource}/{uuid.uuid4()}"), 404, "not-found")
    _error(ctx.client.get(f"/api/v1/{resource}/invalid"), 422, "validation-error")


@pytest.mark.parametrize("completed", [False, True])
def test_accessible_lesson_has_empty_rounds(ctx: Context, completed: bool) -> None:
    if completed:
        ctx.topic_repo.get_progress_by_topic_ids.return_value = {
            ctx.topics[0].id: UserTopicProgress(user_id=ctx.user.id, topic_id=ctx.topics[0].id, status="completed", stars=15)
        }
    response = ctx.client.get(f"/api/v1/lessons/{ctx.lessons[0].id}")
    assert response.status_code == 200
    assert_envelope(response.json())
    assert set(response.json()["data"]) == LESSON_KEYS | {"rounds"}
    assert response.json()["data"]["rounds"] == []


def test_lesson_existence_checked_before_topic_access(ctx: Context) -> None:
    _error(ctx.client.get(f"/api/v1/lessons/{uuid.uuid4()}"), 404, "not-found")
    ctx.topic_repo.get_by_id.assert_not_called()
    _error(ctx.client.get(f"/api/v1/lessons/{ctx.lessons[1].id}"), 403, "topic-locked")


@pytest.mark.parametrize("path", ["/levels", "/topics?levelId=bad", "/topics/bad", "/lessons/bad"])
def test_content_routes_require_authentication(ctx: Context, path: str) -> None:
    ctx.app.dependency_overrides.pop(get_current_user)
    _error(ctx.client.get("/api/v1" + path), 401, "unauthorized")


def test_openapi_documents_routes_parameters_and_responses(ctx: Context) -> None:
    document = ctx.client.get("/openapi.json").json()
    for path, errors in (
        ("/api/v1/topics", {"401", "404", "422"}),
        ("/api/v1/topics/{topicId}", {"401", "404", "422"}),
        ("/api/v1/lessons/{lessonId}", {"401", "403", "404", "422"}),
    ):
        route = document["paths"][path]["get"]
        assert route["summary"] and route["tags"]
        assert errors <= set(route["responses"])
        assert route["security"] == [{"BearerAuth": []}]
    parameters = document["paths"]["/api/v1/topics"]["get"]["parameters"]
    assert parameters == [{"name": "levelId", "in": "query", "required": True,
                           "schema": {"type": "string", "format": "uuid", "title": "Levelid"}}]
    round_fields = RoundDto.model_json_schema(by_alias=True)["properties"]
    assert set(round_fields) == {"id", "lessonId", "roundNumber", "type", "title", "status", "stars", "bestScorePercent", "attempts", "totalQuestions"}


def test_main_mounts_content_routes_once() -> None:
    from app.main import app
    paths = app.openapi()["paths"]
    for path in ("/api/v1/topics", "/api/v1/topics/{topicId}", "/api/v1/lessons/{lessonId}"):
        assert path in paths and "get" in paths[path]
    operation_ids = [operation["operationId"] for path in paths.values() for operation in path.values()]
    assert len(operation_ids) == len(set(operation_ids))


@pytest.mark.parametrize("progress_kind", ["none", "started", "previous_completed", "first_selection"])
def test_profile_selection_uses_shared_progress(ctx: Context, progress_kind: str) -> None:
    target = ctx.levels[1].id
    if progress_kind == "started":
        ctx.topic_repo.get_progress_totals_by_level.return_value = {target: LevelTopicProgress(1, 0, 0)}
    elif progress_kind == "previous_completed":
        ctx.topic_repo.get_progress_totals_by_level.return_value = {ctx.levels[0].id: LevelTopicProgress(2, 2, 24)}
    elif progress_kind == "first_selection":
        ctx.user.selected_level_id = None
    response = ctx.client.put("/api/v1/profile", json={"selectedLevelId": str(target)})
    if progress_kind == "none":
        _error(response, 403, "level-locked")
        assert ctx.user.selected_level_id == ctx.levels[0].id
        ctx.db.commit.assert_not_called()
    else:
        assert response.status_code == 200
        assert ctx.user.selected_level_id == target
        assert response.json()["data"]["level"]["id"] == str(target)
    ctx.topic_repo.get_progress_totals_by_level.assert_called_once_with(ctx.user.id)


def test_lesson_repository_uses_read_only_ordered_queries() -> None:
    db = MagicMock(spec=Session)
    repository = LessonRepository(db)
    lesson_id, topic_id = uuid.uuid4(), uuid.uuid4()
    db.scalars.return_value.one_or_none.return_value = None
    assert repository.get_by_id(lesson_id) is None
    assert lesson_id in db.scalars.call_args.args[0].compile().params.values()
    db.scalars.return_value.all.return_value = []
    assert repository.get_by_topic_id(topic_id) == []
    query = db.scalars.call_args.args[0]
    assert topic_id in query.compile().params.values()
    assert "ORDER BY lessons.order_index ASC, lessons.id ASC" in str(query)
    db.flush.assert_not_called()
    db.commit.assert_not_called()
