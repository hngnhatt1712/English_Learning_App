"""Device registration HTTP/ownership/concurrency on run-owned scratch PostgreSQL."""
import json
import os
import random
import string
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from queue import Queue
from threading import Barrier, Event, Lock
from time import monotonic
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from app.api import auth, notifications
from app.core.errors import register_handlers
from app.core.jwt import create_access_token
from app.database.base import Base
from app.database.session import get_db
from app.models import (
    DeviceToken,
    Level,
    NotificationSettings,
    Question,
    QuizAnswer,
    QuizAttempt,
    Topic,
    User,
    UserTopicProgress,
)
from app.repositories.device_token_repository import DeviceTokenRepository
from app.services import device_token_service
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session
from tests import db_guard
from tests import test_db_level_progress as guarded
from tests.conftest import assert_error
from tests.test_db_notification_settings import capture_sql

scratch_engine = guarded.scratch_engine
PATH = "/api/v1/notifications/device-token"
FIXED = datetime(2030, 1, 2, 3, 4, tzinfo=timezone.utc)


@contextmanager
def api_client(engine, session_type=Session):
    app = FastAPI()
    register_handlers(app)
    app.include_router(notifications.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")

    def sessions():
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
    prefix = "s10_be04_" + uuid4().hex[:16]
    with Session(scratch_engine) as db, db.begin():
        rows = [User(username=f"{prefix}_{n}", email=f"{prefix}_{n}@example.test", password_hash="test-only",
                     current_streak=5, last_learning_date=date(2026, 1, 2)) for n in range(2)]
        db.add_all(rows)
        db.flush()
        return tuple(row.id for row in rows)


def headers(uid):
    return {"Authorization": "Bearer " + create_access_token(uid), "X-Request-Id": "s10-be04-test"}


def register(client, uid, token, **extra):
    response = client.post(PATH, headers=headers(uid), json={"fcmToken": token, "platform": "android"} | extra)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["X-Request-Id"] == "s10-be04-test"
    assert response.json() == {"status": True, "message": "OK", "data": None, "error": None}
    return response


def find_row(engine, token):
    with Session(engine) as observer:
        value = observer.execute(select(DeviceToken.__table__).where(DeviceToken.fcm_token == token)).mappings().one_or_none()
        return dict(value) if value is not None else None


def row(engine, token):
    value = find_row(engine, token)
    assert value is not None
    return value


def check_error(response, status, type_):
    assert response.status_code == status
    body = response.json()
    assert_error(body, type_)
    assert response.headers["X-Request-Id"] == body["error"]["traceId"]
    return body["error"]


def test_insert_refresh_transfer_preserve_identity_and_explicit_clock(client, scratch_engine, users, monkeypatch):
    token = "synthetic-" + uuid4().hex
    clock = {"now": FIXED}
    monkeypatch.setattr(device_token_service, "_utcnow", lambda: clock["now"])
    before = db_guard.database_clock(scratch_engine)  # created_at is a server default.
    register(client, users[0], token)
    after = db_guard.database_clock(scratch_engine)
    first = row(scratch_engine, token)
    assert first["user_id"] == users[0] and first["platform"] == "android"
    assert first["id"] is not None and before <= first["created_at"] <= after
    assert first["updated_at"] == FIXED
    for n, owner in enumerate((users[0], users[1]), 1):
        clock["now"] = FIXED + timedelta(minutes=n)
        register(client, owner, token)
        current = row(scratch_engine, token)
        assert current["id"] == first["id"] and current["created_at"] == first["created_at"]
        assert current["fcm_token"] == first["fcm_token"] and current["user_id"] == owner
        assert current["updated_at"] == clock["now"]
    with Session(scratch_engine) as observer:
        assert observer.scalar(select(func.count()).select_from(DeviceToken).where(DeviceToken.fcm_token == token)) == 1


def test_default_clock_is_aware_utc_and_unknown_owner_is_ignored(client, scratch_engine, users):
    token = "synthetic-" + uuid4().hex
    before = datetime.now(timezone.utc)
    register(client, users[0], token, userId=str(users[1]), user_id=str(users[1]))
    after = datetime.now(timezone.utc)
    current = row(scratch_engine, token)
    assert current["user_id"] == users[0]
    assert before <= current["updated_at"] <= after
    assert current["updated_at"].utcoffset() == timedelta(0)


def test_transfer_only_one_token_and_new_token_does_not_remove_old(client, scratch_engine, users):
    t1, t2, t3, t4 = ["synthetic-" + uuid4().hex for _ in range(4)]
    for owner, token in ((users[0], t1), (users[0], t2), (users[1], t3)):
        register(client, owner, token)
    keep = {token: row(scratch_engine, token) for token in (t2, t3)}
    register(client, users[1], t1)
    register(client, users[1], t4)
    assert row(scratch_engine, t1)["user_id"] == users[1]
    assert row(scratch_engine, t4)["user_id"] == users[1]
    assert {token: row(scratch_engine, token) for token in (t2, t3)} == keep


def test_opaque_tokens_case_and_spaces_are_distinct(client, scratch_engine, users):
    base = "synthetic-MiXeD-" + uuid4().hex
    tokens = (base, base.lower(), " " + base + " ")
    for token in tokens:
        register(client, users[0], token)
    rows = [row(scratch_engine, token) for token in tokens]
    assert [value["fcm_token"] for value in rows] == list(tokens)
    assert len({value["id"] for value in rows}) == 3


@pytest.mark.parametrize("size", [1, 4096])
def test_existing_source_length_boundaries(client, scratch_engine, users, size):
    token = "x" * size
    register(client, users[0], token)
    assert row(scratch_engine, token)["fcm_token"] == token


def test_long_noncompressible_token_matches_declared_storage_capacity(client, scratch_engine, users):
    token = "".join(random.Random(814).choices(string.ascii_letters + string.digits, k=4096))
    register(client, users[0], token)
    assert row(scratch_engine, token)["fcm_token"] == token


INVALID = [
    ({"platform": "android"}, "fcmToken", "REQUIRED"),
    ({"fcmToken": "synthetic"}, "platform", "REQUIRED"),
    ({}, "fcmToken", "REQUIRED"),
    (None, "body", "REQUIRED"),
]
INVALID += [({"fcmToken": value, "platform": "android"}, "fcmToken", None)
            for value in (None, "", " ", "\t\r\n", 1, True, [], {}, "x" * 4097)]
INVALID += [({"fcmToken": "synthetic-validation", "platform": value}, "platform", "INVALID_ENUM")
            for value in (None, "ios", "web", "Android", "", 1, {}, [])]


@pytest.mark.parametrize("payload,field,code", INVALID)
@pytest.mark.parametrize("existing", [False, True])
def test_invalid_request_is_422_without_write(client, scratch_engine, users, payload, field, code, existing):
    token = "synthetic-validation"
    if existing:
        register(client, users[0], token)
    before = find_row(scratch_engine, token)
    with capture_sql(scratch_engine) as sql:
        response = client.post(PATH, headers=headers(users[1]), json=payload) if payload is not None else client.post(
            PATH, headers=headers(users[1]) | {"Content-Type": "application/json"}, content="null")
    detail = check_error(response, 422, "validation-error")
    assert any(item["field"] == field for item in detail["errors"])
    if code:
        assert any(item["field"] == field and item["code"] == code for item in detail["errors"])
    assert all(statement.upper().startswith("SELECT") for statement in sql)
    assert find_row(scratch_engine, token) == before


@pytest.mark.parametrize("state", ["missing", "invalid", "expired"])
def test_auth_dependency_is_real_and_unauthorized_never_writes(client, scratch_engine, users, state):
    request_headers = {"X-Request-Id": "s10-be04-auth"}
    if state == "invalid":
        request_headers["Authorization"] = "Bearer synthetic-invalid"
    elif state == "expired":
        request_headers["Authorization"] = "Bearer " + create_access_token(users[0], expires_delta=timedelta(seconds=-1))
    token = "synthetic-" + uuid4().hex
    with capture_sql(scratch_engine) as sql:
        response = client.post(PATH, headers=request_headers, json={"fcmToken": token, "platform": "android"})
    check_error(response, 401, "unauthorized")
    assert find_row(scratch_engine, token) is None
    assert all(statement.upper().startswith("SELECT") for statement in sql)


def test_alias_no_raw_token_in_response_or_logs(client, scratch_engine, users, caplog):
    token = "synthetic-private-" + uuid4().hex
    response = client.post(PATH, headers=headers(users[0]), json={"fcm_token": token, "platform": "android", "extra": "ignored"})
    assert response.status_code == 200 and response.json()["data"] is None
    invalid = client.post(PATH, headers=headers(users[0]), json={"fcmToken": token, "platform": "ios"})
    check_error(invalid, 422, "validation-error")
    assert token not in response.text + invalid.text + caplog.text


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("phase", ["before_write", "after_write", "commit"])
def test_failures_roll_back_insert_or_owner_transfer(scratch_engine, users, monkeypatch, existing, phase):
    token = "synthetic-" + uuid4().hex
    if existing:
        with api_client(scratch_engine) as client:
            register(client, users[0], token)
    before = find_row(scratch_engine, token)
    original = DeviceTokenRepository.upsert

    def injected(self, *args, **kwargs):
        if phase == "before_write":
            self.db.execute(text("SELECT 1/0"))
        original(self, *args, **kwargs)
        if phase == "after_write":
            self.db.execute(text("SELECT 1/0"))

    class FailingCommit(Session):
        rolled_back = 0

        def commit(self):
            if phase == "commit":
                raise RuntimeError("Synthetic registration commit failure")
            super().commit()

        def rollback(self):
            type(self).rolled_back += 1
            super().rollback()

    monkeypatch.setattr(DeviceTokenRepository, "upsert", injected)
    with api_client(scratch_engine, FailingCommit) as client:
        response = client.post(PATH, headers=headers(users[1]), json={"fcmToken": token, "platform": "android"})
    check_error(response, 500, "internal-error")
    assert token not in response.text and FailingCommit.rolled_back == 1
    assert find_row(scratch_engine, token) == before


def test_registration_preserves_all_other_tables(client, scratch_engine, users):
    with Session(scratch_engine) as db, db.begin():
        level = Level(name="Device isolation", order_index=1)
        db.add(level); db.flush()
        topic = Topic(level_id=level.id, name="Device isolation", order_index=1)
        db.add(topic); db.flush()
        db.add_all([NotificationSettings(user_id=users[0], reminder_time="07:30"),
                    NotificationSettings(user_id=users[1], daily_reminder_enabled=False),
                    UserTopicProgress(user_id=users[0], topic_id=topic.id, status="unlocked", stars=4)])
        question = Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Existing",
                            payload={"options": [{"id": "a", "text": "one"}], "correctOptionId": "a"})
        attempt = QuizAttempt(user_id=users[0], kind="vocabulary_quiz", topic_id=topic.id, total_questions=1,
                              correct_count=1, score_percent=100, completed_at=FIXED,
                              answers=[QuizAnswer(question=question, is_correct=True, answer={"type": "multiple_choice", "optionId": "a"})])
        db.add(attempt)

    def protected():
        with scratch_engine.connect() as conn:
            return {name: sorted(json.dumps(dict(value), default=str, sort_keys=True) for value in conn.execute(select(table)).mappings())
                    for name, table in Base.metadata.tables.items() if name != "device_tokens"}

    before = protected()
    token = "synthetic-" + uuid4().hex
    with capture_sql(scratch_engine) as sql:
        register(client, users[0], token)
        register(client, users[0], token)
        register(client, users[1], token)
    writes = [statement for statement in sql if not statement.upper().startswith("SELECT")]
    assert len(writes) == 3 and all(statement.startswith("INSERT INTO device_tokens") for statement in writes)
    assert all("ON CONFLICT (device_token_fingerprint(fcm_token)) DO UPDATE" in statement for statement in writes)
    assert protected() == before
    with scratch_engine.connect() as conn:
        indexes = inspect(conn).get_indexes("device_tokens")
        assert any(index["unique"] and "device_token_fingerprint" in " ".join(index.get("expressions", [])) for index in indexes)


@pytest.mark.parametrize("case", ["same_user_first", "two_users_first", "two_users_existing"])
def test_same_token_race_uses_actual_database_serialization(scratch_engine, users, monkeypatch, case):
    token = "synthetic-" + uuid4().hex
    original_row = None
    if case == "two_users_existing":
        with api_client(scratch_engine) as client:
            register(client, users[0], token)
        original_row = row(scratch_engine, token)
    owners = (users[0], users[0] if case == "same_user_first" else users[1])
    gate, release = Barrier(2), Event()
    arrivals, writes = Queue(), Queue()
    first_guard, first_pid = Lock(), []
    original = DeviceTokenRepository.upsert

    def synchronized(self, user_id, fcm_token, platform, registered_at):
        pid = self.db.scalar(text("SELECT pg_backend_pid()"))
        arrivals.put((pid, user_id, registered_at))
        gate.wait(timeout=15)
        original(self, user_id, fcm_token, platform, registered_at)
        current = self.db.get(DeviceToken, self.db.scalar(select(DeviceToken.id).where(DeviceToken.fcm_token == fcm_token)))
        writes.put((pid, current.id, current.created_at))
        with first_guard:
            first = not first_pid
            if first:
                first_pid.append(pid)
        if first:
            assert release.wait(timeout=15)

    monkeypatch.setattr(DeviceTokenRepository, "upsert", synchronized)

    def request(owner):
        with api_client(scratch_engine) as client:
            register(client, owner, token)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request, owner) for owner in owners]
        try:
            entrants = [arrivals.get(timeout=15), arrivals.get(timeout=15)]
            assert len({value[0] for value in entrants}) == 2
            first = writes.get(timeout=15)
            waiting = next(value[0] for value in entrants if value[0] != first[0])
            with scratch_engine.connect() as observer:
                deadline = monotonic() + 4
                while True:
                    observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                    wait = observer.execute(text("SELECT wait_event_type,pg_blocking_pids(pid) AS blockers FROM pg_stat_activity WHERE pid=:pid"), {"pid": waiting}).one()
                    if wait.wait_event_type == "Lock" and first[0] in wait.blockers:
                        break
                    assert monotonic() < deadline, "No actual token writer lock wait"
        finally:
            release.set()
        for future in futures:
            future.result(timeout=20)
        last = writes.get(timeout=5)
    winner = next(value for value in entrants if value[0] == last[0])
    final = row(scratch_engine, token)
    assert final["user_id"] == winner[1] and final["updated_at"] == winner[2]
    assert first[1:] == last[1:] == (final["id"], final["created_at"])
    if original_row:
        assert final["id"] == original_row["id"] and final["created_at"] == original_row["created_at"]
    with Session(scratch_engine) as observer:
        assert observer.scalar(select(func.count()).select_from(DeviceToken).where(DeviceToken.fcm_token == token)) == 1


def test_distinct_tokens_can_write_concurrently_without_merging(scratch_engine, users, monkeypatch):
    gate = Barrier(2)
    pids = Queue()
    original = DeviceTokenRepository.upsert

    def synchronized(self, *args):
        pids.put(self.db.scalar(text("SELECT pg_backend_pid()")))
        gate.wait(timeout=15)
        original(self, *args)
        gate.wait(timeout=15)  # Both writes complete before either is committed.

    monkeypatch.setattr(DeviceTokenRepository, "upsert", synchronized)
    tokens = ["synthetic-" + uuid4().hex for _ in range(2)]

    def request(token):
        with api_client(scratch_engine) as client:
            register(client, users[0], token)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(request, tokens))
    assert pids.get(timeout=5) != pids.get(timeout=5)
    values = [row(scratch_engine, token) for token in tokens]
    assert len({value["id"] for value in values}) == 2 and all(value["user_id"] == users[0] for value in values)


def test_transfer_then_old_logout_and_one_device_logout(client, scratch_engine, users):
    token, kept = ["synthetic-" + uuid4().hex for _ in range(2)]
    register(client, users[0], token)
    register(client, users[1], token)
    register(client, users[1], kept)
    before = row(scratch_engine, token)
    for owner, body in ((users[0], {"fcmToken": token}), (users[1], {"fcmToken": None}), (users[1], {"fcmToken": "synthetic-missing"})):
        response = client.post("/api/v1/auth/logout", headers=headers(owner), json=body)
        assert response.status_code == 200
        assert row(scratch_engine, token) == before
    response = client.post("/api/v1/auth/logout", headers=headers(users[1]), json={"fcmToken": token})
    assert response.status_code == 200 and find_row(scratch_engine, token) is None
    assert row(scratch_engine, kept)["user_id"] == users[1]


def test_logout_opaque_token_regression_after_s10_be05(client, scratch_engine, users):
    # Retain the original HTTP reproduction, now requiring the corrected result.
    token = " synthetic-" + uuid4().hex + " "
    register(client, users[0], token)
    response = client.post("/api/v1/auth/logout", headers=headers(users[0]), json={"fcmToken": token})
    assert response.status_code == 200
    assert find_row(scratch_engine, token) is None
