"""API contract tests for forgot-password, verify-otp, and reset-password (contract 7.2; T01-T23)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import smtplib
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt as pyjwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import auth
from app.core.config import settings
from app.core.errors import register_handlers
from app.core.jwt import decode_access_token
from app.core.mailer import SmtpEmailSender, get_email_sender
from app.core.security import verify_password
from app.database.session import get_db
from app.services import auth_service, password_reset_service
from tests.conftest import assert_envelope, assert_error
from tests.test_password_reset_service import (
    FIXED_PEPPER,
    FIXED_SECRET,
    FakePasswordResetRepository,
    FakeSession,
    FakeUser,
    FakeUserRepository,
    InMemoryResetStore,
    RecordingEmailSender,
)


@pytest.fixture(autouse=True)
def _configure_pepper_and_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PASSWORD_RESET_PEPPER", FIXED_PEPPER)
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: FIXED_SECRET)


def _build_app(
    monkeypatch: pytest.MonkeyPatch,
    initial_user: FakeUser | None = None,
    email_sender: Any = None,
) -> tuple[FastAPI, TestClient, InMemoryResetStore, FakeUser, RecordingEmailSender]:
    user = initial_user or FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    sender = email_sender if email_sender is not None else RecordingEmailSender()

    def _u_repo_factory(_session: Any = None) -> FakeUserRepository:
        return FakeUserRepository(store)

    def _r_repo_factory(_session: Any = None) -> FakePasswordResetRepository:
        return FakePasswordResetRepository(store)

    monkeypatch.setattr(auth_service, "UserRepository", _u_repo_factory)
    monkeypatch.setattr(password_reset_service, "UserRepository", _u_repo_factory)
    monkeypatch.setattr(password_reset_service, "PasswordResetRepository", _r_repo_factory)

    app = FastAPI()
    register_handlers(app)
    app.include_router(auth.router, prefix="/api/v1")

    def _override_db():
        yield FakeSession(store)

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_email_sender] = lambda: sender
    client = TestClient(app, raise_server_exceptions=False)
    return app, client, store, user, sender


def _has_snake_case_key(obj: Any, *, ignore_error_type: bool = True) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and "_" in k:
                return True
            if k == "type" and ignore_error_type and isinstance(v, str):
                continue
            if _has_snake_case_key(v, ignore_error_type=ignore_error_type):
                return True
    elif isinstance(obj, list):
        for item in obj:
            if _has_snake_case_key(item, ignore_error_type=ignore_error_type):
                return True
    return False


def test_t01_t02_api_forgot_existing_and_nonexistent_return_identical_200(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, user, sender = _build_app(monkeypatch)

    resp_missing = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "unknown@example.com"},
    )
    assert resp_missing.status_code == 200
    body_missing = resp_missing.json()
    assert_envelope(body_missing, ok=True)
    assert body_missing["data"] == {"retryAfterSeconds": 60}
    assert len(store.requests) == 0
    assert len(sender.sent) == 0

    resp_existing = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": user.email},
    )
    assert resp_existing.status_code == 200
    body_existing = resp_existing.json()
    assert_envelope(body_existing, ok=True)
    assert body_existing == body_missing
    assert len(store.requests) == 1
    assert len(sender.sent) == 1

    _, otp = sender.sent[0]
    req = next(iter(store.requests.values()))
    assert req.otp_hash != otp
    expected_hmac = hmac.new(
        FIXED_PEPPER.encode("utf-8"),
        f"{req.id}:{otp}".encode(),
        hashlib.sha256,
    ).hexdigest()
    assert req.otp_hash == expected_hmac


def test_t03_t04_t05_api_forgot_cooldown_hourly_limit_and_consume_previous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, user, sender = _build_app(monkeypatch)
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
    current_time = t0
    monkeypatch.setattr(password_reset_service, "_now", lambda: current_time)

    # First request
    r1 = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert r1.status_code == 200
    first_req = next(iter(store.requests.values()))
    assert first_req.consumed_at is None

    # T03: within 60s cooldown -> ignored silently, same response
    current_time = t0 + timedelta(seconds=30)
    r_cooldown = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert r_cooldown.status_code == 200
    assert r_cooldown.json() == r1.json()
    assert len(sender.sent) == 1

    # T05: after cooldown -> consumes first request and creates new one
    current_time = t0 + timedelta(seconds=61)
    r2 = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert r2.status_code == 200
    assert first_req.consumed_at == current_time
    assert len(sender.sent) == 2

    # T04: up to 5 requests in an hour, 6th is silently ignored
    for i in range(3, 6):
        current_time = t0 + timedelta(minutes=i * 2)
        resp_i = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
        assert resp_i.status_code == 200
    assert len(sender.sent) == 5

    current_time = t0 + timedelta(minutes=20)
    r6 = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert r6.status_code == 200
    assert r6.json() == r1.json()
    assert len(sender.sent) == 5


def test_t07_t08_t09_t10_t11_api_verify_otp_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, user, sender = _build_app(monkeypatch)
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
    current_time = t0
    monkeypatch.setattr(password_reset_service, "_now", lambda: current_time)

    # T11: verify when no open request or nonexistent email
    resp_no_user = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": "missing@example.com", "otp": "123456"},
    )
    resp_no_req = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": "123456"},
    )
    assert resp_no_user.status_code == 400
    assert resp_no_req.status_code == 400
    assert_error(resp_no_user.json(), "invalid_otp")
    assert_error(resp_no_req.json(), "invalid_otp")

    # Request OTP
    client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    _, otp = sender.sent[0]
    wrong_otp = "999999" if otp != "999999" else "000000"
    req = next(iter(store.requests.values()))

    # T08: wrong OTP increments attempts and returns 400 invalid_otp
    current_time = t0 + timedelta(seconds=5)
    resp_wrong = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": wrong_otp},
    )
    assert resp_wrong.status_code == 400
    assert_error(resp_wrong.json(), "invalid_otp")
    assert req.attempts == 1

    # T11 parity: message and error.detail match across no_user, no_req, and wrong_otp
    for b in (resp_no_user.json(), resp_no_req.json()):
        assert b["message"] == resp_wrong.json()["message"]
        assert b["error"]["type"] == resp_wrong.json()["error"]["type"] == "invalid_otp"
        assert b["error"]["detail"] == resp_wrong.json()["error"]["detail"]

    # T07: valid OTP returns resetToken and stores sha256(resetToken)
    current_time = t0 + timedelta(seconds=10)
    resp_ok = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": otp},
    )
    assert resp_ok.status_code == 200
    body_ok = resp_ok.json()
    assert_envelope(body_ok, ok=True)
    reset_token = body_ok["data"]["resetToken"]
    assert body_ok["data"]["expiresInSeconds"] == 600
    assert req.reset_token_hash == hashlib.sha256(reset_token.encode("utf-8")).hexdigest()

    # T07 reuse: same OTP cannot be verified a second time
    current_time = t0 + timedelta(seconds=11)
    resp_reuse_otp = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": otp},
    )
    assert resp_reuse_otp.status_code == 400
    assert_error(resp_reuse_otp.json(), "invalid_otp")


def test_t12_t13_t14_t15_t16_t17_api_reset_password_and_token_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, store, user, sender = _build_app(monkeypatch)
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
    current_time = t0
    class VerificationClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(current_time.timestamp(), tz)

    monkeypatch.setattr(pyjwt.api_jwt, "datetime", VerificationClock)
    monkeypatch.setattr("app.core.jwt.datetime", VerificationClock)
    monkeypatch.setattr(password_reset_service, "_now", lambda: current_time)

    # Issue an access token BEFORE reset
    old_access_token = pyjwt.encode(
        {
            "sub": str(user.id),
            "iat": int(t0.timestamp()),
            "av": 0,
            "exp": int((t0 + timedelta(days=7)).timestamp()),
        },
        FIXED_SECRET,
        algorithm="HS256",
    )
    me_before = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {old_access_token}"},
    )
    assert me_before.status_code == 200

    # Request & verify OTP
    current_time = t0 + timedelta(seconds=2)
    client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    _, otp = sender.sent[0]
    current_time = t0 + timedelta(seconds=4)
    verify_resp = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": otp},
    )
    reset_token = verify_resp.json()["data"]["resetToken"]

    # T16: resetToken is opaque (not JWT), and passing JWT accessToken fails with 400 invalid_reset_token
    with pytest.raises(pyjwt.PyJWTError):
        decode_access_token(reset_token)

    resp_jwt_as_reset = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": old_access_token, "newPassword": "BrandNewPassword1"},
    )
    assert resp_jwt_as_reset.status_code == 400
    assert_error(resp_jwt_as_reset.json(), "invalid_reset_token")

    # T14: invalid newPassword returns 422 and does NOT consume resetToken
    resp_bad_pw = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": reset_token, "newPassword": "short"},
    )
    assert resp_bad_pw.status_code == 422
    assert_error(resp_bad_pw.json(), "validation-error")

    # T15: DB commit failure mid-reset rolls back and does not consume resetToken
    current_time = t0 + timedelta(seconds=8)
    store.error_on_commit = RuntimeError("Simulated commit failure")
    resp_500 = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": reset_token, "newPassword": "BrandNewPassword1"},
    )
    assert resp_500.status_code == 500
    assert_error(resp_500.json(), "internal-error")
    assert verify_password("OldPassw0rd1", user.password_hash) is True
    store.error_on_commit = None

    # T12: valid reset succeeds with the still-unconsumed resetToken
    current_time = t0 + timedelta(seconds=10)
    resp_reset = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": reset_token, "newPassword": "BrandNewPassword1"},
    )
    assert resp_reset.status_code == 200
    body_reset = resp_reset.json()
    assert_envelope(body_reset, ok=True)
    assert body_reset["data"] is None
    assert verify_password("BrandNewPassword1", user.password_hash) is True
    assert verify_password("OldPassw0rd1", user.password_hash) is False
    assert user.password_changed_at == current_time

    # T13: reusing resetToken after successful reset returns 400 invalid_reset_token
    current_time = t0 + timedelta(seconds=12)
    resp_reuse = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": reset_token, "newPassword": "AnotherPassword2"},
    )
    assert resp_reuse.status_code == 400
    assert_error(resp_reuse.json(), "invalid_reset_token")

    # T17: old accessToken is now rejected by GET /api/v1/auth/me with 401 unauthorized
    me_after = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {old_access_token}"},
    )
    assert me_after.status_code == 401
    assert_error(me_after.json(), "unauthorized")

    # Login with old password fails, login with new password succeeds
    login_old = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "OldPassw0rd1"},
    )
    assert login_old.status_code == 401
    assert_error(login_old.json(), "invalid-credentials")

    login_new = client.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "BrandNewPassword1"},
    )
    assert login_new.status_code == 200
    assert_envelope(login_new.json(), ok=True)


def test_t18_t19_api_smtp_failure_and_no_secret_leak_in_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _failing_smtp(*_args: Any, **_kwargs: Any) -> Any:
        raise smtplib.SMTPException("Simulated SMTP error")

    monkeypatch.setattr("app.core.mailer.smtplib.SMTP", _failing_smtp)
    smtp_sender = SmtpEmailSender(
        host="smtp.example.test",
        port=587,
        from_email="noreply@example.test",
    )
    _, client, _, user, _ = _build_app(monkeypatch, email_sender=smtp_sender)
    monkeypatch.setattr("app.services.password_reset_service.secrets.randbelow", lambda _n: 654321)

    with caplog.at_level(logging.DEBUG):
        resp_forgot = client.post(
            "/api/v1/auth/forgot-password",
            json={"email": user.email},
        )
        assert resp_forgot.status_code == 200

        resp_verify = client.post(
            "/api/v1/auth/forgot-password/verify-otp",
            json={"email": user.email, "otp": "654321"},
        )
        assert resp_verify.status_code == 200
        reset_token = resp_verify.json()["data"]["resetToken"]

        resp_reset = client.post(
            "/api/v1/auth/reset-password",
            json={"resetToken": reset_token, "newPassword": "SuperSecretPassword9"},
        )
        assert resp_reset.status_code == 200

    combined_logs = " ".join(r.getMessage() for r in caplog.records)
    for secret_val in (
        "654321",
        reset_token,
        "SuperSecretPassword9",
        FIXED_PEPPER,
        user.email,
        user.password_hash,
    ):
        assert secret_val not in combined_logs


def test_t21_t22_t23_public_access_validation_and_error_envelopes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, client, _, user, _ = _build_app(monkeypatch)

    # T21: All 3 endpoints work without Authorization header (none return 401)
    r_forgot = client.post("/api/v1/auth/forgot-password", json={"email": user.email})
    assert r_forgot.status_code == 200

    r_verify = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": "000000"},
    )
    assert r_verify.status_code == 400
    assert_error(r_verify.json(), "invalid_otp")

    r_reset = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": "invalid-token", "newPassword": "ValidPassword1"},
    )
    assert r_reset.status_code == 400
    assert_error(r_reset.json(), "invalid_reset_token")

    # T23: 400 responses have status=False, message, data=None, error.type, and camelCase keys
    for resp_400 in (r_verify, r_reset):
        body = resp_400.json()
        assert body["status"] is False
        assert isinstance(body["message"], str) and body["message"]
        assert body["data"] is None
        assert _has_snake_case_key(body) is False

    # T22: invalid email / OTP / password formats -> 422 validation-error
    bad_forgot = client.post("/api/v1/auth/forgot-password", json={"email": "not-an-email"})
    assert bad_forgot.status_code == 422
    assert_error(bad_forgot.json(), "validation-error")

    bad_otp_alpha = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": "12ab56"},
    )
    assert bad_otp_alpha.status_code == 422
    assert_error(bad_otp_alpha.json(), "validation-error")

    bad_otp_len = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": user.email, "otp": "12345"},
    )
    assert bad_otp_len.status_code == 422
    assert_error(bad_otp_len.json(), "validation-error")

    bad_pw_no_digit = client.post(
        "/api/v1/auth/reset-password",
        json={"resetToken": "tok", "newPassword": "OnlyLettersPassword"},
    )
    assert bad_pw_no_digit.status_code == 422
    assert_error(bad_pw_no_digit.json(), "validation-error")


def test_openapi_documents_three_public_password_reset_routes() -> None:
    from app.main import app as main_app

    paths = main_app.openapi().get("paths", {})
    for path in (
        "/api/v1/auth/forgot-password",
        "/api/v1/auth/forgot-password/verify-otp",
        "/api/v1/auth/reset-password",
    ):
        assert path in paths
        assert "post" in paths[path]
        post_op = paths[path]["post"]
        assert post_op.get("tags") == ["auth"]
        assert not post_op.get("security")
