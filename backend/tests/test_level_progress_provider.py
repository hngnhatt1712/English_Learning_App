"""Offline tests for immutable Level snapshots and grouped user progress queries."""
import uuid
from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock

import pytest
from app.database.base import Base
from app.models.level import Level
from app.models.progress import UserTopicProgress
from app.models.topic import Topic
from app.models.user import User
from app.repositories.level_repository import LevelRepository
from app.repositories.topic_repository import LevelTopicProgress, TopicRepository
from app.schemas.enums import ContentStatus
from app.services.level_progress_provider import (
    build_level_progress,
    compute_level_statuses,
    get_user_level_progress,
)
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from tests.factories import stored_user


@pytest.fixture
def levels() -> list[Level]:
    return [Level(id=uuid.UUID(int=n), name=f"Level {n}", order_index=n) for n in range(1, 4)]


@pytest.mark.parametrize(
    ("selected", "completed", "progress", "expected"),
    [
        (None, [], [], ["unlocked", "unlocked", "unlocked"]),
        (1, [], [], ["unlocked", "locked", "locked"]),
        (1, [1], [1], ["completed", "unlocked", "locked"]),
        (1, [1, 2], [1, 2], ["completed", "completed", "unlocked"]),
        (3, [], [], ["unlocked", "locked", "unlocked"]),
        (1, [], [3], ["unlocked", "locked", "unlocked"]),
        (None, [2], [2], ["unlocked", "completed", "unlocked"]),
    ],
)
def test_pure_level_rules(
    levels: list[Level], selected: int | None, completed: list[int], progress: list[int],
    expected: list[str],
) -> None:
    result = compute_level_statuses(
        list(reversed(levels)), uuid.UUID(int=selected) if selected else None,
        {uuid.UUID(int=i) for i in completed}, {uuid.UUID(int=i) for i in progress},
    )
    assert list(result.values()) == expected


def test_statistics_completion_and_empty_levels(levels: list[Level]) -> None:
    a, b, c = levels
    result = build_level_progress(
        uuid.uuid4(), a.id, levels, {a.id: 2, b.id: 4},
        {a.id: LevelTopicProgress(2, 2, 23), b.id: LevelTopicProgress(1, 0, 7)},
    )
    assert result.status_of(a.id) == ContentStatus.COMPLETED
    assert result.is_unlocked(a.id)
    assert result.stats_by_level_id[a.id].max_stars == 30
    assert result.stats_by_level_id[a.id].stars == 23
    assert result.stats_by_level_id[a.id].topics_completed == 2
    assert result.stats_by_level_id[b.id].topics_total == 4
    assert result.stats_by_level_id[b.id].max_stars == 60
    assert result.stats_by_level_id[c.id].topics_total == 0
    assert result.stats_by_level_id[c.id].max_stars == 0
    assert c.id not in result.completed_level_ids
    assert not result.is_unlocked(c.id)
    assert not result.is_unlocked(uuid.uuid4())


def test_duplicate_order_indexes_and_first_level(levels: list[Level]) -> None:
    for level in levels:
        level.order_index = 7
    result = compute_level_statuses(list(reversed(levels)), levels[2].id)
    assert list(result) == [level.id for level in levels]
    assert list(result.values()) == ["unlocked", "locked", "unlocked"]


def test_snapshot_copies_and_protects_all_collections(levels: list[Level]) -> None:
    counts = {levels[0].id: 2}
    snapshot = build_level_progress(uuid.uuid4(), None, levels, counts, {})
    original_name = snapshot.levels[0].name
    levels[0].name = "Changed"
    counts.clear()
    assert snapshot.levels[0].name == original_name
    assert snapshot.stats_by_level_id[levels[0].id].topics_total == 2
    for value, attr in ((snapshot, "user_id"), (snapshot.levels[0], "name"),
                        (snapshot.stats_by_level_id[levels[0].id], "stars")):
        with pytest.raises(FrozenInstanceError):
            setattr(value, attr, None)
    for mapping in (snapshot.statuses, snapshot.stats_by_level_id):
        for mutation in ("__setitem__", "clear", "pop"):
            with pytest.raises(AttributeError):
                getattr(mapping, mutation)(levels[0].id, None)
    assert isinstance(snapshot.completed_level_ids, frozenset)
    assert isinstance(snapshot.progress_level_ids, frozenset)
    assert isinstance(snapshot.levels, tuple)


@pytest.mark.parametrize("level_count", [0, 3, 30])
def test_snapshot_uses_four_queries_independent_of_level_count(level_count: int) -> None:
    db = MagicMock(spec=Session)
    levels = [
        Level(id=uuid.UUID(int=i + 1), name=f"Level {i}", order_index=i + 1)
        for i in range(level_count)
    ]
    db.scalars.side_effect = [MagicMock(all=MagicMock(return_value=levels)), []]
    db.execute.side_effect = [[], []]
    user = stored_user()
    snapshot = get_user_level_progress(db, user)
    assert snapshot.user_id == user.id
    assert len(snapshot.levels) == level_count
    assert db.scalars.call_count == 2
    assert db.execute.call_count == 2
    progress_query = db.execute.call_args_list[1].args[0]
    assert "user_topic_progress.user_id =" in str(progress_query)
    assert user.id in progress_query.compile().params.values()
    assert "GROUP BY topics.level_id" in str(progress_query)
    content_query = db.scalars.call_args_list[1].args[0]
    sql = str(content_query)
    assert " UNION " in sql
    assert "user_round_progress.round_id = activities.id" in sql
    assert "activities.lesson_id = lessons.id" in sql
    assert "lessons.topic_id = topics.id" in sql
    assert "user_vocabulary_progress.vocabulary_id = vocabularies.id" in sql
    assert "user_round_progress.user_id =" in sql
    assert "user_vocabulary_progress.user_id =" in sql
    assert list(content_query.compile().params.values()) == [user.id, user.id]
    assert "questions" not in sql and "status" not in sql and "is_in_flashcard" not in sql
    db.flush.assert_not_called()
    db.commit.assert_not_called()


def test_aggregate_queries_preserve_ownership_and_zero_topic_levels() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        # Keep this aggregate-query fixture scoped to its own tables (no PostgreSQL JSONB).
        Base.metadata.create_all(
            engine, tables=[Base.metadata.tables[name] for name in (
                "levels", "users", "topics", "lessons", "activities", "user_topic_progress", "user_round_progress",
            )],
        )
        with Session(engine) as db:
            first = Level(id=uuid.uuid4(), name="First", order_index=1)
            empty = Level(id=uuid.uuid4(), name="Empty", order_index=2)
            user = User(id=uuid.uuid4(), username="one", email="one@example.com", password_hash="fake")
            other = User(id=uuid.uuid4(), username="two", email="two@example.com", password_hash="fake")
            topic = Topic(id=uuid.uuid4(), level_id=first.id, name="Topic", order_index=1)
            db.add_all([first, empty, user, other, topic])
            db.flush()
            db.add_all([
                UserTopicProgress(user_id=user.id, topic_id=topic.id, status="unlocked", stars=4),
                UserTopicProgress(user_id=other.id, topic_id=topic.id, status="completed", stars=15),
            ])
            db.flush()
            query_log: list[str] = []
            def record_query(_conn, _cursor, statement, _parameters, _context, _many):
                query_log.append(statement)
            event.listen(engine, "before_cursor_execute", record_query)
            def snapshot_for(owner: User):
                repo = TopicRepository(db)
                return build_level_progress(
                    owner.id, owner.selected_level_id, LevelRepository(db).get_all(),
                    repo.get_counts_by_level(), repo.get_progress_totals_by_level(owner.id),
                )
            snapshot = snapshot_for(user)
            assert len(query_log) == 3
            assert snapshot.stats_by_level_id[first.id].stars == 4
            assert snapshot.stats_by_level_id[first.id].topics_completed == 0
            assert snapshot.stats_by_level_id[empty.id].topics_total == 0
            assert snapshot.completed_level_ids == frozenset()
            assert snapshot.progress_level_ids == frozenset({first.id})
            assert snapshot_for(other).completed_level_ids == frozenset({first.id})
    finally:
        engine.dispose()


def test_null_aggregate_values_and_level_ordering() -> None:
    db = MagicMock(spec=Session)
    level_id = uuid.uuid4()
    db.execute.return_value = [(level_id, 0, None, None)]
    assert TopicRepository(db).get_progress_totals_by_level(uuid.uuid4())[level_id] == LevelTopicProgress(0, 0, 0)
    LevelRepository(db).get_all()
    assert "ORDER BY levels.order_index ASC, levels.id ASC" in str(db.scalars.call_args.args[0])


@pytest.mark.parametrize("selected", [None, 1, 3])
def test_content_evidence_merges_without_changing_topic_aggregates(levels, selected) -> None:
    result = build_level_progress(
        uuid.uuid4(), uuid.UUID(int=selected) if selected else None, levels,
        {level.id: 3 for level in levels}, {levels[2].id: LevelTopicProgress(1, 0, 7)},
        content_progress_level_ids={levels[1].id, levels[2].id},
    )
    assert result.progress_level_ids == {levels[1].id, levels[2].id}
    assert list(result.statuses.values()) == [ContentStatus.UNLOCKED] * 3
    assert result.completed_level_ids == frozenset()
    assert result.stats_by_level_id[levels[2].id].stars == 7
    assert result.stats_by_level_id[levels[2].id].topics_completed == 0
