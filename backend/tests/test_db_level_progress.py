"""D22 provider/consumer regression on migrated PostgreSQL, never the application DB.

Run from backend with ELA_RUN_DB_TESTS=1. The existing db_guard validates the
scratch database; only this module's random schema is migrated and removed.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("PostgreSQL tests disabled (set ELA_RUN_DB_TESTS=1)", allow_module_level=True)

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from alembic import command
from app.api import levels, profile
from app.core.errors import register_handlers
from app.core.jwt import create_access_token
from app.database.session import get_db
from app.models import (
    Activity,
    Lesson,
    Level,
    Topic,
    User,
    UserRoundProgress,
    UserTopicProgress,
    UserVocabularyProgress,
    Vocabulary,
)
from app.models.progress import VOCABULARY_STATUS_VALUES
from app.schemas.profile import ProfileUpdateRequest
from app.services import home_service, level_service, profile_service, topic_service
from app.services.level_progress_provider import get_user_level_progress
from tests import db_guard
from tests.conftest import assert_envelope, assert_error
from tests.test_migration_vocabulary_progress import migration_config


@pytest.fixture(scope="module")
def scratch_engine() -> Iterator[Engine]:
    real = db_guard.real_url()
    target = db_guard.scratch_url(real)
    db_guard.assert_scratch(target, real.database)
    db_guard.apply_safe_timeouts()
    schema = f"d22_{uuid.uuid4().hex}"
    admin = create_engine(target, poolclass=NullPool)
    isolated = target.update_query_dict({"options": f"-csearch_path={schema} -ctimezone=UTC"})
    engine = create_engine(isolated, poolclass=NullPool)
    created = False
    try:
        try:
            with admin.begin() as conn:
                assert conn.scalar(text("SELECT current_database()")) == target.database
                db_guard.assert_primary(conn)
                conn.execute(CreateSchema(schema))
                created = True
        except SQLAlchemyError as exc:
            pytest.fail("Scratch PostgreSQL unavailable: " + db_guard.scrub(str(exc), target), pytrace=False)
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT current_schema()")) == schema
            version = conn.scalar(text("SHOW server_version"))
            print(f"D22 PostgreSQL {version}; isolated schema; migrated head")
        # Restore settings before requests; the test dependency supplies the isolated Session.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(db_guard.settings, "DATABASE_URL", isolated.render_as_string(hide_password=False))
            cfg = migration_config()
            command.upgrade(cfg, "head")
        yield engine
    finally:
        engine.dispose()
        if created:
            with admin.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


@pytest.fixture
def db(scratch_engine: Engine) -> Iterator[Session]:
    with scratch_engine.connect() as conn:
        outer = conn.begin()
        try:
            with Session(conn, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                yield session
        finally:
            outer.rollback()


@dataclass
class Content:
    levels: list[Level]
    topics: list[list[Topic]]
    rounds: dict[uuid.UUID, list[Activity]]
    words: dict[uuid.UUID, list[Vocabulary]]
    a: User
    b: User

    def progress(self, db: Session, source: str, user: User, level: int, **values) -> None:
        topic = self.topics[level - 1][0]
        if source == "topic":
            db.add(UserTopicProgress(user_id=user.id, topic_id=topic.id, status="locked", **values))
        elif source == "round":
            db.add(UserRoundProgress(user_id=user.id, round_id=self.rounds[topic.id][0].id, **values))
        elif source == "vocabulary":
            db.add(UserVocabularyProgress(user_id=user.id, vocabulary_id=self.words[topic.id][0].id, **values))
        else:
            raise AssertionError(source)
        db.flush()


def add_topic(db: Session, level: Level, order: int, *, size: int = 1):
    topic = Topic(id=uuid.uuid4(), level_id=level.id, name=f"Topic {order}", order_index=order)
    db.add(topic)
    db.flush()
    lesson = Lesson(id=uuid.uuid4(), topic_id=topic.id, title="Lesson", order_index=1)
    db.add(lesson)
    db.flush()
    rounds = [Activity(id=uuid.uuid4(), lesson_id=lesson.id, round_number=n, round_type=kind, title=kind)
              for n, kind in enumerate(("learn", "recognition", "matching", "application", "review")[:size], 1)]
    words = [Vocabulary(id=uuid.uuid4(), topic_id=topic.id, level_id=level.id,
                        word=f"apple {n}", meaning="quả táo", part_of_speech="noun",
                        phonetic="/ˈæp.əl/", audio_url="media/audio/apple.v1.mp3") for n in range(size * 2)]
    db.add_all([*rounds, *words])
    db.flush()
    return topic, rounds, words


@pytest.fixture
def content(db: Session) -> Content:
    # Deliberately insert in reverse order to exercise deterministic Level ordering.
    ordered = [Level(id=uuid.uuid4(), name=f"Level {n}", order_index=n) for n in range(1, 4)]
    db.add_all(list(reversed(ordered)))
    db.flush()
    users = [User(id=uuid.uuid4(), username=f"d22_{n}", email=f"d22_{n}@example.test",
                  password_hash="test-only", selected_level_id=ordered[0].id) for n in range(2)]
    db.add_all(users)
    db.flush()
    topics, rounds, words = [], {}, {}
    for level in ordered:
        group = []
        for n in range(1, 4):
            topic, activities, vocabulary = add_topic(db, level, n)
            group.append(topic)
            rounds[topic.id], words[topic.id] = activities, vocabulary
        topics.append(group)
    return Content(ordered, topics, rounds, words, *users)


@contextmanager
def sql_log(db: Session) -> Iterator[list[str]]:
    """Measure actual SQL only inside the operation, excluding setup/savepoint control."""
    conn = db.connection()  # Establish transaction/savepoint before measurement.
    statements: list[str] = []

    def record(_conn, _cursor, statement, _parameters, _context, _many):
        statements.append(statement)

    event.listen(conn, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(conn, "before_cursor_execute", record)


def assert_snapshot(db: Session, c: Content, user: User, progress: set[int], states: list[str]):
    snapshot = get_user_level_progress(db, user)
    assert snapshot.progress_level_ids == {c.levels[n - 1].id for n in progress}
    assert [snapshot.status_of(level.id) for level in c.levels] == states
    return snapshot


def business_reads_after_auth(statements: list[str]) -> list[str]:
    """Keep the original batching budget, asserting the BE-10 fresh auth read separately."""
    normalized = [" ".join(sql.split()) for sql in statements]
    auth_reads = [index for index, sql in enumerate(normalized)
                  if sql.startswith("SELECT users.id,") and " FROM users WHERE users.id = " in sql]
    assert auth_reads == [0], "Exactly one fresh User read must precede business queries, even with a warm Session"
    assert "users.auth_version" in normalized[0]
    return statements[1:]


def test_no_progress_keeps_later_levels_locked(db, content):
    snapshot = assert_snapshot(db, content, content.a, set(), ["unlocked", "locked", "locked"])
    assert not snapshot.completed_level_ids


@pytest.mark.parametrize("source", ["topic", "round", "vocabulary"])
def test_each_source_independently_unlocks_level_three(db, content, source):
    content.progress(db, source, content.a, 3)
    snapshot = assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])
    assert not snapshot.completed_level_ids
    assert snapshot.stats_by_level_id[content.levels[2].id].stars == 0
    assert snapshot.stats_by_level_id[content.levels[2].id].topics_completed == 0
    # No other progress source is needed; reads do not create rows.
    for kind, model in (("topic", UserTopicProgress), ("round", UserRoundProgress),
                        ("vocabulary", UserVocabularyProgress)):
        assert db.scalar(select(func.count()).select_from(model)) == int(kind == source)


@pytest.mark.parametrize("status", VOCABULARY_STATUS_VALUES)
def test_all_vocabulary_states_are_existence_evidence(db, content, status):
    content.progress(db, "vocabulary", content.a, 3, status=status,
                     is_in_flashcard=status not in ("new", "skipped"))
    assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])


def test_locked_zero_attempt_round_is_evidence(db, content):
    content.progress(db, "round", content.a, 3, status="locked", attempts=0, stars=0)
    assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])


@pytest.mark.parametrize("source", ["topic", "round", "vocabulary"])
def test_each_source_isolated_between_users_and_levels(db, content, source):
    content.progress(db, source, content.b, 3)
    assert_snapshot(db, content, content.a, set(), ["unlocked", "locked", "locked"])
    assert_snapshot(db, content, content.b, {3}, ["unlocked", "locked", "unlocked"])
    content.progress(db, source, content.a, 2)
    assert_snapshot(db, content, content.a, {2}, ["unlocked", "unlocked", "locked"])
    assert_snapshot(db, content, content.b, {3}, ["unlocked", "locked", "unlocked"])


def test_three_sources_deduplicate_without_multiplying_aggregates(db, content):
    topic = content.topics[2][0]
    db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="completed", stars=11))
    for item in content.topics[2]:
        db.add_all([UserRoundProgress(user_id=content.a.id, round_id=r.id, status="completed", stars=3)
                    for r in content.rounds[item.id]])
        db.add_all([UserVocabularyProgress(user_id=content.a.id, vocabulary_id=w.id)
                    for w in content.words[item.id]])
    db.flush()
    snapshot = assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])
    stats = snapshot.stats_by_level_id[content.levels[2].id]
    # Three Topics each have one recorded 3-star Round. The cached 11 stars are superseded.
    assert (stats.stars, stats.topics_completed, stats.topics_total, stats.max_stars) == (9, 1, 3, 45)
    assert not snapshot.completed_level_ids
    dto = next(item for item in level_service.list_levels(db, content.a) if item.id == content.levels[2].id)
    assert (dto.stars, dto.topics_completed, dto.topics_total, dto.max_stars) == (9, 1, 3, 45)


def test_union_across_multiple_levels(db, content):
    for source, level in (("topic", 1), ("round", 2), ("vocabulary", 3)):
        content.progress(db, source, content.a, level)
    assert_snapshot(db, content, content.a, {1, 2, 3}, ["unlocked"] * 3)


@pytest.mark.parametrize("source", ["round", "vocabulary"])
def test_selection_changes_preserve_progress_without_unlocking_middle(db, content, source):
    content.a.selected_level_id = content.levels[2].id
    content.progress(db, source, content.a, 3)
    assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])
    content.a.selected_level_id = content.levels[0].id
    db.flush()
    assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])


def test_completion_precedence_and_previous_level_unlock(db, content):
    for topic in content.topics[1]:
        db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="completed", stars=10))
    content.progress(db, "round", content.a, 2)
    content.progress(db, "vocabulary", content.a, 2)
    snapshot = assert_snapshot(db, content, content.a, {2}, ["unlocked", "completed", "unlocked"])
    assert snapshot.completed_level_ids == {content.levels[1].id}
    # The zero-star Round record supersedes one Topic's cache; two legacy Topics retain 10 each.
    assert snapshot.stats_by_level_id[content.levels[1].id].stars == 20


def test_no_selection_keeps_all_levels_available(db, content):
    content.a.selected_level_id = None
    db.flush()
    assert_snapshot(db, content, content.a, set(), ["unlocked"] * 3)


@pytest.mark.parametrize("source", ["round", "vocabulary"])
def test_topic_service_uses_d22_but_keeps_topic_order(db, content, source, monkeypatch):
    content.progress(db, source, content.a, 3)
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(topic_service, "get_user_level_progress", spy)
    states = topic_service.list_topics(db, content.a.id, content.levels[2].id)
    assert [s.status for s in states] == ["unlocked", "locked", "locked"]
    assert [s.stars for s in states] == [0, 0, 0]
    spy.assert_called_once()
    locked = topic_service.list_topics(db, content.a.id, content.levels[1].id)
    assert [s.status for s in locked] == ["locked"] * 3


@pytest.fixture
def client(db: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: "test-only-" + "d22" * 15)
    app = FastAPI()
    register_handlers(app)
    app.include_router(levels.router, prefix="/api/v1")
    app.include_router(profile.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as test_client:
        yield test_client


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.mark.parametrize("source", ["round", "vocabulary"])
def test_levels_api_real_provider_envelope_stats_order_and_isolation(db, content, client, source, monkeypatch):
    content.progress(db, source, content.a, 3)
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(level_service, "get_user_level_progress", spy)
    headers = auth(content.a)
    with sql_log(db) as queries:
        response = client.get("/api/v1/levels", headers=headers)
    assert response.status_code == 200
    assert_envelope(response.json())
    spy.assert_called_once()
    assert len(business_reads_after_auth(queries)) == 4  # Fresh User/av lookup is required even when warm.
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in queries)
    items = response.json()["data"]["items"]
    assert [item["id"] for item in items] == [str(level.id) for level in content.levels]
    assert [item["status"] for item in items] == ["unlocked", "locked", "unlocked"]
    for item in items:
        assert set(item) == {"id", "name", "description", "orderIndex", "status", "stars",
                             "maxStars", "topicsCompleted", "topicsTotal"}
        assert (item["stars"], item["topicsCompleted"], item["topicsTotal"], item["maxStars"]) == (0, 0, 3, 45)
    db.expunge(content.a)
    with sql_log(db) as cold_queries:
        cold_response = client.get("/api/v1/levels", headers=headers)
    assert cold_response.json() == response.json()
    assert len(business_reads_after_auth(cold_queries)) == 4
    assert len(cold_queries) == 5  # Four provider reads plus one fresh auth read.
    assert all(sql.lstrip().upper().startswith("SELECT") for sql in cold_queries)
    other = client.get("/api/v1/levels", headers=auth(content.b))
    assert other.status_code == 200
    assert [item["status"] for item in other.json()["data"]["items"]] == ["unlocked", "locked", "locked"]


@pytest.mark.parametrize("source", ["round", "vocabulary"])
def test_profile_reselects_d22_level_and_keeps_it_after_switch(db, content, client, source, monkeypatch):
    content.progress(db, source, content.a, 3)
    spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(profile_service, "get_user_level_progress", spy)
    headers = auth(content.a)
    for target in (content.levels[2], content.levels[0]):
        spy.reset_mock()
        response = client.put("/api/v1/profile", headers=headers, json={"selectedLevelId": str(target.id)})
        assert response.status_code == 200
        assert_envelope(response.json())
        assert response.json()["data"]["level"]["id"] == str(target.id)
        spy.assert_called_once()
    assert_snapshot(db, content, content.a, {3}, ["unlocked", "locked", "unlocked"])
    denied = client.put("/api/v1/profile", headers=headers,
                        json={"selectedLevelId": str(content.levels[1].id)})
    assert denied.status_code == 403
    assert_error(denied.json(), "level-locked")
    assert denied.json()["error"]["traceId"] == denied.headers["X-Request-Id"]
    assert content.a.selected_level_id == content.levels[0].id
    other = client.put("/api/v1/profile", headers=auth(content.b),
                       json={"selectedLevelId": str(content.levels[2].id)})
    assert other.status_code == 403
    assert_error(other.json(), "level-locked")


def test_first_profile_selection_still_allows_level_three(db, content):
    content.a.selected_level_id = None
    db.flush()
    profile_service.update_profile(db, content.a, ProfileUpdateRequest(selected_level_id=content.levels[2].id))
    assert_snapshot(db, content, content.a, set(), ["unlocked", "locked", "unlocked"])


def test_sql_count_constant_as_content_and_all_progress_sources_grow(db, content, monkeypatch):
    content.progress(db, "round", content.a, 3)
    home_spy = MagicMock(wraps=get_user_level_progress)
    topic_spy = MagicMock(wraps=get_user_level_progress)
    monkeypatch.setattr(home_service, "get_user_level_progress", home_spy)
    monkeypatch.setattr(topic_service, "get_user_level_progress", topic_spy)
    measurements = []
    for expanded in (False, True):
        if expanded:
            for n in range(4, 16):
                level = Level(id=uuid.uuid4(), name=f"Bulk {n}", order_index=n)
                db.add(level)
                db.flush()
                for order in range(1, 4):
                    topic, rounds, words = add_topic(db, level, order, size=5)
                    db.add(UserTopicProgress(user_id=content.a.id, topic_id=topic.id, status="unlocked", stars=7))
                    db.add_all([UserRoundProgress(user_id=content.a.id, round_id=r.id) for r in rounds])
                    db.add_all([UserVocabularyProgress(user_id=content.a.id, vocabulary_id=w.id) for w in words])
            db.flush()
        with sql_log(db) as provider_queries:
            snapshot = get_user_level_progress(db, content.a)
        with sql_log(db) as level_queries:
            dtos = level_service.list_levels(db, content.a)
        with sql_log(db) as home_queries:
            result = home_service.get_home(db, content.a)
        assert result.current_topic is not None
        with sql_log(db) as topic_queries:
            topic_service.get_topic_states_for_level(db, content.a.id, content.levels[2].id, snapshot=snapshot)
        counts = tuple(map(len, (provider_queries, level_queries, home_queries, topic_queries)))
        assert counts == (4, 4, 10, 2)  # Home includes started EXISTS and one Vocabulary aggregate.
        assert all(sql.lstrip().upper().startswith("SELECT") for sql in
                   provider_queries + level_queries + home_queries + topic_queries)
        measurements.append(counts)
        assert len(dtos) == (15 if expanded else 3)
        assert len(snapshot.progress_level_ids) == (13 if expanded else 1)
        if expanded:
            assert sum(stats.stars for stats in snapshot.stats_by_level_id.values()) == 0
            assert sum(stats.topics_completed for stats in snapshot.stats_by_level_id.values()) == 0
    assert measurements == [(4, 4, 10, 2)] * 2
    assert home_spy.call_count == 2
    topic_spy.assert_not_called()  # Home and explicit-snapshot Topic both reuse their snapshot.
    print("D22 measured SQL: provider/levels/Home/Topic(snapshot)=4/4/10/2 at 3 and 15 Levels; "
          "+36 Topics, +180 Rounds, +360 Vocabulary progress rows")
