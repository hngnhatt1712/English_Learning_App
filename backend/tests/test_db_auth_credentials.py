"""Real PostgreSQL and real JWT/dependency acceptance for credential rotation."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Barrier, Event, Lock
from time import monotonic
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

from fastapi import FastAPI
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api import auth, notifications
from app.core import jwt as jwt_core
from app.core.dependencies import get_current_user
from app.core.errors import AppError, register_handlers
from app.core.security import hash_password, verify_password
from app.database.session import get_db
from app.models import DeviceToken, NotificationSettings, PasswordResetRequest, User
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginRequest
from app.schemas.password import ChangePasswordRequest
from app.services import auth_service, password_reset_service, password_service
from tests import test_db_notification_storage as guarded
from tests.conftest import assert_envelope, assert_error
from tests.test_db_notification_facts import snapshot

scratch_target = guarded.scratch_target
isolated = guarded.isolated
OLD = "SyntheticOld7"
NEW = "SyntheticNew8"
THIRD = "SyntheticNext9"


def freeze(monkeypatch, stamp):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(stamp.timestamp(), tz)

    monkeypatch.setattr(jwt_core, "datetime", Frozen)
    monkeypatch.setattr(jwt.api_jwt, "datetime", Frozen)
    monkeypatch.setattr(password_service, "_utcnow", lambda: stamp)
    monkeypatch.setattr(password_reset_service, "_now", lambda: stamp)


@pytest.fixture
def frozen_clock(monkeypatch):
    stamp = datetime.now(UTC).replace(microsecond=654321)
    freeze(monkeypatch, stamp)
    return stamp


@pytest.fixture
def accounts(isolated):
    with isolated("head") as (engine, _):
        with Session(engine) as db, db.begin():
            prefix = uuid4().hex[:10]
            rows = [User(username=f"auth_{prefix}_{n}", email=f"{prefix}_{n}@example.com",
                         password_hash=hash_password(OLD)) for n in range(2)]
            db.add_all(rows)
            db.flush()
            users = [(row.id, row.username) for row in rows]
        app = FastAPI()
        register_handlers(app)
        app.include_router(auth.router, prefix="/api/v1")
        app.include_router(notifications.router, prefix="/api/v1")

        def sessions():
            with Session(engine, expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[get_db] = sessions
        with TestClient(app, raise_server_exceptions=False) as client:
            yield engine, client, users


def headers(token):
    return {"Authorization": "Bearer " + token, "X-Request-Id": "auth-credentials-test"}


def login(client, username, password=OLD):
    result = client.post("/api/v1/auth/login", json={"identifier": username, "password": password})
    assert result.status_code == 200, "Synthetic login failed"
    assert_envelope(result.json())
    return result.json()["data"]["accessToken"]


def change(client, token, current=OLD, new=NEW):
    return client.put("/api/v1/auth/change-password", headers=headers(token),
                      json={"currentPassword": current, "newPassword": new})


def test_same_second_old_revoked_new_immediately_accepted(accounts, frozen_clock):
    engine, client, users = accounts
    old = login(client, users[0][1])
    other = login(client, users[1][1])
    response = change(client, old)
    assert response.status_code == 200
    assert_envelope(response.json())
    data = response.json()["data"]
    assert set(data) == {"accessToken", "tokenType", "expiresIn", "user"}
    assert data["tokenType"] == "Bearer" and data["expiresIn"] == 604800
    fresh = data["accessToken"]
    old_claims, fresh_claims = jwt_core.decode_access_token(old), jwt_core.decode_access_token(fresh)
    assert old_claims["iat"] == fresh_claims["iat"] == int(frozen_clock.timestamp())
    with Session(engine) as observer:
        changed = observer.scalars(select(User.password_changed_at).where(User.id == users[0][0])).one()
        assert changed is not None and changed.microsecond == frozen_clock.microsecond
    statuses = [client.get("/api/v1/auth/me", headers=headers(token)).status_code for token in (old, fresh, other)]
    assert statuses == [401, 200, 200], "Old/new/other authentication outcomes violate rotation"
    assert client.get("/api/v1/notifications/settings", headers=headers(fresh)).status_code == 200
    failed = client.post("/api/v1/auth/login", json={"identifier": users[0][1], "password": OLD})
    assert failed.status_code == 401
    assert_error(failed.json(), "invalid-credentials")
    login(client, users[0][1], NEW)


def test_t0_t1_t2_exact_same_now_two_old_sessions(accounts, frozen_clock):
    _, client, users = accounts
    t0 = [login(client, users[0][1]), login(client, users[0][1])]
    t1 = change(client, t0[0]).json()["data"]["accessToken"]
    response = change(client, t1, NEW, THIRD)
    assert response.status_code == 200
    t2 = response.json()["data"]["accessToken"]
    tokens = [*t0, t1, t2]
    assert [jwt_core.decode_access_token(t)["av"] for t in tokens] == [0, 0, 1, 2]
    assert len({jwt_core.decode_access_token(t)["iat"] for t in tokens}) == 1
    assert [client.get("/api/v1/auth/me", headers=headers(t)).status_code for t in tokens] == [401, 401, 401, 200]
    assert client.get("/api/v1/notifications/settings", headers=headers(t2)).status_code == 200


def test_cross_second_boundary_uses_version(accounts, frozen_clock, monkeypatch):
    _, client, users = accounts
    before = frozen_clock.replace(microsecond=999999)
    freeze(monkeypatch, before)
    token = login(client, users[0][1])
    freeze(monkeypatch, before + timedelta(microseconds=1))
    response = change(client, token)
    assert response.status_code == 200
    fresh = response.json()["data"]["accessToken"]
    assert jwt_core.decode_access_token(fresh)["iat"] == jwt_core.decode_access_token(token)["iat"] + 1
    assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers(fresh)).status_code == 200


@pytest.mark.parametrize("version", ["missing", None, True, False, -1, 0.0, "0", 1, 2**63])
def test_legacy_malformed_and_stale_claims(accounts, frozen_clock, version):
    _, client, users = accounts
    claims = {"sub": str(users[0][0]), "iat": int(frozen_clock.timestamp()), "exp": int(frozen_clock.timestamp()) + 60}
    if version != "missing":
        claims["av"] = version
    token = jwt.encode(claims, jwt_core._get_secret(), algorithm="HS256")
    response = client.get("/api/v1/auth/me", headers=headers(token))
    assert response.status_code == 401
    assert_error(response.json(), "unauthorized")
    assert response.headers["X-Request-Id"] == response.json()["error"]["traceId"]


@pytest.mark.parametrize("mutation", ["signature", "algorithm", "expired", "future", "missing_iat",
                                     "missing_exp", "subject", "type", "infinite_iat"])
def test_jwt_checks_remain_enabled(accounts, frozen_clock, mutation):
    _, client, users = accounts
    claims = {"sub": str(users[0][0]), "av": 0, "iat": int(frozen_clock.timestamp()), "exp": int(frozen_clock.timestamp()) + 60}
    secret, algorithm = jwt_core._get_secret(), "HS256"
    if mutation == "signature":
        secret = uuid4().hex * 2
    elif mutation == "algorithm":
        algorithm = "HS384"
    elif mutation == "expired":
        claims["exp"] = int(frozen_clock.timestamp()) - 1
    elif mutation == "future":
        claims["iat"] = int(frozen_clock.timestamp()) + 30
    elif mutation in {"missing_iat", "missing_exp"}:
        claims.pop(mutation.removeprefix("missing_"))
    elif mutation == "subject":
        claims["sub"] = "invalid-user-uuid"
    elif mutation == "type":
        claims["type"] = "refresh"
    else:
        claims["iat"] = float("inf")
    token = jwt.encode(claims, secret, algorithm=algorithm)
    response = client.get("/api/v1/auth/me", headers=headers(token))
    assert response.status_code == 401
    assert_error(response.json(), "unauthorized")


@pytest.mark.parametrize("body,status", [
    ({"currentPassword": "WrongSynthetic7", "newPassword": NEW}, 400),
    ({}, 422), ({"currentPassword": OLD}, 422), ({"newPassword": NEW}, 422),
    ({"currentPassword": None, "newPassword": NEW}, 422), ({"currentPassword": OLD, "newPassword": None}, 422),
    ({"currentPassword": OLD, "newPassword": OLD}, 422), ({"currentPassword": OLD, "newPassword": "short"}, 422),
])
def test_invalid_inputs_leave_every_table_unchanged(accounts, frozen_clock, body, status):
    engine, client, users = accounts
    token = login(client, users[0][1])
    with Session(engine) as db, db.begin():
        db.add(DeviceToken(user_id=users[0][0], fcm_token="synthetic-preserved"))
        db.add(NotificationSettings(user_id=users[0][0], reminder_time="10:15"))
    with Session(engine) as db:
        before = snapshot(db)
    response = client.put("/api/v1/auth/change-password", json=body, headers=headers(token))
    assert response.status_code == status
    assert_error(response.json(), "wrong-password" if status == 400 else "validation-error")
    with Session(engine) as db:
        assert snapshot(db) == before
    assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 200


@pytest.mark.parametrize("phase", ["flush", "commit", "sign", "after_commit"])
def test_failure_has_no_false_success(accounts, frozen_clock, monkeypatch, phase):
    engine, client, users = accounts
    token = login(client, users[0][1])

    class FailingSession(Session):
        def flush(self, objects=None):
            if phase == "flush" and self.dirty:
                raise RuntimeError("synthetic flush failure")
            return super().flush(objects)

        def commit(self):
            if phase == "commit":
                self.flush()
                raise RuntimeError("synthetic commit failure")
            super().commit()
            if phase == "after_commit":
                raise RuntimeError("synthetic lost acknowledgement")

    def sessions():
        with FailingSession(engine, expire_on_commit=False) as db:
            yield db

    client.app.dependency_overrides[get_db] = sessions
    if phase == "sign":
        monkeypatch.setattr(password_service, "create_access_token", Mock(side_effect=RuntimeError("synthetic signing failure")))
    response = change(client, token)
    assert response.status_code == 500 and response.json()["data"] is None
    assert_error(response.json(), "internal-error")
    with Session(engine) as db:
        user = db.get(User, users[0][0])
        assert user is not None
        committed = phase == "after_commit"
        assert user.auth_version == int(committed)
        assert verify_password(NEW if committed else OLD, user.password_hash)
    assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == (401 if phase == "after_commit" else 200)


def test_stale_identity_is_refreshed_for_dependency_login_and_change(accounts, frozen_clock):
    engine, client, users = accounts
    token = login(client, users[0][1])
    with Session(engine, expire_on_commit=False) as stale:
        cached = stale.get(User, users[0][0])
        assert cached is not None and cached.auth_version == 0
        fresh = change(client, token).json()["data"]["accessToken"]
        assert cached.auth_version == 0
        with pytest.raises(AppError) as invalidated:
            get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), stale)
        assert invalidated.value.status_code == 401
        with pytest.raises(AppError) as wrong:
            password_service.change_password(stale, cached, ChangePasswordRequest(current_password=OLD, new_password=THIRD),
                                             now=frozen_clock)
        assert wrong.value.status_code == 400
        with pytest.raises(AppError) as old_login:
            auth_service.login(stale, LoginRequest(identifier=users[0][1], password=OLD))
        assert old_login.value.type == "invalid-credentials"
        issued = auth_service.login(stale, LoginRequest(identifier=users[0][1], password=NEW))
        assert jwt_core.decode_access_token(issued.access_token)["av"] == 1
    assert client.get("/api/v1/auth/me", headers=headers(fresh)).status_code == 200


def assert_lock_wait(engine, waiting, holder):
    with engine.connect() as db:
        deadline = monotonic() + 5
        while holder not in db.execute(text("SELECT pg_blocking_pids(:p)"), {"p": waiting}).scalar_one():
            assert monotonic() < deadline, "No actual PostgreSQL lock wait"


def test_two_changes_do_not_verify_same_stale_password(accounts, frozen_clock, monkeypatch):
    engine, client, users = accounts
    token = login(client, users[0][1])
    gate, release, pids, held = Barrier(2), Event(), Queue(), Queue()
    mutex, first = Lock(), []
    original = UserRepository.lock_user

    def synchronize(self, user):
        pid = self.db.scalar(text("SELECT pg_backend_pid()"))
        pids.put(pid)
        gate.wait(timeout=15)
        original(self, user)
        with mutex:
            winner = not first
            if winner:
                first.append(pid)
        if winner:
            held.put(pid)
            assert release.wait(timeout=15)

    monkeypatch.setattr(UserRepository, "lock_user", synchronize)
    with ThreadPoolExecutor(2) as pool:
        futures = [(pwd, pool.submit(change, client, token, OLD, pwd)) for pwd in (NEW, THIRD)]
        try:
            entrants = [pids.get(timeout=15), pids.get(timeout=15)]
            holder = held.get(timeout=15)
            assert len(set(entrants)) == 2
            assert_lock_wait(engine, next(pid for pid in entrants if pid != holder), holder)
        finally:
            release.set()
        outcomes = [(pwd, future.result(timeout=20)) for pwd, future in futures]
    assert sorted(result.status_code for _, result in outcomes) == [200, 400]
    winning_password, successful = next(pair for pair in outcomes if pair[1].status_code == 200)
    assert_error(next(result for _, result in outcomes if result.status_code == 400).json(), "wrong-password")
    with Session(engine) as db:
        user = db.get(User, users[0][0])
        assert user is not None and user.auth_version == 1
        assert verify_password(winning_password, user.password_hash)
    current = successful.json()["data"]["accessToken"]
    assert client.get("/api/v1/auth/me", headers=headers(current)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 401


def test_login_racing_change_cannot_bind_old_password_to_new_version(accounts, frozen_clock, monkeypatch):
    _, client, users = accounts
    old = login(client, users[0][1])
    verified, release = Event(), Event()
    actual = auth_service.verify_password

    def pause_after_verification(*args):
        result = actual(*args)
        verified.set()
        assert release.wait(timeout=15)
        return result

    monkeypatch.setattr(auth_service, "verify_password", pause_after_verification)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(client.post, "/api/v1/auth/login", json={"identifier": users[0][1], "password": OLD})
        try:
            assert verified.wait(timeout=15)
            response = change(client, old)
            assert response.status_code == 200
        finally:
            release.set()
        raced = future.result(timeout=20)
    assert raced.status_code == 200  # Its SELECT and verification preceded the rotation commit.
    raced_token = raced.json()["data"]["accessToken"]
    assert jwt_core.decode_access_token(raced_token)["av"] == 0
    assert client.get("/api/v1/auth/me", headers=headers(raced_token)).status_code == 401


def reset_record(engine, user_id, now):
    raw = "synthetic-reset-" + uuid4().hex
    with Session(engine) as db, db.begin():
        db.add(PasswordResetRequest(user_id=user_id, otp_hash="0" * 64,
            otp_expires_at=now, reset_token_hash=password_reset_service.hash_reset_token(raw),
            reset_token_expires_at=now + timedelta(minutes=10), created_at=now))
    return raw


def test_reset_same_second_invalidates_current_tokens_and_is_single_use(accounts, frozen_clock):
    engine, client, users = accounts
    old = login(client, users[0][1])
    raw = reset_record(engine, users[0][0], frozen_clock)
    response = client.post("/api/v1/auth/reset-password", json={"resetToken": raw, "newPassword": NEW})
    assert response.status_code == 200
    assert_envelope(response.json())
    assert response.json()["data"] is None
    assert client.get("/api/v1/auth/me", headers=headers(old)).status_code == 401
    fresh = login(client, users[0][1], NEW)
    assert jwt_core.decode_access_token(fresh)["av"] == 1
    assert jwt_core.decode_access_token(fresh)["iat"] == jwt_core.decode_access_token(old)["iat"]
    assert client.post("/api/v1/auth/reset-password", json={"resetToken": raw, "newPassword": THIRD}).status_code == 400


@pytest.mark.parametrize("first", ["change", "reset"])
def test_change_reset_serialize_on_user_before_reset_records(accounts, frozen_clock, monkeypatch, first):
    engine, client, users = accounts
    old = login(client, users[0][1])
    raw = reset_record(engine, users[0][0], frozen_clock)
    release, held, pids = Event(), Queue(), Queue()
    change_lock, reset_lock = UserRepository.lock_user, UserRepository.get_for_update

    def instrument(self, value, original, operation):
        pid = self.db.scalar(text("SELECT pg_backend_pid()"))
        pids.put((operation, pid))
        result = original(self, value)
        if operation == first:
            held.put(pid)
            assert release.wait(timeout=15)
        return result

    monkeypatch.setattr(UserRepository, "lock_user", lambda self, user: instrument(self, user, change_lock, "change"))
    monkeypatch.setattr(UserRepository, "get_for_update", lambda self, uid: instrument(self, uid, reset_lock, "reset"))
    operations = {
        "change": lambda: change(client, old),
        "reset": lambda: client.post("/api/v1/auth/reset-password", json={"resetToken": raw, "newPassword": THIRD}),
    }
    with ThreadPoolExecutor(2) as pool:
        first_future = pool.submit(operations[first])
        holder = held.get(timeout=15)
        second_future = pool.submit(operations["reset" if first == "change" else "change"])
        try:
            entries = dict([pids.get(timeout=15), pids.get(timeout=15)])
            assert_lock_wait(engine, entries["reset" if first == "change" else "change"], holder)
        finally:
            release.set()
        first_result, second_result = first_future.result(timeout=20), second_future.result(timeout=20)
    assert first_result.status_code == 200
    assert second_result.status_code == (200 if first == "change" else 400)
    with Session(engine) as db:
        user = db.get(User, users[0][0])
        assert user is not None and user.auth_version == (2 if first == "change" else 1)
        assert verify_password(THIRD, user.password_hash)


def test_register_issuer_version_and_rollback_does_not_affect_other_tables(accounts, frozen_clock):
    _engine, client, _ = accounts
    response = client.post("/api/v1/auth/register",
        json={"username": "new_" + uuid4().hex[:12], "email": uuid4().hex + "@example.com", "password": OLD})
    assert response.status_code == 201
    assert_envelope(response.json())
    token = response.json()["data"]["accessToken"]
    assert jwt_core.decode_access_token(token)["av"] == 0
    assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 200


def test_success_changes_only_credential_fields_with_nonempty_protected_data(accounts, frozen_clock):
    from app.models import (
        Level,
        Question,
        QuizAnswer,
        QuizAttempt,
        ReminderEvent,
        ReminderReceipt,
        UserTopicProgress,
        UserVocabularyProgress,
    )
    from tests.test_db_level_progress import add_topic
    engine, client, users = accounts
    token = login(client, users[0][1])
    with Session(engine) as db, db.begin():
        level = Level(name="Synthetic", order_index=1)
        db.add(level)
        db.flush()
        topic, _, words = add_topic(db, level, 1)
        db.add(UserTopicProgress(user_id=users[0][0], topic_id=topic.id, status="unlocked", stars=2))
        db.add(UserVocabularyProgress(user_id=users[0][0], vocabulary_id=words[0].id,
                                      status="review", is_in_flashcard=True, next_review=frozen_clock))
        question = Question(source="vocabulary_quiz", topic_id=topic.id, type="multiple_choice", prompt="Synthetic",
                            payload={"options": [{"id": "a", "text": "one"}], "correctOptionId": "a"})
        db.add(QuizAttempt(user_id=users[0][0], kind="vocabulary_quiz", topic_id=topic.id, total_questions=1,
            correct_count=1, score_percent=100, completed_at=frozen_clock,
            answers=[QuizAnswer(question=question, is_correct=True, answer={"type": "multiple_choice", "optionId": "a"})]))
        device = DeviceToken(user_id=users[0][0], fcm_token="synthetic-retained")
        db.add(device)
        db.add(NotificationSettings(user_id=users[0][0], reminder_time="12:30"))
        db.flush()
        event = ReminderEvent(user_id=users[0][0], kind="daily_reminder", business_date=frozen_clock.date())
        db.add(event)
        db.flush()
        db.add(ReminderReceipt(event_id=event.id, device_id=device.id, generation=device.generation))
    with Session(engine) as db:
        before = snapshot(db)
        other = db.get(User, users[1][0])
        assert other is not None
        before_other = (other.password_hash, other.password_changed_at, other.auth_version)
    response = change(client, token)
    assert response.status_code == 200
    with Session(engine) as db:
        after = snapshot(db)
        assert all(before[name] == after[name] for name in before if name != "users")
        other = db.get(User, users[1][0])
        assert other is not None and (other.password_hash, other.password_changed_at, other.auth_version) == before_other


def test_two_reset_tokens_serialize_and_consume_once(accounts, frozen_clock, monkeypatch):
    engine, client, users = accounts
    tokens = [reset_record(engine, users[0][0], frozen_clock) for _ in range(2)]
    actual = UserRepository.get_for_update
    gate = Barrier(2)

    def synchronize(self, uid):
        gate.wait(timeout=10)
        return actual(self, uid)

    monkeypatch.setattr(UserRepository, "get_for_update", synchronize)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda pair: client.post("/api/v1/auth/reset-password",
            json={"resetToken": pair[0], "newPassword": pair[1]}), zip(tokens, (NEW, THIRD), strict=True)))
    assert sorted(result.status_code for result in results) == [200, 400]
    winner_password = next(pwd for pwd, result in zip((NEW, THIRD), results, strict=True) if result.status_code == 200)
    with Session(engine) as db:
        user = db.get(User, users[0][0])
        assert user is not None and user.auth_version == 1
        assert verify_password(winner_password, user.password_hash)
        assert all(row.consumed_at == frozen_clock for row in db.scalars(select(PasswordResetRequest)))


def test_reset_commit_failure_rolls_back_token_consumption_and_auth_version(accounts, frozen_clock):
    engine, client, users = accounts
    raw = reset_record(engine, users[0][0], frozen_clock)

    class FailCommit(Session):
        def commit(self):
            self.flush()
            raise RuntimeError("synthetic reset commit failure")

    def sessions():
        with FailCommit(engine) as db:
            yield db

    client.app.dependency_overrides[get_db] = sessions
    response = client.post("/api/v1/auth/reset-password", json={"resetToken": raw, "newPassword": NEW})
    assert response.status_code == 500 and response.json()["data"] is None
    with Session(engine) as db:
        user = db.get(User, users[0][0])
        assert user is not None and user.auth_version == 0 and user.password_changed_at is None
        assert verify_password(OLD, user.password_hash)
        reset = db.scalars(select(PasswordResetRequest)).one()
        assert reset.consumed_at is None
