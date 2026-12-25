"""Exact token deletion and transfer/delete serialization on guarded PostgreSQL."""
import json
import os
import random
import string
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from threading import Event
from time import monotonic
from uuid import uuid4

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from sqlalchemy import insert, select, text
from sqlalchemy.orm import Session

from app.core.jwt import create_access_token
from app.database.base import Base
from app.models import (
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
from tests import test_db_device_token_long_storage as collision
from tests import test_db_device_token_registration as registrations
from tests.test_db_device_token_registration import (
    api_client,
    check_error,
    find_row,
    headers,
    register,
    row,
)
from tests.test_db_notification_settings import capture_sql

scratch_engine = registrations.scratch_engine
users = registrations.users
client = registrations.client
isolated = collision.isolated
scratch_target = collision.scratch_target
PATH = "/api/v1/auth/logout"


def logout(client, uid, token):
    response = client.post(PATH, headers=headers(uid), json={"fcmToken": token})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["X-Request-Id"] == "s10-be04-test"
    assert response.json() == {"status": True, "message": "Logged out", "data": None, "error": None}
    return response


@pytest.mark.parametrize("cross_owner", [False, True])
def test_padded_token_logout_removes_only_exact_token(client, scratch_engine, users, cross_owner):
    plain = "synthetic-" + uuid4().hex
    padded = " " + plain + " "
    owner = users[1] if cross_owner else users[0]
    register(client, owner, plain)
    register(client, users[0], padded)
    plain_before = row(scratch_engine, plain)
    logout(client, users[0], padded)
    assert find_row(scratch_engine, padded) is None
    assert row(scratch_engine, plain) == plain_before


def test_schema_router_service_preserve_token_before_repository(client, scratch_engine, users, monkeypatch):
    token = " \tsynthetic-MiXeD-é-" + uuid4().hex + "\t "
    register(client, users[0], token)
    original, received = DeviceTokenRepository.delete_by_user_and_token, []

    def capture(self, user_id, fcm_token):
        received.append((user_id, fcm_token))
        return original(self, user_id, fcm_token)

    monkeypatch.setattr(DeviceTokenRepository, "delete_by_user_and_token", capture)
    logout(client, users[0], token)
    assert received == [(users[0], token)]
    assert find_row(scratch_engine, token) is None


@pytest.mark.parametrize("target,kept", [
    ("synthetic-MiXeD", "synthetic-mixed"),
    ("synthetic-é", "synthetic-e\u0301"),
    ("".join(random.Random(519).choices(string.ascii_letters + string.digits, k=4096)), "synthetic-short"),
    ("".join(chr(0x4E00 + n) for n in range(4096)), "synthetic-unicode-kept"),
])
def test_long_unicode_and_case_identity_are_exact(client, scratch_engine, users, target, kept):
    register(client, users[0], target)
    register(client, users[0], kept)
    before = row(scratch_engine, kept)
    logout(client, users[0], target)
    assert find_row(scratch_engine, target) is None
    assert row(scratch_engine, kept) == before


def test_transfer_multi_device_idempotence_and_jwt_not_revoked(client, scratch_engine, users):
    target, kept, foreign = ["synthetic-" + uuid4().hex for _ in range(3)]
    for uid, token in ((users[0], target), (users[0], kept), (users[1], foreign)):
        register(client, uid, token)
    register(client, users[1], target)
    before = {token: row(scratch_engine, token) for token in (target, kept, foreign)}
    stable_headers = headers(users[0])
    for token in (target, foreign, "synthetic-not-present"):
        logout(client, users[0], token)
    assert {token: row(scratch_engine, token) for token in before} == before
    for _ in range(2):
        logout(client, users[1], target)
        assert find_row(scratch_engine, target) is None
    logout(client, users[0], kept)
    assert find_row(scratch_engine, kept) is None and row(scratch_engine, foreign) == before[foreign]
    # Existing access JWT remains valid after logout; do not introduce revocation.
    response = client.get("/api/v1/notifications/settings", headers=stable_headers)
    assert response.status_code == 200


@pytest.mark.parametrize("body", ["omitted", "null", {}, {"fcmToken": None}, {"unknown": "ignored"}])
def test_null_omitted_field_and_body_stay_noop(client, scratch_engine, users, body):
    token = "synthetic-" + uuid4().hex
    register(client, users[0], token)
    before = row(scratch_engine, token)
    with capture_sql(scratch_engine) as sql:
        if body == "omitted":
            response = client.post(PATH, headers=headers(users[0]))
        elif body == "null":
            response = client.post(PATH, headers=headers(users[0]) | {"Content-Type": "application/json"}, content="null")
        else:
            response = client.post(PATH, headers=headers(users[0]), json=body)
    assert response.status_code == 200 and response.json()["data"] is None
    assert row(scratch_engine, token) == before
    assert all(statement.upper().startswith("SELECT") for statement in sql)


@pytest.mark.parametrize("value", ["", " ", "\t\n", "x" * 4097, 1, True, [], {}])
def test_invalid_token_422_never_deletes(client, scratch_engine, users, value):
    token = "synthetic-" + uuid4().hex
    register(client, users[0], token)
    before = row(scratch_engine, token)
    with capture_sql(scratch_engine) as sql:
        response = client.post(PATH, headers=headers(users[0]), json={"fcmToken": value})
    detail = check_error(response, 422, "validation-error")
    assert any(item["field"] == "fcmToken" for item in detail["errors"])
    assert row(scratch_engine, token) == before
    assert all(statement.upper().startswith("SELECT") for statement in sql)


def test_alias_and_unknown_owner_do_not_change_delete_target(client, scratch_engine, users, caplog):
    token = " synthetic-private-" + uuid4().hex + " "
    register(client, users[0], token)
    response = client.post(PATH, headers=headers(users[0]), json={"fcm_token": token, "userId": str(users[1]), "user_id": str(users[1])})
    assert response.status_code == 200 and response.json()["data"] is None
    assert find_row(scratch_engine, token) is None
    assert token not in response.text + caplog.text


@pytest.mark.parametrize("auth", ["missing", "invalid", "expired"])
def test_authentication_is_real_and_no_delete_on_401(client, scratch_engine, users, auth):
    token = "synthetic-" + uuid4().hex
    register(client, users[0], token)
    before = row(scratch_engine, token)
    request_headers = {"X-Request-Id": "s10-be05-auth"}
    if auth == "invalid":
        request_headers["Authorization"] = "Bearer synthetic-invalid"
    elif auth == "expired":
        request_headers["Authorization"] = "Bearer " + create_access_token(users[0], expires_delta=timedelta(seconds=-1))
    with capture_sql(scratch_engine) as sql:
        response = client.post(PATH, headers=request_headers, json={"fcmToken": token})
    check_error(response, 401, "unauthorized")
    assert row(scratch_engine, token) == before
    assert all(statement.upper().startswith("SELECT") for statement in sql)


@pytest.mark.parametrize("phase", ["before_delete", "after_delete", "commit"])
def test_persistence_errors_roll_back_exact_delete(scratch_engine, users, monkeypatch, phase):
    target, kept = ["synthetic-" + uuid4().hex for _ in range(2)]
    with api_client(scratch_engine) as client:
        register(client, users[0], target)
        register(client, users[0], kept)
    before = {token: row(scratch_engine, token) for token in (target, kept)}
    original = DeviceTokenRepository.delete_by_user_and_token

    def injected(self, *args, **kwargs):
        if phase == "before_delete":
            self.db.execute(text("SELECT 1/0"))
        original(self, *args, **kwargs)
        if phase == "after_delete":
            self.db.execute(text("SELECT 1/0"))

    class FailingCommit(Session):
        rolled_back = 0

        def commit(self):
            if phase == "commit":
                raise RuntimeError("Synthetic logout pre-commit failure")
            super().commit()

        def rollback(self):
            type(self).rolled_back += 1
            super().rollback()

    monkeypatch.setattr(DeviceTokenRepository, "delete_by_user_and_token", injected)
    with api_client(scratch_engine, FailingCommit) as client:
        response = client.post(PATH, headers=headers(users[0]), json={"fcmToken": target})
    check_error(response, 500, "internal-error")
    assert FailingCommit.rolled_back == 1 and target not in response.text
    assert {token: row(scratch_engine, token) for token in before} == before


@pytest.mark.parametrize("transfer,first_op", [(True, "register"), (True, "logout"), (False, "register"), (False, "logout")])
def test_actual_transfer_registration_logout_serializations(scratch_engine, users, monkeypatch, transfer, first_op):
    token = " synthetic-race-" + uuid4().hex + " "
    kept = "synthetic-kept-" + uuid4().hex
    with api_client(scratch_engine) as client:
        register(client, users[0], token)
        register(client, users[0], kept)
    before, kept_before = row(scratch_engine, token), row(scratch_engine, kept)
    release, first_written = Event(), Queue()
    entered, completed = Queue(), Queue()
    original_delete = DeviceTokenRepository.delete_by_user_and_token
    original_upsert = DeviceTokenRepository.upsert

    def instrument(original, operation):
        def wrapped(self, *args, **kwargs):
            pid = self.db.scalar(text("SELECT pg_backend_pid()"))
            entered.put((operation, pid))
            original(self, *args, **kwargs)
            completed.put(operation)
            if operation == first_op:
                first_written.put(pid)
                assert release.wait(timeout=15)
        return wrapped

    monkeypatch.setattr(DeviceTokenRepository, "delete_by_user_and_token", instrument(original_delete, "logout"))
    monkeypatch.setattr(DeviceTokenRepository, "upsert", instrument(original_upsert, "register"))

    def request(operation):
        with api_client(scratch_engine) as client:
            if operation == "register":
                register(client, users[1] if transfer else users[0], token)
            else:
                logout(client, users[0], token)

    second_op = "logout" if first_op == "register" else "register"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(request, first_op)
        second = None
        try:
            writer = first_written.get(timeout=15)
            assert entered.get(timeout=5) == (first_op, writer)
            second = pool.submit(request, second_op)
            operation, waiting = entered.get(timeout=15)
            assert operation == second_op and waiting != writer
            with scratch_engine.connect() as observer:
                deadline = monotonic() + 4
                while True:
                    observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                    wait = observer.execute(text("SELECT wait_event_type,pg_blocking_pids(pid) AS blockers FROM pg_stat_activity WHERE pid=:pid"), {"pid": waiting}).one()
                    if wait.wait_event_type == "Lock" and writer in wait.blockers:
                        break
                    assert monotonic() < deadline, "No actual logout/registration lock wait"
        finally:
            release.set()
        first.result(timeout=20)
        assert second is not None
        second.result(timeout=20)
    assert [completed.get(timeout=5), completed.get(timeout=5)] == [first_op, second_op]
    final = find_row(scratch_engine, token)
    if transfer:
        assert final is not None and final["user_id"] == users[1]
        if first_op == "register":
            assert final["id"] == before["id"] and final["created_at"] == before["created_at"]
    elif second_op == "logout":
        assert final is None
    else:
        assert final is not None and final["user_id"] == users[0]
        # Deleted and recreated: do not require the deleted row's identity/time.
    assert row(scratch_engine, kept) == kept_before


def test_logout_only_deletes_target_without_writing_other_state(client, scratch_engine, users):
    target, kept = ["synthetic-" + uuid4().hex for _ in range(2)]
    register(client, users[0], target)
    register(client, users[0], kept)
    with Session(scratch_engine) as db, db.begin():
        db.execute(insert(NotificationSettings).values(user_id=users[0], reminder_time="07:30", daily_reminder_enabled=False))
        level = Level(name="Logout isolation", order_index=1)
        db.add(level); db.flush()
        topic = Topic(level_id=level.id, name="Logout isolation", order_index=1)
        db.add(topic); db.flush()
        db.add(UserTopicProgress(user_id=users[0], topic_id=topic.id, status="unlocked", stars=4))
        question = Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Existing",
                            payload={"options": [{"id": "a", "text": "one"}], "correctOptionId": "a"})
        db.add(QuizAttempt(user_id=users[0], kind="vocabulary_quiz", topic_id=topic.id, total_questions=1,
                           correct_count=1, score_percent=100, completed_at=registrations.FIXED,
                           answers=[QuizAnswer(question=question, is_correct=True,
                                               answer={"type": "multiple_choice", "optionId": "a"})]))

    def protected():
        with scratch_engine.connect() as conn:
            return {name: sorted(json.dumps(dict(value), default=str, sort_keys=True) for value in conn.execute(select(table)).mappings())
                    for name, table in Base.metadata.tables.items() if name != "device_tokens"}

    before, kept_before = protected(), row(scratch_engine, kept)
    with capture_sql(scratch_engine) as sql:
        logout(client, users[0], target)
    dml = [statement for statement in sql if not statement.upper().startswith("SELECT")]
    assert len(dml) == 1 and dml[0].startswith("DELETE FROM device_tokens WHERE")
    assert "device_tokens.user_id" in dml[0] and "convert_to" in dml[0]
    assert "fingerprint" not in dml[0]
    assert protected() == before and row(scratch_engine, kept) == kept_before


def test_collision_cannot_delete_another_original_token_or_owner(isolated):
    with isolated("head") as (engine, _):
        with Session(engine) as db, db.begin():
            rows = [User(username=f"logout_collision_{n}", email=f"logout_collision_{n}@example.test", password_hash="test-only") for n in range(2)]
            db.add_all(rows); db.flush();ids = [value.id for value in rows]
        collision.force_fingerprint_collision_in_empty_owned_schema(engine)
        token = " synthetic-original "
        with api_client(engine) as client:
            register(client, ids[0], token)
            before = row(engine, token)
            # Both strings have the same injected fingerprint; exact bytes and
            # the caller's user ID must still govern deletion.
            logout(client, ids[0], "synthetic-different")
            assert row(engine, token) == before
            logout(client, ids[1], token)
            assert row(engine, token) == before
            logout(client, ids[0], token)
            assert find_row(engine, token) is None
