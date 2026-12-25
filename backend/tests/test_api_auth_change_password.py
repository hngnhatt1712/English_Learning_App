"""API and integration-style contract tests for PUT /api/v1/auth/change-password (contract 4.1, 7.2; D-01 to D-14)."""
from __future__ import annotations

import logging
import uuid
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from typing import Any

import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import auth
from app.core.dependencies import get_current_user
from app.core.errors import register_handlers
from app.core.security import hash_password
from app.database.session import get_db
from app.services import auth_service, password_service
from tests.conftest import assert_envelope, assert_error

FIXED_SECRET = "x" * 40


class FakeUser:
    """In-memory User ORM double shared across requests."""

    def __init__(
        self,
        *,
        user_id: uuid.UUID | None = None,
        username: str = "test_learner",
        email: str = "learner@example.com",
        password_hash: str | None = None,
        selected_level_id: uuid.UUID | None = None,
        current_streak: int = 2,
        last_learning_date: date | None = None,
        created_at: datetime | None = None,
        password_changed_at: datetime | None = None,
    ) -> None:
        self.id = user_id or uuid.uuid4()
        self.username = username
        self.email = email
        self.password_hash = password_hash or hash_password("OldPassw0rd1")
        self.selected_level_id = selected_level_id
        self.current_streak = current_streak
        self.last_learning_date = last_learning_date
        self.created_at = created_at or datetime(2026, 10, 1, 12, 0, 0, tzinfo=timezone.utc)
        self.password_changed_at = password_changed_at
        self.auth_version = 0

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "password_hash": self.password_hash,
            "selected_level_id": self.selected_level_id,
            "current_streak": self.current_streak,
            "last_learning_date": self.last_learning_date,
            "created_at": self.created_at,
            "password_changed_at": self.password_changed_at,
            "auth_version": self.auth_version,
        }

    def restore(self, snap: dict[str, Any]) -> None:
        self.id = snap["id"]
        self.username = snap["username"]
        self.email = snap["email"]
        self.password_hash = snap["password_hash"]
        self.selected_level_id = snap["selected_level_id"]
        self.current_streak = snap["current_streak"]
        self.last_learning_date = snap["last_learning_date"]
        self.created_at = snap["created_at"]
        self.password_changed_at = snap["password_changed_at"]
        self.auth_version = snap["auth_version"]


class FakeUserStore:
    """Single in-memory user store shared by FakeSession.get and FakeUserRepository."""

    def __init__(self, initial_users: list[FakeUser] | None = None) -> None:
        self.users: dict[uuid.UUID, FakeUser] = {
            u.id: u for u in (initial_users or [])
        }
        self.error_on_commit: Exception | None = None
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0


class FakeSession:
    """SQLAlchemy Session double with snapshot restoration on rollback (D-14)."""

    def __init__(self, store: FakeUserStore) -> None:
        self.store = store
        self._snapshots: dict[uuid.UUID, dict[str, Any]] = {
            uid: u.snapshot() for uid, u in store.users.items()
        }

    def get(self, model: Any, pk: Any, **options: Any) -> FakeUser | None:
        return self.store.users.get(pk)

    def flush(self) -> None:
        self.store.flush_count += 1

    no_autoflush = nullcontext()

    def refresh(self, user, *, with_for_update=False):
        """No concurrent writer in this unit double; PostgreSQL tests verify refresh/lock."""

    def commit(self) -> None:
        self.store.commit_count += 1
        if self.store.error_on_commit is not None:
            raise self.store.error_on_commit
        self._snapshots = {
            uid: u.snapshot() for uid, u in self.store.users.items()
        }

    def rollback(self) -> None:
        self.store.rollback_count += 1
        for uid in list(self.store.users.keys()):
            if uid not in self._snapshots:
                del self.store.users[uid]
        for uid, snap in self._snapshots.items():
            if uid in self.store.users:
                self.store.users[uid].restore(snap)


class FakeUserRepository:
    """UserRepository double backed by the shared FakeUserStore."""

    def __init__(self, store: FakeUserStore, session: Any = None) -> None:
        self.store = store
        self.session = session

    def get_by_id(self, user_id: uuid.UUID) -> FakeUser | None:
        return self.store.users.get(user_id)

    def get_by_email(self, email: str) -> FakeUser | None:
        for u in self.store.users.values():
            if u.email == email:
                return u
        return None

    def get_by_username(self, username: str) -> FakeUser | None:
        for u in self.store.users.values():
            if u.username == username:
                return u
        return None

    def create_user(self, username: str, email: str, password_hash: str) -> FakeUser:
        user = FakeUser(username=username, email=email, password_hash=password_hash)
        self.store.users[user.id] = user
        return user


@pytest.fixture(autouse=True)
def _mock_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: FIXED_SECRET)


def _build_mode_a_app(
    monkeypatch: pytest.MonkeyPatch,
    initial_user: FakeUser | None = None,
) -> tuple[FastAPI, TestClient, FakeUserStore, FakeUser]:
    user = initial_user or FakeUser()
    store = FakeUserStore([user])

    def _repo_factory(session: Any = None) -> FakeUserRepository:
        return FakeUserRepository(store, session)

    monkeypatch.setattr(auth_service, "UserRepository", _repo_factory)
    monkeypatch.setattr("app.repositories.user_repository.UserRepository", _repo_factory)

    app = FastAPI()
    register_handlers(app)
    app.include_router(auth.router, prefix="/api/v1")

    def _override_db():
        yield FakeSession(store)

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app, raise_server_exceptions=False)
    return app, client, store, user


def _build_mode_b_app(
    initial_user: FakeUser | None = None,
) -> tuple[FastAPI, TestClient, FakeUserStore, FakeUser]:
    user = initial_user or FakeUser()
    store = FakeUserStore([user])

    app = FastAPI()
    register_handlers(app)
    app.include_router(auth.router, prefix="/api/v1")

    def _override_db():
        yield FakeSession(store)

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = lambda: user
    client = TestClient(app, raise_server_exceptions=False)
    return app, client, store, user


def _make_old_token(user_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    iat = int((now - timedelta(hours=1)).timestamp())
    exp = int((now + timedelta(days=6)).timestamp())
    return pyjwt.encode(
        {"sub": str(user_id), "iat": iat, "exp": exp, "av": 0},
        FIXED_SECRET,
        algorithm="HS256",
    )


def _has_snake_case_key(obj: Any) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and "_" in k:
                return True
            if _has_snake_case_key(v):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _has_snake_case_key(item):
                return True
    return False


def test_change_password_returns_200_auth_result() -> None:
    _, client, store, user = _build_mode_b_app()

    resp = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert_envelope(body, ok=True)
    assert body["message"] == "Password changed"
    data = body["data"]
    assert set(data.keys()) == {"accessToken", "tokenType", "expiresIn", "user"}
    assert data["tokenType"] == "Bearer"
    assert data["expiresIn"] == 604800
    assert isinstance(data["accessToken"], str) and data["accessToken"]
    assert set(data["user"].keys()) == {
        "id",
        "username",
        "email",
        "selectedLevelId",
        "currentStreak",
        "lastLearningDate",
        "createdAt",
    }
    assert data["user"]["id"] == str(user.id)
    assert store.commit_count == 1


def test_change_password_without_token_returns_401_unauthorized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, _ = _build_mode_a_app(monkeypatch)

    resp = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )

    assert resp.status_code == 401
    assert_error(resp.json(), "unauthorized")
    assert store.commit_count == 0


def test_wrong_current_password_returns_400_wrong_password() -> None:
    _, client, store, _ = _build_mode_b_app()
    wrong_pw = "WrongOldPass99"
    new_pw = "NewPassw0rd2"

    resp = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": wrong_pw, "newPassword": new_pw},
    )

    assert resp.status_code == 400
    body = resp.json()
    assert_error(body, "wrong-password")
    assert body["error"]["type"] == "wrong-password"
    assert body["error"]["type"] != "invalid-credentials"
    assert wrong_pw not in resp.text
    assert new_pw not in resp.text
    assert store.commit_count == 0


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        ({"newPassword": "NewPassw0rd2"}, "currentPassword"),
        ({"currentPassword": "OldPassw0rd1"}, "newPassword"),
        ({"currentPassword": "OldPassw0rd1", "newPassword": "Short1a"}, "newPassword"),
        (
            {"currentPassword": "OldPassw0rd1", "newPassword": "A1" + ("b" * 63)},
            "newPassword",
        ),
        (
            {"currentPassword": "OldPassw0rd1", "newPassword": "OnlyLettersHere"},
            "newPassword",
        ),
        (
            {"currentPassword": "OldPassw0rd1", "newPassword": "1234567890"},
            "newPassword",
        ),
        (
            {"currentPassword": "OldPassw0rd1", "newPassword": "OldPassw0rd1"},
            "newPassword",
        ),
        ({"currentPassword": "", "newPassword": "NewPassw0rd2"}, "currentPassword"),
        (
            {"currentPassword": "x" * 65, "newPassword": "NewPassw0rd2"},
            "currentPassword",
        ),
        (
            {"currentPassword": None, "newPassword": "NewPassw0rd2"},
            "currentPassword",
        ),
        (
            {"currentPassword": "OldPassw0rd1", "newPassword": None},
            "newPassword",
        ),
    ],
)
def test_validation_errors_return_422(
    payload: dict[str, Any],
    expected_field: str,
) -> None:
    _, client, store, _ = _build_mode_b_app()

    resp = client.put("/api/v1/auth/change-password", json=payload)

    assert resp.status_code == 422
    body = resp.json()
    assert_error(body, "validation-error")
    errors = body["error"]["errors"]
    assert isinstance(errors, list) and len(errors) >= 1
    assert any(e["field"] == expected_field for e in errors)
    for err in errors:
        assert set(err.keys()) == {"field", "message", "code"}
        assert "_" not in err["field"]
    assert store.commit_count == 0


def test_422_does_not_echo_passwords() -> None:
    _, client, _, _ = _build_mode_b_app()
    secret_old = "SensitiveCurrentPw123"
    secret_new = "SensitiveInvalidNoDigits"

    resp = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": secret_old, "newPassword": secret_new},
    )

    assert resp.status_code == 422
    assert secret_old not in resp.text
    assert secret_new not in resp.text


def test_old_token_rejected_and_new_token_accepted_after_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, _, user = _build_mode_a_app(monkeypatch)
    old_token = _make_old_token(user.id)
    old_headers = {"Authorization": f"Bearer {old_token}"}

    me_before = client.get("/api/v1/auth/me", headers=old_headers)
    assert me_before.status_code == 200

    change_resp = client.put(
        "/api/v1/auth/change-password",
        headers=old_headers,
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )
    assert change_resp.status_code == 200
    new_token = change_resp.json()["data"]["accessToken"]
    assert new_token != old_token
    new_headers = {"Authorization": f"Bearer {new_token}"}

    me_old = client.get("/api/v1/auth/me", headers=old_headers)
    assert me_old.status_code == 401
    assert_error(me_old.json(), "unauthorized")

    logout_old = client.post("/api/v1/auth/logout", headers=old_headers)
    assert logout_old.status_code == 401
    assert_error(logout_old.json(), "unauthorized")

    change_again_old = client.put(
        "/api/v1/auth/change-password",
        headers=old_headers,
        json={"currentPassword": "NewPassw0rd2", "newPassword": "ThirdPassw0rd3"},
    )
    assert change_again_old.status_code == 401
    assert_error(change_again_old.json(), "unauthorized")

    me_new = client.get("/api/v1/auth/me", headers=new_headers)
    assert me_new.status_code == 200
    assert_envelope(me_new.json(), ok=True)


def test_login_with_new_password_works_and_old_password_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, _, user = _build_mode_a_app(monkeypatch)
    token = _make_old_token(user.id)

    change_resp = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )
    assert change_resp.status_code == 200

    login_new = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "NewPassw0rd2"},
    )
    assert login_new.status_code == 200
    assert_envelope(login_new.json(), ok=True)

    login_old = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "OldPassw0rd1"},
    )
    assert login_old.status_code == 401
    assert_error(login_old.json(), "invalid-credentials")


def test_change_password_commit_error_returns_500_and_keeps_old_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, user = _build_mode_a_app(monkeypatch)
    token = _make_old_token(user.id)
    store.error_on_commit = RuntimeError("Simulated DB commit failure")

    resp = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )

    assert resp.status_code == 500
    body = resp.json()
    assert_error(body, "internal-error")
    assert "accessToken" not in resp.text
    assert store.rollback_count == 1
    assert user.password_changed_at is None

    store.error_on_commit = None
    login_old = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "OldPassw0rd1"},
    )
    assert login_old.status_code == 200

    login_new = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "NewPassw0rd2"},
    )
    assert login_new.status_code == 401
    assert_error(login_new.json(), "invalid-credentials")


def test_token_creation_failure_returns_500_and_keeps_old_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, user = _build_mode_a_app(monkeypatch)
    token = _make_old_token(user.id)
    real_create_access_token = password_service.create_access_token

    monkeypatch.setattr(
        password_service,
        "create_access_token",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("JWT signing error")),
    )

    resp = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )

    assert resp.status_code == 500
    assert_error(resp.json(), "internal-error")
    assert store.commit_count == 0
    assert store.rollback_count == 1
    assert user.password_changed_at is None

    monkeypatch.setattr(
        password_service,
        "create_access_token",
        real_create_access_token,
    )

    login_old = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "OldPassw0rd1"},
    )
    assert login_old.status_code == 200


def test_unknown_fields_cannot_modify_other_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, _, user = _build_mode_a_app(monkeypatch)
    original_email = user.email
    original_username = user.username
    original_streak = user.current_streak
    token = _make_old_token(user.id)

    resp = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "currentPassword": "OldPassw0rd1",
            "newPassword": "NewPassw0rd2",
            "email": "attacker@example.com",
            "username": "attacker_user",
            "passwordHash": "$argon2id$v=19$m=65536,t=3,p=4$injected",
            "currentStreak": 999,
        },
    )

    assert resp.status_code == 200
    assert user.email == original_email
    assert user.username == original_username
    assert user.current_streak == original_streak
    assert user.password_hash != "$argon2id$v=19$m=65536,t=3,p=4$injected"


def test_error_trace_id_matches_request_id_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client_b, _, _ = _build_mode_b_app()

    resp_400 = client_b.put(
        "/api/v1/auth/change-password",
        headers={"X-Request-Id": "req-400-trace"},
        json={"currentPassword": "WrongPassw0rd1", "newPassword": "NewPassw0rd2"},
    )
    assert resp_400.status_code == 400
    assert resp_400.headers.get("X-Request-Id") == "req-400-trace"
    assert resp_400.json()["error"]["traceId"] == "req-400-trace"

    resp_422 = client_b.put(
        "/api/v1/auth/change-password",
        headers={"X-Request-Id": "req-422-trace"},
        json={"currentPassword": "OldPassw0rd1", "newPassword": "short"},
    )
    assert resp_422.status_code == 422
    assert resp_422.headers.get("X-Request-Id") == "req-422-trace"
    assert resp_422.json()["error"]["traceId"] == "req-422-trace"

    _, client_a, _, _ = _build_mode_a_app(monkeypatch)
    resp_401 = client_a.put(
        "/api/v1/auth/change-password",
        headers={"X-Request-Id": "req-401-trace"},
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )
    assert resp_401.status_code == 401
    assert resp_401.headers.get("X-Request-Id") == "req-401-trace"
    assert resp_401.json()["error"]["traceId"] == "req-401-trace"


def test_change_password_responses_have_no_snake_case_keys() -> None:
    _, client, _, _ = _build_mode_b_app()

    resp_200 = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
    )
    assert resp_200.status_code == 200
    assert _has_snake_case_key(resp_200.json()) is False

    resp_400 = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": "WrongPassword1", "newPassword": "AnotherPassw0rd3"},
    )
    assert resp_400.status_code == 400
    assert _has_snake_case_key(resp_400.json()) is False

    resp_422 = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": "NewPassw0rd2", "newPassword": "short"},
    )
    assert resp_422.status_code == 422
    assert _has_snake_case_key(resp_422.json()) is False


def test_no_secrets_in_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, client, _, user = _build_mode_a_app(monkeypatch)
    old_pw = "OldPassw0rd1"
    new_pw = "NewPassw0rd2"
    token = _make_old_token(user.id)

    with caplog.at_level(logging.DEBUG):
        resp_ok = client.put(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"currentPassword": old_pw, "newPassword": new_pw},
        )
        new_token = resp_ok.json()["data"]["accessToken"]

        resp_fail = client.put(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {new_token}"},
            json={"currentPassword": "WrongAttemptPassword9", "newPassword": "ThirdPassw0rd3"},
        )

    assert resp_ok.status_code == 200
    assert resp_fail.status_code == 400

    combined_logs = " ".join(r.getMessage() for r in caplog.records)
    for sensitive in (
        old_pw,
        new_pw,
        "WrongAttemptPassword9",
        "ThirdPassw0rd3",
        user.password_hash,
        token,
        new_token,
    ):
        assert sensitive not in combined_logs

    for sensitive_pw in (old_pw, new_pw, "WrongAttemptPassword9", "ThirdPassw0rd3"):
        assert sensitive_pw not in resp_ok.text
        assert sensitive_pw not in resp_fail.text


def test_openapi_documents_change_password() -> None:
    app, _, _, _ = _build_mode_b_app()
    schema = app.openapi()

    path_item = schema["paths"].get("/api/v1/auth/change-password")
    assert path_item is not None
    assert "put" in path_item
    put_op = path_item["put"]

    assert put_op.get("tags") == ["auth"]
    assert isinstance(put_op.get("summary"), str) and put_op["summary"]
    assert put_op.get("security") is not None and len(put_op["security"]) > 0

    responses = put_op.get("responses", {})
    assert "200" in responses
    assert "400" in responses
    assert "401" in responses
    assert "422" in responses

    schema_200_ref = (
        responses["200"]["content"]["application/json"]["schema"].get("$ref", "")
    )
    assert "AuthResultDto" in schema_200_ref


def test_change_password_path_has_no_redirect() -> None:
    _, client, _, _ = _build_mode_b_app()

    resp = client.put(
        "/api/v1/auth/change-password",
        json={"currentPassword": "OldPassw0rd1", "newPassword": "NewPassw0rd2"},
        follow_redirects=False,
    )

    assert resp.status_code == 200
    assert resp.status_code != 307


def test_main_app_mounts_change_password_route() -> None:
    from app.main import app as main_app

    paths = main_app.openapi().get("paths", {})
    assert "/api/v1/auth/change-password" in paths
    assert "put" in paths["/api/v1/auth/change-password"]
