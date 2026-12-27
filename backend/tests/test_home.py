"""DB-free unit and contract coverage for the Sprint 4 Home draft."""
import logging
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import home
from app.core.dependencies import get_lesson_repository
from app.core.errors import AppError, register_handlers
from app.core.jwt import create_access_token
from app.database.session import get_db
from app.models.lesson import Lesson
from app.models.level import Level
from app.models.progress import UserTopicProgress
from app.models.topic import Topic
from app.models.user import User
from app.repositories.lesson_repository import LessonRepository
from app.repositories.topic_repository import LevelTopicProgress, TopicRepository
from app.schemas.enums import ContentStatus
from app.schemas.home import HomeDto, HomeRoundDto
from app.schemas.profile import LevelBriefDto, ProfileLevelDto
from app.schemas.progress import VocabularyStatsDto
from app.services import home_service, level_progress_provider, topic_service
from app.services.level_progress_provider import UserLevelProgress, build_level_progress
from app.services.topic_service import TopicState, compute_topic_states
from tests.conftest import assert_envelope, assert_error
from tests.factories import stored_user

TEST_SECRET = "home-unit-test-signing-key-not-a-real-secret"
HOME_KEYS = {"username", "level", "streak", "totalStars", "maxStars", "currentTopic", "reviewCount", "flashcardCount"}


@dataclass
class HomeContext:
    db: MagicMock
    user: User
    levels: list[Level]
    topics: list[Topic]
    lesson: Lesson
    snapshot: UserLevelProgress
    provider: MagicMock
    topic_provider: MagicMock
    topic_repo: MagicMock
    lesson_repo: MagicMock


@pytest.fixture
def ctx(monkeypatch: pytest.MonkeyPatch) -> HomeContext:
    db = MagicMock(spec=Session)
    db.scalar.return_value = None  # Fixture has no Activity; the new Home query returns null.
    levels = [Level(id=uuid.UUID(int=i), name=f"Level {i}", order_index=i) for i in range(1, 4)]
    user = stored_user(id=uuid.UUID(int=100), username="home_learner", selected_level_id=levels[0].id,
                       current_streak=99, last_learning_date=datetime.now(UTC).date())
    topics = [Topic(id=uuid.UUID(int=10 + i), level_id=levels[0].id, name=f"Topic {i}",
                    order_index=i + 1, theme_key="default") for i in range(3)]
    lesson = Lesson(id=uuid.UUID(int=20), topic_id=topics[0].id, title="First Lesson", order_index=1)
    snapshot = build_level_progress(user.id, user.selected_level_id, levels,
                                    {levels[0].id: 3, levels[1].id: 2},
                                    {levels[0].id: LevelTopicProgress(1, 0, 7)})
    provider = MagicMock(return_value=snapshot)
    topic_provider = MagicMock(side_effect=AssertionError("Home must reuse its snapshot"))
    topic_repo = MagicMock(spec=TopicRepository)
    topic_repo.get_by_level_id.return_value = list(reversed(topics))
    topic_repo.get_progress_by_topic_ids.return_value = {
        topics[0].id: UserTopicProgress(user_id=user.id, topic_id=topics[0].id, status="unlocked", stars=7)
    }
    lesson_repo = MagicMock(spec=LessonRepository)
    lesson_repo.get_by_topic_id.return_value = [lesson]
    monkeypatch.setattr(home_service, "get_user_level_progress", provider)
    monkeypatch.setattr(topic_service, "get_user_level_progress", topic_provider)
    monkeypatch.setattr(topic_service, "TopicRepository", lambda _db: topic_repo)
    monkeypatch.setattr(home_service, "LessonRepository", lambda _db: lesson_repo)
    monkeypatch.setattr(home_service, "get_vocabulary_statistics", lambda *_args, **_kwargs: VocabularyStatsDto(
        learned=8, in_flashcard=5, learning=2, review=2, mastered=1, skipped=1, due_today=3,
    ))
    db.get.return_value = user
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: TEST_SECRET)
    return HomeContext(db, user, levels, topics, lesson, snapshot, provider, topic_provider, topic_repo, lesson_repo)


def _all_completed(ctx: HomeContext) -> None:
    ctx.topic_repo.get_progress_by_topic_ids.return_value = {
        topic.id: UserTopicProgress(user_id=ctx.user.id, topic_id=topic.id, status="completed", stars=15)
        for topic in ctx.topics
    }


class TestPureHomeFunctions:
    @pytest.mark.parametrize("completed_count, expected_index", [(0, 0), (1, 1), (2, 2), (3, None)])
    def test_selects_first_incomplete_unlocked_topic(
        self, ctx: HomeContext, completed_count: int, expected_index: int | None,
    ) -> None:
        progress = {
            topic.id: UserTopicProgress(user_id=ctx.user.id, topic_id=topic.id, status="completed", stars=15)
            for topic in ctx.topics[:completed_count]
        }
        states = compute_topic_states(ctx.topics, progress, True)
        selected = home_service.select_current_topic(states)
        if expected_index is None:
            assert selected is None
        else:
            assert selected is not None and selected.topic is ctx.topics[expected_index]

    def test_empty_input_has_no_current_topic(self) -> None:
        assert home_service.select_current_topic([]) is None

    def test_locked_topics_are_never_selected(self, ctx: HomeContext) -> None:
        assert home_service.select_current_topic(compute_topic_states(ctx.topics, {}, False)) is None

    def test_sorting_ties_and_inputs_are_preserved(self, ctx: HomeContext) -> None:
        ctx.topics[1].order_index = ctx.topics[0].order_index
        states = [TopicState(topic, ContentStatus.UNLOCKED, 2) for topic in reversed(ctx.topics)]
        before = [(state.topic.id, state.topic.order_index, state.status, state.stars) for state in states]
        selected = home_service.select_current_topic(states)
        assert selected is not None and selected.topic is ctx.topics[0]
        assert [(state.topic.id, state.topic.order_index, state.status, state.stars) for state in states] == before

    @pytest.mark.parametrize("stars, maximum, expected", [(0, 0, 0.0), (0, 45, 0.0), (7, 45, 15.6), (1, 3, 33.3), (2, 3, 66.7)])
    def test_percentage(self, stars: int, maximum: int, expected: float) -> None:
        assert home_service.compute_progress_percent(stars, maximum) == expected


class TestHomeService:
    def test_reuses_snapshot_and_existing_topic_service(self, ctx: HomeContext, monkeypatch: pytest.MonkeyPatch) -> None:
        states_spy = MagicMock(wraps=topic_service.get_topic_states_for_level)
        monkeypatch.setattr(topic_service, "get_topic_states_for_level", states_spy)
        result = home_service.get_home(ctx.db, ctx.user)
        ctx.provider.assert_called_once_with(ctx.db, ctx.user)
        ctx.topic_provider.assert_not_called()
        states_spy.assert_called_once_with(ctx.db, ctx.user.id, ctx.levels[0].id, snapshot=ctx.snapshot)
        ctx.topic_repo.get_progress_by_topic_ids.assert_called_once_with(
            ctx.user.id, [topic.id for topic in reversed(ctx.topics)]
        )
        ctx.lesson_repo.get_by_topic_id.assert_called_once_with(ctx.topics[0].id)
        assert result.username == ctx.user.username
        assert result.level is not None
        assert (result.level.stars, result.level.max_stars, result.level.progress_percent) == (7, 45, 15.6)
        assert result.max_stars == 75
        assert result.current_topic is not None
        assert (result.current_topic.id, result.current_topic.lesson_id) == (ctx.topics[0].id, ctx.lesson.id)
        assert result.current_topic.round is None and result.current_topic.is_new is True
        assert (result.total_stars, result.review_count, result.flashcard_count) == (7, 3, 5)
        assert result.streak.current == 99 and result.streak.last_learning_date == ctx.user.last_learning_date
        for operation in (ctx.db.commit, ctx.db.flush, ctx.db.add, ctx.db.delete):
            operation.assert_not_called()

    def test_no_selected_level_skips_topic_and_lesson_queries(self, ctx: HomeContext) -> None:
        ctx.user.selected_level_id = None
        ctx.provider.return_value = build_level_progress(ctx.user.id, None, ctx.levels, {ctx.levels[0].id: 3}, {})
        result = home_service.get_home(ctx.db, ctx.user)
        assert result.level is None and result.current_topic is None
        assert result.max_stars == 45
        ctx.provider.assert_called_once_with(ctx.db, ctx.user)
        ctx.topic_repo.get_by_level_id.assert_not_called()
        ctx.lesson_repo.get_by_topic_id.assert_not_called()

    def test_completed_topic_moves_to_next_topic(self, ctx: HomeContext) -> None:
        ctx.topic_repo.get_progress_by_topic_ids.return_value = {
            ctx.topics[0].id: UserTopicProgress(user_id=ctx.user.id, topic_id=ctx.topics[0].id, status="completed", stars=15)
        }
        ctx.lesson.topic_id = ctx.topics[1].id
        result = home_service.get_home(ctx.db, ctx.user)
        assert result.current_topic is not None and result.current_topic.id == ctx.topics[1].id
        assert result.current_topic.is_new is True
        ctx.lesson_repo.get_by_topic_id.assert_called_once_with(ctx.topics[1].id)

    def test_all_topics_completed_skips_lesson(self, ctx: HomeContext) -> None:
        _all_completed(ctx)
        assert home_service.get_home(ctx.db, ctx.user).current_topic is None
        ctx.lesson_repo.get_by_topic_id.assert_not_called()

    def test_empty_selected_level(self, ctx: HomeContext) -> None:
        ctx.provider.return_value = build_level_progress(ctx.user.id, ctx.user.selected_level_id, ctx.levels, {}, {})
        ctx.topic_repo.get_by_level_id.return_value = []
        result = home_service.get_home(ctx.db, ctx.user)
        assert result.current_topic is None
        assert result.level is not None and result.level.max_stars == 0 and result.level.progress_percent == 0.0
        ctx.topic_repo.get_progress_by_topic_ids.assert_not_called()
        ctx.lesson_repo.get_by_topic_id.assert_not_called()

    def test_unknown_selected_level_is_not_silently_replaced(self, ctx: HomeContext) -> None:
        ctx.provider.return_value = build_level_progress(ctx.user.id, uuid.uuid4(), ctx.levels, {}, {})
        with pytest.raises(AppError) as exc:
            home_service.get_home(ctx.db, ctx.user)
        assert (exc.value.status_code, exc.value.type) == (404, "not-found")
        ctx.topic_repo.get_by_level_id.assert_not_called()

    def test_missing_lesson_is_internal_error(self, ctx: HomeContext, caplog: pytest.LogCaptureFixture) -> None:
        ctx.lesson_repo.get_by_topic_id.return_value = []
        with caplog.at_level(logging.ERROR, logger=home_service.__name__), pytest.raises(AppError) as exc:
            home_service.get_home(ctx.db, ctx.user)
        assert (exc.value.status_code, exc.value.type) == (500, "internal-error")
        assert [record.getMessage() for record in caplog.records] == ["Home current Topic has no Lesson"]
        assert ctx.user.username not in caplog.text

    def test_snapshot_of_another_user_is_rejected_before_queries(self, ctx: HomeContext) -> None:
        with pytest.raises(ValueError, match="must belong to the requested user"):
            topic_service.get_topic_states_for_level(ctx.db, uuid.uuid4(), ctx.levels[0].id, snapshot=ctx.snapshot)
        ctx.topic_repo.get_by_level_id.assert_not_called()
        ctx.topic_provider.assert_not_called()

    @pytest.mark.parametrize("topic_count, level_count", [(1, 1), (3, 3), (30, 30)])
    def test_query_count_is_constant(
        self, ctx: HomeContext, monkeypatch: pytest.MonkeyPatch, topic_count: int, level_count: int,
    ) -> None:
        levels = [Level(id=uuid.UUID(int=i), name=f"Level {i}", order_index=i) for i in range(1, level_count + 1)]
        topics = [Topic(id=uuid.UUID(int=1000 + i), level_id=levels[0].id, name=f"Topic {i}", order_index=i + 1)
                  for i in range(topic_count)]
        ctx.lesson.topic_id = topics[0].id
        results = [MagicMock() for _ in range(5)]
        for result, rows in zip(results, [levels, [], list(reversed(topics)), [], [ctx.lesson]], strict=True):
            result.all.return_value = rows
            result.__iter__.return_value = iter(rows)
        ctx.db.scalars.side_effect = results
        ctx.db.execute.side_effect = [[(levels[0].id, topic_count)], []]
        monkeypatch.setattr(home_service, "get_user_level_progress", level_progress_provider.get_user_level_progress)
        monkeypatch.setattr(topic_service, "TopicRepository", TopicRepository)
        monkeypatch.setattr(home_service, "LessonRepository", LessonRepository)
        result = home_service.get_home(ctx.db, ctx.user)
        assert result.current_topic is not None and result.current_topic.id == topics[0].id
        assert result.max_stars == topic_count * 15
        assert ctx.db.execute.call_count == 2 and ctx.db.scalars.call_count == 5
        assert ctx.db.scalar.call_count == 2  # First incomplete Activity and Topic started EXISTS.
        ctx.db.get.assert_not_called()
        ctx.topic_provider.assert_not_called()
        progress_query = ctx.db.scalars.call_args_list[3].args[0]
        assert ctx.user.id in progress_query.compile().params.values()


@pytest.fixture
def client(ctx: HomeContext) -> Iterator[TestClient]:
    app = FastAPI()
    register_handlers(app)
    app.include_router(home.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: ctx.db
    app.dependency_overrides[get_lesson_repository] = lambda: ctx.lesson_repo
    with TestClient(app) as test_client:
        yield test_client


def _headers(ctx: HomeContext) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(ctx.user.id)}", "X-Request-Id": "home-test"}


class TestHomeContract:
    def test_authenticated_payload_and_explicit_nulls(self, client: TestClient, ctx: HomeContext) -> None:
        response = client.get("/api/v1/home", headers=_headers(ctx))
        assert response.status_code == 200
        assert_envelope(response.json())
        assert response.headers["X-Request-Id"] == "home-test"
        data = response.json()["data"]
        assert set(data) == HOME_KEYS
        assert data == {
            "username": ctx.user.username,
            "level": {"id": str(ctx.levels[0].id), "name": "Level 1", "stars": 7, "maxStars": 45, "progressPercent": 15.6},
            "streak": {"current": 99, "lastLearningDate": ctx.user.last_learning_date.isoformat(),
                       "learnedToday": home_service.read_streak(ctx.user).learned_today},
            "totalStars": 7, "maxStars": 75,
            "currentTopic": {"id": str(ctx.topics[0].id), "name": ctx.topics[0].name,
                             "lessonId": str(ctx.lesson.id), "round": None, "isNew": True},
            "reviewCount": 3, "flashcardCount": 5,
        }
        ctx.provider.assert_called_once_with(ctx.db, ctx.user)
        ctx.topic_provider.assert_not_called()
        ctx.db.get.assert_called_once_with(User, ctx.user.id, populate_existing=True)  # Never a cached auth_version.

    def test_no_selected_level_retains_all_fields(self, client: TestClient, ctx: HomeContext) -> None:
        ctx.user.selected_level_id = None
        ctx.provider.return_value = build_level_progress(ctx.user.id, None, ctx.levels, {}, {})
        response = client.get("/api/v1/home", headers=_headers(ctx))
        assert response.status_code == 200
        assert_envelope(response.json())
        data = response.json()["data"]
        assert set(data) == HOME_KEYS
        assert data["level"] is None and data["currentTopic"] is None
        assert data["maxStars"] == 0
        assert data["streak"]["lastLearningDate"] == ctx.user.last_learning_date.isoformat()

    def test_all_completed_returns_null_current_topic(self, client: TestClient, ctx: HomeContext) -> None:
        _all_completed(ctx)
        response = client.get("/api/v1/home", headers=_headers(ctx))
        assert response.status_code == 200
        assert_envelope(response.json())
        assert response.json()["data"]["currentTopic"] is None

    @pytest.mark.parametrize("token_kind", ["missing", "invalid", "expired"])
    def test_authentication_errors(self, client: TestClient, ctx: HomeContext, token_kind: str) -> None:
        headers = {"X-Request-Id": "home-auth-error"}
        if token_kind == "invalid":
            headers["Authorization"] = "Bearer invalid-jwt"
        elif token_kind == "expired":
            past = int(datetime.now(UTC).timestamp()) - 3600
            token = jwt.encode({"sub": str(ctx.user.id), "iat": past - 3600, "exp": past}, TEST_SECRET, algorithm="HS256")
            headers["Authorization"] = f"Bearer {token}"
        response = client.get("/api/v1/home", headers=headers)
        assert response.status_code == 401
        assert_error(response.json(), "unauthorized")
        assert response.json()["error"]["traceId"] == response.headers["X-Request-Id"] == "home-auth-error"
        ctx.provider.assert_not_called()
        ctx.db.get.assert_not_called()

    def test_missing_lesson_error_envelope(self, client: TestClient, ctx: HomeContext) -> None:
        ctx.lesson_repo.get_by_topic_id.return_value = []
        response = client.get("/api/v1/home", headers=_headers(ctx))
        assert response.status_code == 500
        assert_error(response.json(), "internal-error")
        assert response.headers["X-Request-Id"] == response.json()["error"]["traceId"]
        assert response.json()["error"]["detail"] == "Learning content is unavailable"

    def test_openapi_and_shared_schemas(self, client: TestClient) -> None:
        document = client.get("/openapi.json").json()
        route = document["paths"]["/api/v1/home"]["get"]
        assert route["tags"] == ["Home"] and route["summary"]
        assert {"200", "401", "403", "404", "422", "500"} <= route["responses"].keys()
        assert route["security"] == [{"BearerAuth": []}]
        response_ref = route["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        envelope = document["components"]["schemas"][response_ref.rsplit("/", 1)[-1]]
        assert {"$ref": "#/components/schemas/HomeDto"} in envelope["properties"]["data"]["anyOf"]
        schema = HomeDto.model_json_schema(by_alias=True)
        assert set(schema["required"]) == HOME_KEYS
        assert set(schema["$defs"]["HomeCurrentTopicDto"]["required"]) == {"id", "name", "lessonId", "round", "isNew"}
        assert {"type": "null"} in schema["$defs"]["HomeCurrentTopicDto"]["properties"]["round"]["anyOf"]
        assert ProfileLevelDto is LevelBriefDto
        assert "LevelBriefDto" in schema["$defs"] and "StreakDto" in schema["$defs"]
        assert set(HomeRoundDto.model_json_schema(by_alias=True)["properties"]) == {"id", "roundNumber", "type"}

    def test_main_mounts_home_once(self) -> None:
        from app.main import app
        document = app.openapi()
        assert document["paths"]["/api/v1/home"]["get"]["tags"] == ["Home"]
        operation_ids = [operation["operationId"] for path in document["paths"].values() for operation in path.values()]
        assert len(operation_ids) == len(set(operation_ids))
