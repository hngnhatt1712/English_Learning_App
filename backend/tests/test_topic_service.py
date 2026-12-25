"""DB-free tests for TopicRepository and topic state computation/orchestration."""
import uuid
from dataclasses import FrozenInstanceError, dataclass
from inspect import signature
from unittest.mock import MagicMock

import pytest
from app.core.errors import AppError
from app.models.level import Level
from app.models.progress import UserTopicProgress
from app.models.topic import Topic
from app.models.user import User
from app.repositories.level_repository import LevelRepository
from app.repositories.topic_repository import TopicRepository
from app.repositories.user_repository import UserRepository
from app.schemas.enums import ContentStatus
from app.services import topic_service
from app.services.level_progress_provider import UserLevelProgress
from app.services.topic_service import TopicState, compute_topic_states
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from tests.factories import stored_user

USER_ID = uuid.UUID(int=201)
LEVEL_ID = uuid.UUID(int=102)
LOCKED = ContentStatus.LOCKED
UNLOCKED = ContentStatus.UNLOCKED
COMPLETED = ContentStatus.COMPLETED


@pytest.fixture
def topics() -> list[Topic]:
    return [
        Topic(id=uuid.UUID(int=index), level_id=LEVEL_ID, name=f"Topic {index}", order_index=index)
        for index in range(1, 4)
    ]


def _progress(topic: Topic, status: str, stars: int = 0) -> UserTopicProgress:
    return UserTopicProgress(user_id=USER_ID, topic_id=topic.id, status=status, stars=stars)


@pytest.mark.parametrize(
    ("stored", "level_unlocked", "expected"),
    [
        ((None, None, None), True, [UNLOCKED, LOCKED, LOCKED]),
        (("completed", None, None), True, [COMPLETED, UNLOCKED, LOCKED]),
        (("completed", "completed", None), True, [COMPLETED, COMPLETED, UNLOCKED]),
        (("completed", "completed", "completed"), True, [COMPLETED, COMPLETED, COMPLETED]),
        (("completed", "completed", "completed"), False, [LOCKED, LOCKED, LOCKED]),
        (("locked", "unlocked", "unlocked"), True, [UNLOCKED, LOCKED, LOCKED]),
        (("completed", "locked", "unlocked"), True, [COMPLETED, UNLOCKED, LOCKED]),
        ((None, "completed", None), True, [UNLOCKED, COMPLETED, UNLOCKED]),
        (("unlocked", "unlocked", "unlocked"), False, [LOCKED, LOCKED, LOCKED]),
        ((None, None, None), False, [LOCKED, LOCKED, LOCKED]),
    ],
)
def test_compute_topic_states_rules(
    topics: list[Topic],
    stored: tuple[str | None, ...],
    level_unlocked: bool,
    expected: list[ContentStatus],
) -> None:
    progress = {
        topic.id: _progress(topic, status)
        for topic, status in zip(topics, stored)
        if status is not None
    }
    result = compute_topic_states(topics, progress, level_unlocked)
    assert [state.topic for state in result] == topics
    assert [state.status for state in result] == expected


@pytest.mark.parametrize("level_unlocked", [True, False])
def test_stars_preserved_without_affecting_unlocks(topics: list[Topic], level_unlocked: bool) -> None:
    progress = {
        topics[0].id: _progress(topics[0], "unlocked", 15),
        topics[2].id: _progress(topics[2], "locked", 7),
    }
    result = compute_topic_states(topics, progress, level_unlocked)
    assert [state.stars for state in result] == [15, 0, 7]
    assert [state.status for state in result] == (
        [UNLOCKED, LOCKED, LOCKED] if level_unlocked else [LOCKED, LOCKED, LOCKED]
    )


def test_shuffled_topics_sorted(topics: list[Topic]) -> None:
    result = compute_topic_states([topics[2], topics[0], topics[1]], {}, True)
    assert [state.topic.id for state in result] == [topic.id for topic in topics]
    assert [state.status for state in result] == [UNLOCKED, LOCKED, LOCKED]


def test_equal_order_indexes_use_uuid_order(topics: list[Topic]) -> None:
    for topic in topics:
        topic.order_index = 1
    progress = {topics[0].id: _progress(topics[0], "completed")}
    result = compute_topic_states(list(reversed(topics)), progress, True)
    assert [state.topic.id for state in result] == [topic.id for topic in topics]
    assert [state.status for state in result] == [COMPLETED, UNLOCKED, LOCKED]


@pytest.mark.parametrize("level_unlocked", [True, False])
def test_empty_topics(level_unlocked: bool) -> None:
    assert compute_topic_states([], {}, level_unlocked) == []


def test_inputs_are_not_mutated(topics: list[Topic]) -> None:
    shuffled = list(reversed(topics))
    progress = {topics[0].id: _progress(topics[0], "completed", 12)}
    original_order = shuffled.copy()
    original_progress = progress.copy()
    topic_attributes = [vars(topic).copy() for topic in shuffled]
    progress_attributes = vars(progress[topics[0].id]).copy()
    compute_topic_states(shuffled, progress, True)
    compute_topic_states(shuffled, progress, False)
    assert shuffled == original_order
    assert progress == original_progress
    assert [vars(topic) for topic in shuffled] == topic_attributes
    assert vars(progress[topics[0].id]) == progress_attributes


@pytest.mark.parametrize("field_name", ["topic", "status", "stars"])
def test_topic_state_is_frozen(topics: list[Topic], field_name: str) -> None:
    state = TopicState(topics[0], UNLOCKED, 0)
    with pytest.raises(FrozenInstanceError):
        setattr(state, field_name, getattr(state, field_name))


@dataclass
class ServiceSetup:
    """Model instances and repository doubles, with no engine or connection."""

    db: MagicMock
    levels: list[Level]
    user: User
    topics: list[Topic]
    level_repo: MagicMock
    user_repo: MagicMock
    topic_repo: MagicMock
    level_check: MagicMock
    snapshot: MagicMock
    provider: MagicMock


@pytest.fixture
def service_setup(monkeypatch: pytest.MonkeyPatch, topics: list[Topic]) -> ServiceSetup:
    db = MagicMock(spec=Session)
    levels = [
        Level(id=uuid.UUID(int=100 + index), name=f"Level {index}", order_index=index)
        for index in range(1, 4)
    ]
    user = stored_user(id=USER_ID, selected_level_id=levels[2].id)
    level_repo = MagicMock(spec=LevelRepository)
    level_repo.get_by_id.return_value = levels[1]
    level_repo.get_all.return_value = levels
    user_repo = MagicMock(spec=UserRepository)
    user_repo.get_by_id.return_value = user
    topic_repo = MagicMock(spec=TopicRepository)
    topic_repo.get_by_id.return_value = topics[1]
    topic_repo.get_by_level_id.return_value = topics
    topic_repo.round_totals.return_value = {}
    topic_repo.get_progress_by_topic_ids.return_value = {}
    snapshot = MagicMock(spec=UserLevelProgress)
    snapshot.statuses = {level.id: LOCKED for level in levels}
    level_check = MagicMock(return_value=False)
    snapshot.is_unlocked = level_check
    provider = MagicMock(return_value=snapshot)
    for name, repo in (
        ("UserRepository", user_repo),
        ("TopicRepository", topic_repo),
    ):
        monkeypatch.setattr(topic_service, name, MagicMock(return_value=repo))
    monkeypatch.setattr(topic_service, "get_user_level_progress", provider)
    return ServiceSetup(db, levels, user, topics, level_repo, user_repo, topic_repo, level_check, snapshot, provider)


def test_missing_level_returns_not_found(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.snapshot.statuses = {}
    with pytest.raises(AppError) as exc:
        topic_service.get_topic_states_for_level(
            setup.db, USER_ID, LEVEL_ID
        )
    assert (exc.value.status_code, exc.value.type, exc.value.detail) == (
        404, "not-found", "Level not found"
    )
    setup.topic_repo.get_by_level_id.assert_not_called()
    setup.provider.assert_called_once_with(setup.db, setup.user)


def test_missing_topic_returns_not_found(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.topic_repo.get_by_id.return_value = None
    with pytest.raises(AppError) as exc:
        topic_service.get_topic_state(
            setup.db, USER_ID, setup.topics[1].id,
            )
    assert (exc.value.status_code, exc.value.type, exc.value.detail) == (
        404, "not-found", "Topic not found"
    )
    setup.topic_repo.get_by_id.assert_called_once_with(setup.topics[1].id)
    setup.provider.assert_not_called()


def test_missing_user_returns_not_found(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.user_repo.get_by_id.return_value = None
    with pytest.raises(AppError) as exc:
        topic_service.get_topic_states_for_level(
            setup.db, USER_ID, LEVEL_ID
        )
    assert (exc.value.status_code, exc.value.type) == (404, "not-found")
    setup.level_check.assert_not_called()


@pytest.mark.parametrize("previous_completed", [True, False])
def test_single_topic_uses_preceding_effective_state(
    service_setup: ServiceSetup, previous_completed: bool
) -> None:
    setup = service_setup
    setup.topic_repo.get_progress_by_topic_ids.return_value = {
        setup.topics[0].id: _progress(
            setup.topics[0], "completed" if previous_completed else "unlocked"
        ),
        setup.topics[1].id: _progress(setup.topics[1], "unlocked"),
    }
    setup.level_check.return_value = True
    result = topic_service.get_topic_state(
        setup.db, USER_ID, setup.topics[1].id,
    )
    assert result.topic is setup.topics[1]
    assert result.status == (UNLOCKED if previous_completed else LOCKED)
    setup.topic_repo.get_by_level_id.assert_called_once_with(LEVEL_ID)
    setup.topic_repo.get_progress_by_topic_ids.assert_called_once_with(
        USER_ID, [topic.id for topic in setup.topics]
    )
    setup.level_check.assert_called_once_with(LEVEL_ID)
    setup.provider.assert_called_once_with(setup.db, setup.user)


def test_locked_level_returns_all_topics_and_stored_stars(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.topic_repo.get_progress_by_topic_ids.return_value = {
        topic.id: _progress(topic, "completed", 15) for topic in setup.topics
    }
    result = topic_service.get_topic_states_for_level(
        setup.db, USER_ID, LEVEL_ID
    )
    assert [state.topic for state in result] == setup.topics
    assert [state.status for state in result] == [LOCKED, LOCKED, LOCKED]
    assert [state.stars for state in result] == [15, 15, 15]


@pytest.mark.parametrize("status", [LOCKED, UNLOCKED, COMPLETED])
def test_provider_snapshot_controls_level_access(service_setup: ServiceSetup, status: ContentStatus) -> None:
    setup = service_setup
    setup.snapshot.statuses = {LEVEL_ID: status}
    setup.level_check.return_value = status != LOCKED
    result = topic_service.get_topic_states_for_level(setup.db, USER_ID, LEVEL_ID)
    assert result[0].status == (LOCKED if status == LOCKED else UNLOCKED)
    setup.provider.assert_called_once_with(setup.db, setup.user)
    setup.level_check.assert_called_once_with(LEVEL_ID)


@pytest.mark.parametrize("level_unlocked", [True, False])
def test_service_respects_level_provider_result(
    service_setup: ServiceSetup, level_unlocked: bool
) -> None:
    setup = service_setup
    setup.level_check.return_value = level_unlocked
    result = topic_service.get_topic_states_for_level(
        setup.db, USER_ID, LEVEL_ID
    )
    assert result[0].status == (UNLOCKED if level_unlocked else LOCKED)


def test_user_id_and_topic_ids_passed_in_one_batch(service_setup: ServiceSetup) -> None:
    setup = service_setup
    other_user_id = uuid.UUID(int=202)
    topic_service.get_topic_states_for_level(
        setup.db, other_user_id, LEVEL_ID
    )
    setup.user_repo.get_by_id.assert_called_once_with(other_user_id)
    setup.provider.assert_called_once_with(setup.db, setup.user)
    setup.topic_repo.get_progress_by_topic_ids.assert_called_once_with(
        other_user_id, [topic.id for topic in setup.topics]
    )
    setup.db.add.assert_not_called()
    setup.db.flush.assert_not_called()
    setup.db.commit.assert_not_called()


def test_no_topics_skips_progress_retrieval(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.topic_repo.get_by_level_id.return_value = []
    result = topic_service.get_topic_states_for_level(
        setup.db, USER_ID, LEVEL_ID
    )
    assert result == []
    setup.topic_repo.get_progress_by_topic_ids.assert_not_called()


def test_service_sorts_repository_results(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.level_check.return_value = True
    setup.topic_repo.get_by_level_id.return_value = list(reversed(setup.topics))
    setup.topic_repo.get_progress_by_topic_ids.return_value = {
        setup.topics[0].id: _progress(setup.topics[0], "completed")
    }
    result = topic_service.get_topic_states_for_level(
        setup.db, USER_ID, LEVEL_ID
    )
    assert [state.topic for state in result] == setup.topics
    assert [state.status for state in result] == [COMPLETED, UNLOCKED, LOCKED]


def test_single_topic_missing_from_level_does_not_return_none(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.topic_repo.get_by_level_id.return_value = [setup.topics[0]]
    with pytest.raises(AppError) as exc:
        topic_service.get_topic_state(
            setup.db, USER_ID, setup.topics[1].id,
            )
    assert (exc.value.status_code, exc.value.type) == (404, "not-found")


def test_repository_errors_are_not_swallowed(service_setup: ServiceSetup) -> None:
    setup = service_setup
    setup.topic_repo.get_progress_by_topic_ids.side_effect = RuntimeError("Query failed")
    with pytest.raises(RuntimeError, match="Query failed"):
        topic_service.get_topic_states_for_level(
            setup.db, USER_ID, LEVEL_ID
        )


@pytest.mark.parametrize("name", ["get_topic_states_for_level", "get_topic_state"])
def test_service_no_longer_requires_external_level_sets(name: str) -> None:
    parameters = signature(getattr(topic_service, name)).parameters
    positional = [key for key, value in parameters.items() if value.kind == value.POSITIONAL_OR_KEYWORD]
    assert positional == ["db", "user_id", "level_id" if name.endswith("for_level") else "topic_id"]
    assert "completed_level_ids" not in parameters and "progress_level_ids" not in parameters
    assert list(parameters) == positional + ["snapshot"]
    assert parameters["snapshot"].kind == parameters["snapshot"].KEYWORD_ONLY
    assert parameters["snapshot"].default is None


@pytest.fixture
def session() -> MagicMock:
    return MagicMock(spec=Session)


def test_repository_empty_progress_ids_runs_no_query(session: MagicMock) -> None:
    assert TopicRepository(session).get_progress_by_topic_ids(USER_ID, []) == {}
    session.scalars.assert_not_called()
    session.execute.assert_not_called()


def test_repository_batch_query_filters_user_and_topic_ids(
    session: MagicMock, topics: list[Topic]
) -> None:
    progress = [_progress(topics[0], "completed", 12), _progress(topics[1], "unlocked", 3)]
    session.scalars.return_value.all.return_value = progress
    ids = [topic.id for topic in topics]
    result = TopicRepository(session).get_progress_by_topic_ids(USER_ID, ids)
    assert result == {row.topic_id: row for row in progress}
    session.scalars.assert_called_once()
    stmt = session.scalars.call_args.args[0]
    assert isinstance(stmt, Select)
    expected = select(UserTopicProgress).where(
        UserTopicProgress.user_id == USER_ID, UserTopicProgress.topic_id.in_(ids)
    )
    assert stmt.compare(expected)
    compiled = stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"render_postcompile": True})
    assert "user_topic_progress.user_id =" in str(compiled)
    assert "user_topic_progress.topic_id IN" in str(compiled)
    assert set(compiled.params.values()) == {USER_ID, *ids}
    session.execute.assert_not_called()
    session.add.assert_not_called()
    session.flush.assert_not_called()
    session.commit.assert_not_called()


@pytest.mark.parametrize("found", [True, False])
def test_repository_get_by_id(session: MagicMock, topics: list[Topic], found: bool) -> None:
    expected = topics[0] if found else None
    session.scalars.return_value.one_or_none.return_value = expected
    assert TopicRepository(session).get_by_id(topics[0].id) is expected
    session.scalars.assert_called_once()
    stmt = session.scalars.call_args.args[0]
    assert stmt.compare(select(Topic).where(Topic.id == topics[0].id))


@pytest.mark.parametrize("empty", [True, False])
def test_repository_get_by_level_filters_and_orders(
    session: MagicMock, topics: list[Topic], empty: bool
) -> None:
    expected = [] if empty else topics
    session.scalars.return_value.all.return_value = expected
    assert TopicRepository(session).get_by_level_id(LEVEL_ID) == expected
    session.scalars.assert_called_once()
    stmt = session.scalars.call_args.args[0]
    assert stmt.compare(
        select(Topic).where(Topic.level_id == LEVEL_ID)
        .order_by(Topic.order_index.asc(), Topic.id.asc())
    )
    assert "ORDER BY topics.order_index ASC, topics.id ASC" in str(stmt)
