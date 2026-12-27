"""Settings HTTP/commit/concurrency acceptance on guarded scratch PostgreSQL."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from queue import Queue
from threading import Barrier, Event, Lock
from time import monotonic
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from app.api import notifications
from app.core.errors import register_handlers
from app.core.jwt import create_access_token
from app.database.base import Base
from app.database.session import get_db
from app.models import (
    DeviceToken,
    Level,
    NotificationSettings,
    Topic,
    User,
    UserTopicProgress,
)
from app.repositories.notification_settings_repository import (
    NotificationSettingsRepository,
)
from app.schemas.notification import NotificationSettingsDto
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session
from tests import test_db_level_progress as guarded
from tests.conftest import assert_envelope, assert_error
from tests.test_notification_settings import VALID

scratch_engine = guarded.scratch_engine
PATH = "/api/v1/notifications/settings"
DEFAULT = {"dailyReminderEnabled": True, "reminderTime": "20:00", "reviewReminderEnabled": True}
OTHER = {"dailyReminderEnabled": True, "reminderTime": "23:59", "reviewReminderEnabled": False}


@contextmanager
def api_client(engine, session_type=Session):
    app = FastAPI()
    register_handlers(app)
    app.include_router(notifications.router, prefix="/api/v1")

    def sessions():
        # Separate real session/connection per request; auth dependency is real.
        with session_type(engine) as session:
            yield session

    app.dependency_overrides[get_db] = sessions
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def client(scratch_engine):
    with api_client(scratch_engine) as client:
        yield client


@pytest.fixture
def users(scratch_engine):
    prefix = "s10_be03_" + uuid4().hex[:16]
    with Session(scratch_engine) as db, db.begin():
        users = [User(username=f"{prefix}_{n}", email=f"{prefix}_{n}@example.test", password_hash="test-only",
                      current_streak=4, last_learning_date=date(2026, 1, 2)) for n in range(2)]
        db.add_all(users)
        db.flush()
        ids = tuple(user.id for user in users)
        db.add(DeviceToken(user_id=ids[0], fcm_token="synthetic-" + uuid4().hex))
    return ids


def headers(user_id):
    return {"Authorization": "Bearer " + create_access_token(user_id), "X-Request-Id": "s10-be03-test"}


def success(response):
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "s10-be03-test"
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert_envelope(body)
    assert set(body["data"]) == set(DEFAULT)
    return body["data"]


def error(response, status, type_):
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["X-Request-Id"] == response.json()["error"]["traceId"]
    assert_error(response.json(), type_)
    return response.json()["error"]


def stored(engine, user_id):
    # Independent observer, never the request's identity map/transaction.
    with Session(engine) as observer:
        row = observer.get(NotificationSettings, user_id)
        return None if row is None else NotificationSettingsDto.model_validate(row).model_dump(by_alias=True)


@contextmanager
def capture_sql(engine):
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.strip())

    event.listen(engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", capture)


def settings_count(engine, user_id):
    with Session(engine) as observer:
        return observer.scalar(select(func.count()).select_from(NotificationSettings).where(NotificationSettings.user_id == user_id))


def test_get_default_and_repeated_read_never_create_settings(client, scratch_engine, users):
    assert stored(scratch_engine, users[0]) is None
    with capture_sql(scratch_engine) as sql:
        for _ in range(2):
            assert success(client.get(PATH, headers=headers(users[0]))) == DEFAULT
    assert all(statement.upper().startswith("SELECT") for statement in sql)
    assert stored(scratch_engine, users[0]) is None
    # API fallback agrees with actual ORM/server defaults, not pre-flush attributes.
    with Session(scratch_engine) as db, db.begin():
        db.add(NotificationSettings(user_id=users[1]))
    assert stored(scratch_engine, users[1]) == DEFAULT


def test_put_replaces_all_fields_commits_and_is_idempotent(client, scratch_engine, users):
    a, b = users
    assert success(client.put(PATH, headers=headers(b), json=DEFAULT)) == DEFAULT
    for payload in (VALID, OTHER, {"dailyReminderEnabled": False, "reminderTime": "00:00", "reviewReminderEnabled": False}):
        for _ in range(2):
            assert success(client.put(PATH, headers=headers(a), json=payload)) == payload
            assert stored(scratch_engine, a) == payload
            assert success(client.get(PATH, headers=headers(a))) == payload
            assert settings_count(scratch_engine, a) == 1
        assert stored(scratch_engine, b) == DEFAULT


@pytest.mark.parametrize("clock", ["00:00", "07:30", "20:00", "23:59"])
def test_valid_clock_round_trips_without_utc_or_date_conversion(client, scratch_engine, users, clock):
    payload = VALID | {"reminderTime": clock}
    assert success(client.put(PATH, headers=headers(users[0]), json=payload)) == payload
    assert stored(scratch_engine, users[0]) == payload


INVALID_INPUTS = [
    ({key: value for key, value in VALID.items() if key != field}, field, "REQUIRED") for field in VALID
] + [({}, "dailyReminderEnabled", "REQUIRED"), (None, "body", "REQUIRED")]
INVALID_INPUTS += [(VALID | {field: None}, field, "INVALID_FORMAT") for field in VALID]
INVALID_INPUTS += [(VALID | {field: value}, field, "INVALID_FORMAT")
                  for field in ("dailyReminderEnabled", "reviewReminderEnabled") for value in ("true", "false", 0, 1, [], {})]
INVALID_INPUTS += [(VALID | {"reminderTime": clock}, "reminderTime", None) for clock in (
    "7:30", "24:00", "12:60", "20:00:00", "20:00Z", "20:00+07:00", " 7:30", "07:30 ", "", "20:00\n", "２０:００", 730, True,
)]


@pytest.mark.parametrize("payload,field,code", INVALID_INPUTS)
@pytest.mark.parametrize("existing", [False, True])
def test_validation_is_before_db_and_preserves_rows(client, scratch_engine, users, payload, field, code, existing):
    uid = users[0]
    if existing:
        assert success(client.put(PATH, headers=headers(uid), json=OTHER)) == OTHER
    before = stored(scratch_engine, uid)
    with capture_sql(scratch_engine) as sql:
        if payload is None:
            response = client.put(PATH, headers=headers(uid) | {"Content-Type": "application/json"}, content="null")
        else:
            response = client.put(PATH, headers=headers(uid), json=payload)
    detail = error(response, 422, "validation-error")
    assert any(item["field"] == field for item in detail["errors"])
    if code:
        assert any(item["field"] == field and item["code"] == code for item in detail["errors"])
    assert all(statement.upper().startswith("SELECT") for statement in sql)
    assert stored(scratch_engine, uid) == before


def test_alias_and_ignored_owner_cannot_target_another_user(client, scratch_engine, users):
    a, b = users
    payload = {"daily_reminder_enabled": False, "reminder_time": "07:30", "review_reminder_enabled": True,
               "userId": str(b), "user_id": str(b), "lastSent": "ignored"}
    assert success(client.put(PATH, headers=headers(a), json=payload)) == VALID
    assert stored(scratch_engine, a) == VALID and stored(scratch_engine, b) is None
    assert success(client.get(PATH, headers=headers(a), params={"userId": str(b)})) == VALID


@pytest.mark.parametrize("method", ["GET", "PUT"])
@pytest.mark.parametrize("auth", ["missing", "invalid", "expired"])
def test_real_auth_dependency_rejects_bad_sessions(client, scratch_engine, users, method, auth):
    request_headers = {"X-Request-Id": "s10-be03-auth"}
    if auth == "invalid":
        request_headers["Authorization"] = "Bearer synthetic-invalid"
    elif auth == "expired":
        request_headers["Authorization"] = "Bearer " + create_access_token(users[0], expires_delta=timedelta(seconds=-1))
    response = client.request(method, PATH, headers=request_headers, **({"json": VALID} if method == "PUT" else {}))
    error(response, 401, "unauthorized")
    assert stored(scratch_engine, users[0]) is None


def test_settings_requests_preserve_streak_progress_and_device_tokens(client, scratch_engine, users):
    with Session(scratch_engine) as db, db.begin():
        level = Level(name="Notification isolation", order_index=1)
        db.add(level); db.flush()
        topic = Topic(level_id=level.id, name="Notification isolation", order_index=1)
        db.add(topic); db.flush()
        db.add(UserTopicProgress(user_id=users[0], topic_id=topic.id, status="unlocked", stars=4))

    def protected():
        with scratch_engine.connect() as conn:
            return {name: sorted(json.dumps(dict(row), sort_keys=True, default=str)
                                 for row in conn.execute(select(table)).mappings())
                    for name, table in Base.metadata.tables.items() if name != "notification_settings"}

    before = protected()
    with capture_sql(scratch_engine) as sql:
        success(client.get(PATH, headers=headers(users[0])))
        success(client.put(PATH, headers=headers(users[0]), json=VALID))
        success(client.get(PATH, headers=headers(users[0])))
    writes = [statement for statement in sql if not statement.upper().startswith("SELECT")]
    assert len(writes) == 1 and writes[0].startswith("INSERT INTO notification_settings")
    assert "ON CONFLICT (user_id) DO UPDATE" in writes[0] and "RETURNING" in writes[0]
    assert protected() == before


@pytest.mark.parametrize("phase", ["before_write", "after_write", "commit", "mapping"])
@pytest.mark.parametrize("existing", [False, True])
def test_persistence_failure_rolls_back_complete_replacement(scratch_engine, users, monkeypatch, phase, existing):
    if existing:
        with api_client(scratch_engine) as client:
            success(client.put(PATH, headers=headers(users[0]), json=OTHER))
    before = stored(scratch_engine, users[0])
    original = NotificationSettingsRepository.replace

    def injected(self, user_id, **values):
        if phase == "before_write":
            # Leave the PostgreSQL transaction failed; service must rollback it.
            self.db.execute(text("SELECT 1 / 0"))
        result = original(self, user_id, **values)
        if phase == "after_write":
            self.db.execute(text("SELECT 1 / 0"))
        if phase == "mapping":
            return dict(result) | {"reminder_time": "invalid"}
        return result

    class FailingCommit(Session):
        rolled_back = 0

        def commit(self):
            if phase == "commit":
                raise RuntimeError("Synthetic pre-commit failure")
            return super().commit()

        def rollback(self):
            type(self).rolled_back += 1
            return super().rollback()

    monkeypatch.setattr(NotificationSettingsRepository, "replace", injected)
    with api_client(scratch_engine, FailingCommit) as client:
        response = client.put(PATH, headers=headers(users[0]), json=VALID)
    detail = error(response, 500, "internal-error")
    assert detail["errors"] is None and "Synthetic" not in detail["detail"]
    assert FailingCommit.rolled_back == 1
    assert stored(scratch_engine, users[0]) == before


@pytest.mark.parametrize("existing", [False, True])
def test_concurrent_puts_have_real_lock_wait_and_own_returned_payload(scratch_engine, users, monkeypatch, existing):
    uid = users[0]
    if existing:
        with api_client(scratch_engine) as client:
            success(client.put(PATH, headers=headers(uid), json=DEFAULT))
    gate, release_first, second_committed = Barrier(2), Event(), Event()
    entrants, first_write = Queue(), Queue()
    guard = Lock()
    first_pid = []
    original = NotificationSettingsRepository.replace

    def synchronized(self, user_id, **values):
        pid = self.db.scalar(text("SELECT pg_backend_pid()"))
        self.db.info["settings_pid"] = pid
        entrants.put(pid)
        gate.wait(timeout=15)
        result = original(self, user_id, **values)
        with guard:
            first = not first_pid
            if first:
                first_pid.append(pid)
                first_write.put(pid)
        if first:
            assert release_first.wait(timeout=15)
        return result

    class DelayedResponse(Session):
        def commit(self):
            super().commit()
            if self.info["settings_pid"] == first_pid[0]:
                # First response is deliberately delayed until the other write
                # commits. A post-commit reread would return the wrong payload.
                assert second_committed.wait(timeout=15)
            else:
                second_committed.set()

    monkeypatch.setattr(NotificationSettingsRepository, "replace", synchronized)

    def request(payload):
        with api_client(scratch_engine, DelayedResponse) as client:
            return success(client.put(PATH, headers=headers(uid), json=payload))

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, payload) for payload in (VALID, OTHER)]
        try:
            pids = {entrants.get(timeout=15), entrants.get(timeout=15)}
            assert len(pids) == 2  # Separate PostgreSQL connections.
            writer = first_write.get(timeout=15)
            waiting = next(pid for pid in pids if pid != writer)
            with scratch_engine.connect() as observer:
                deadline = monotonic() + 4
                while True:
                    observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                    row = observer.execute(text("SELECT wait_event_type, pg_blocking_pids(pid) AS blockers "
                                                "FROM pg_stat_activity WHERE pid=:pid"), {"pid": waiting}).one()
                    if row.wait_event_type == "Lock" and writer in row.blockers:
                        break
                    assert monotonic() < deadline, "No actual PostgreSQL writer lock wait was observed"
        finally:
            release_first.set()
        results = [future.result(timeout=20) for future in futures]
    assert results == [VALID, OTHER]
    assert second_committed.is_set()
    assert settings_count(scratch_engine, uid) == 1
    assert stored(scratch_engine, uid) in (VALID, OTHER)
