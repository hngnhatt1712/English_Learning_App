"""Unit tests for password_reset_service, mailer, and repository (T01-T20)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import smtplib
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, cast

import jwt as pyjwt
import pytest
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import Table

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.core.jwt import decode_access_token
from app.core.mailer import (
    ConsoleEmailSender,
    SmtpEmailSender,
    build_otp_email_body,
    get_email_sender,
)
from app.core.security import hash_password, verify_password
from app.models.password_reset_request import PasswordResetRequest
from app.schemas.password import (
    ForgotPasswordRequest,
    ResetPasswordRequest,
    VerifyOtpRequest,
)
from app.services import password_reset_service

FIXED_SECRET = "x" * 40
FIXED_PEPPER = "p" * 48


class FakeUser:
    """In-memory User double for password reset service tests."""

    def __init__(
        self,
        *,
        user_id: uuid.UUID | None = None,
        username: str = "learner_one",
        email: str = "learner@example.com",
        password_hash: str | None = None,
        selected_level_id: uuid.UUID | None = None,
        current_streak: int = 3,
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
        self.created_at = created_at or datetime(2026, 10, 1, 10, 0, 0, tzinfo=timezone.utc)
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


class FakeResetRecord:
    """In-memory PasswordResetRequest double."""

    def __init__(
        self,
        *,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
        otp_hash: str,
        otp_expires_at: datetime,
        created_at: datetime,
        attempts: int = 0,
        reset_token_hash: str | None = None,
        reset_token_expires_at: datetime | None = None,
        consumed_at: datetime | None = None,
    ) -> None:
        self.id = request_id
        self.user_id = user_id
        self.otp_hash = otp_hash
        self.otp_expires_at = otp_expires_at
        self.attempts = attempts
        self.reset_token_hash = reset_token_hash
        self.reset_token_expires_at = reset_token_expires_at
        self.consumed_at = consumed_at
        self.created_at = created_at

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "otp_hash": self.otp_hash,
            "otp_expires_at": self.otp_expires_at,
            "attempts": self.attempts,
            "reset_token_hash": self.reset_token_hash,
            "reset_token_expires_at": self.reset_token_expires_at,
            "consumed_at": self.consumed_at,
            "created_at": self.created_at,
        }

    def restore(self, snap: dict[str, Any]) -> None:
        self.id = snap["id"]
        self.user_id = snap["user_id"]
        self.otp_hash = snap["otp_hash"]
        self.otp_expires_at = snap["otp_expires_at"]
        self.attempts = snap["attempts"]
        self.reset_token_hash = snap["reset_token_hash"]
        self.reset_token_expires_at = snap["reset_token_expires_at"]
        self.consumed_at = snap["consumed_at"]
        self.created_at = snap["created_at"]


class InMemoryResetStore:
    """Shared state for FakeSession, FakeUserRepository, and FakePasswordResetRepository."""

    def __init__(self, users: list[FakeUser] | None = None) -> None:
        self.users: dict[uuid.UUID, FakeUser] = {u.id: u for u in (users or [])}
        self.requests: dict[uuid.UUID, FakeResetRecord] = {}
        self.error_on_commit: BaseException | None = None
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0


class FakeSession:
    """In-memory Session double with full snapshot rollback."""

    def __init__(self, store: InMemoryResetStore) -> None:
        self.store = store
        self._take_snapshots()

    def _take_snapshots(self) -> None:
        self._user_snaps = {uid: u.snapshot() for uid, u in self.store.users.items()}
        self._req_snaps = {rid: r.snapshot() for rid, r in self.store.requests.items()}

    def get(self, model: Any, pk: Any, **options: Any) -> FakeUser | None:
        return self.store.users.get(pk)

    def flush(self) -> None:
        self.store.flush_count += 1

    def commit(self) -> None:
        self.store.commit_count += 1
        if self.store.error_on_commit is not None:
            raise self.store.error_on_commit
        self._take_snapshots()

    def rollback(self) -> None:
        self.store.rollback_count += 1
        for uid in list(self.store.users.keys()):
            if uid not in self._user_snaps:
                del self.store.users[uid]
        for uid, snap in self._user_snaps.items():
            if uid in self.store.users:
                self.store.users[uid].restore(snap)

        for rid in list(self.store.requests.keys()):
            if rid not in self._req_snaps:
                del self.store.requests[rid]
        for rid, snap in self._req_snaps.items():
            if rid in self.store.requests:
                self.store.requests[rid].restore(snap)
            else:
                self.store.requests[rid] = FakeResetRecord(
                    request_id=snap["id"],
                    user_id=snap["user_id"],
                    otp_hash=snap["otp_hash"],
                    otp_expires_at=snap["otp_expires_at"],
                    created_at=snap["created_at"],
                    attempts=snap["attempts"],
                    reset_token_hash=snap["reset_token_hash"],
                    reset_token_expires_at=snap["reset_token_expires_at"],
                    consumed_at=snap["consumed_at"],
                )


class FakeUserRepository:
    """In-memory UserRepository double."""

    def __init__(self, store: InMemoryResetStore) -> None:
        self.store = store

    def get_by_email(self, email: str) -> FakeUser | None:
        norm = email.strip().lower()
        for u in self.store.users.values():
            if u.email.lower() == norm:
                return u
        return None

    def get_by_id(self, user_id: uuid.UUID) -> FakeUser | None:
        return self.store.users.get(user_id)

    def get_for_update(self, user_id: uuid.UUID) -> FakeUser | None:
        return self.store.users.get(user_id)


class FakePasswordResetRepository:
    """In-memory PasswordResetRepository double matching SQL semantics."""

    def __init__(self, store: InMemoryResetStore) -> None:
        self.store = store

    def count_recent_by_user(self, user_id: uuid.UUID, since: datetime) -> int:
        return sum(
            1
            for r in self.store.requests.values()
            if r.user_id == user_id and r.created_at >= since
        )

    def get_latest_by_user(self, user_id: uuid.UUID) -> FakeResetRecord | None:
        candidates = [r for r in self.store.requests.values() if r.user_id == user_id]
        if not candidates:
            return None
        candidates.sort(key=lambda r: (r.created_at, str(r.id)), reverse=True)
        return candidates[0]

    def consume_all_open_for_user(self, user_id: uuid.UUID, now: datetime) -> int:
        count = 0
        for r in self.store.requests.values():
            if r.user_id == user_id and r.consumed_at is None:
                r.consumed_at = now
                count += 1
        return count

    def create_request(
        self,
        *,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
        otp_hash: str,
        otp_expires_at: datetime,
        created_at: datetime,
    ) -> FakeResetRecord:
        rec = FakeResetRecord(
            request_id=request_id,
            user_id=user_id,
            otp_hash=otp_hash,
            otp_expires_at=otp_expires_at,
            created_at=created_at,
        )
        self.store.requests[request_id] = rec
        self.store.flush_count += 1
        return rec

    def get_latest_open_for_update(
        self,
        user_id: uuid.UUID,
        now: datetime,
    ) -> FakeResetRecord | None:
        candidates = [
            r
            for r in self.store.requests.values()
            if r.user_id == user_id and r.consumed_at is None and r.otp_expires_at > now
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda r: (r.created_at, str(r.id)), reverse=True)
        return candidates[0]

    def consume_reset_token_atomic(
        self,
        reset_token_hash: str,
        now: datetime,
    ) -> uuid.UUID | None:
        for r in self.store.requests.values():
            if (
                r.reset_token_hash == reset_token_hash
                and r.consumed_at is None
                and r.reset_token_expires_at is not None
                and r.reset_token_expires_at > now
            ):
                r.consumed_at = now
                return r.user_id
        return None

    def find_reset_token_user(self, token_hash: str, now: datetime) -> uuid.UUID | None:
        for request in self.store.requests.values():
            if (request.reset_token_hash == token_hash and request.consumed_at is None
                    and request.reset_token_expires_at is not None and request.reset_token_expires_at > now):
                return request.user_id
        return None


class RecordingEmailSender:
    """Captures sent `(to_email, otp)` tuples without logging secrets."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_otp_email(self, to_email: str, otp: str) -> None:
        self.sent.append((to_email, otp))


@pytest.fixture(autouse=True)
def _configure_pepper_and_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PASSWORD_RESET_PEPPER", FIXED_PEPPER)
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: FIXED_SECRET)


def test_t01_forgot_existing_email_creates_hashed_request_and_sends_email() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    now = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    result = password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email="  LEARNER@example.com "),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=now,
    )

    assert result.retry_after_seconds == 60
    assert len(sender.sent) == 1
    sent_to, sent_otp = sender.sent[0]
    assert sent_to == "learner@example.com"
    assert len(sent_otp) == 6 and sent_otp.isdigit()

    assert len(store.requests) == 1
    req = next(iter(store.requests.values()))
    assert req.otp_hash != sent_otp
    expected_hmac = hmac.new(
        FIXED_PEPPER.encode("utf-8"),
        f"{req.id}:{sent_otp}".encode(),
        hashlib.sha256,
    ).hexdigest()
    assert req.otp_hash == expected_hmac
    assert req.otp_expires_at == now + timedelta(seconds=600)
    assert store.commit_count == 1


def test_t02_forgot_nonexistent_email_returns_identical_response_without_side_effects() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    now = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    res_missing = password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email="nobody@example.com"),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=now,
    )
    assert len(store.requests) == 0
    assert len(sender.sent) == 0
    assert store.commit_count == 0

    res_existing = password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email="learner@example.com"),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=now,
    )
    assert res_missing.model_dump(by_alias=True) == res_existing.model_dump(by_alias=True)


def test_t03_forgot_within_60s_cooldown_is_silently_ignored() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    res1 = password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    res2 = password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(seconds=59),
    )

    assert res1.model_dump(by_alias=True) == res2.model_dump(by_alias=True)
    assert len(store.requests) == 1
    assert len(sender.sent) == 1
    assert store.commit_count == 1


def test_t04_forgot_exceeding_hourly_limit_is_silently_ignored() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    for i in range(5):
        password_reset_service.request_reset(
            session,  # type: ignore[arg-type]
            ForgotPasswordRequest(email=user.email),
            email_sender=sender,
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(minutes=i * 2),
        )

    assert len(sender.sent) == 5
    assert len(store.requests) == 5

    res6 = password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(minutes=20),
    )
    assert res6.retry_after_seconds == 60
    assert len(sender.sent) == 5
    assert len(store.requests) == 5


def test_t05_new_forgot_consumes_previous_open_requests() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(seconds=61)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    first_req = next(iter(store.requests.values()))
    assert first_req.consumed_at is None

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t1,
    )
    assert first_req.consumed_at == t1
    open_reqs = [r for r in store.requests.values() if r.consumed_at is None]
    assert len(open_reqs) == 1
    assert open_reqs[0].id != first_req.id


def test_t06_generate_otp_is_6_digits_and_zero_padded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.password_reset_service.secrets.randbelow", lambda _n: 7)
    otp = password_reset_service.generate_otp()
    assert otp == "000007"
    assert len(otp) == 6
    assert otp.isdigit()


def test_t07_verify_valid_otp_returns_reset_token_stores_sha256_and_prevents_reuse() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    req = next(iter(store.requests.values()))

    verify_res = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(seconds=10),
    )

    assert verify_res.expires_in_seconds == 600
    assert verify_res.reset_token
    expected_token_hash = hashlib.sha256(verify_res.reset_token.encode("utf-8")).hexdigest()
    assert req.reset_token_hash == expected_token_hash
    assert req.reset_token_hash != verify_res.reset_token
    assert req.otp_expires_at == t0 + timedelta(seconds=10)

    # Reusing the same OTP a second time must fail with 400 invalid_otp
    with pytest.raises(AppError) as exc_info:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp=otp),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=11),
        )
    assert exc_info.value.status_code == 400
    assert exc_info.value.type == "invalid_otp"


def test_t08_verify_wrong_otp_raises_400_and_increments_attempts_and_commits() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    wrong_otp = "999999" if otp != "999999" else "000000"
    req = next(iter(store.requests.values()))
    commits_before = store.commit_count

    with pytest.raises(AppError) as exc_info:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp=wrong_otp),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=5),
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.type == "invalid_otp"
    assert req.attempts == 1
    assert store.commit_count == commits_before + 1


def test_t09_verify_when_attempts_reached_5_rejects_even_correct_otp() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    req = next(iter(store.requests.values()))
    req.attempts = 5

    with pytest.raises(AppError) as exc_info:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp=otp),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=5),
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.type == "invalid_otp"
    assert req.attempts == 5


def test_t10_verify_expired_otp_raises_400_invalid_otp() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]

    with pytest.raises(AppError) as exc_info:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp=otp),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=601),
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.type == "invalid_otp"


def test_t11_verify_nonexistent_email_or_no_open_request_matches_t08_error() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(AppError) as exc_no_user:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email="missing@example.com", otp="123456"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0,
        )

    with pytest.raises(AppError) as exc_no_req:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp="123456"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0,
        )

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    wrong_otp = "999999" if otp != "999999" else "000000"

    with pytest.raises(AppError) as exc_wrong_otp:
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp=wrong_otp),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=5),
        )

    for exc in (exc_no_user.value, exc_no_req.value):
        assert exc.status_code == exc_wrong_otp.value.status_code == 400
        assert exc.type == exc_wrong_otp.value.type == "invalid_otp"
        assert exc.detail == exc_wrong_otp.value.detail


def test_t12_reset_valid_token_updates_password_changed_at_and_consumes_requests() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    verify_res = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(seconds=10),
    )

    # Also insert another open request to verify consume_all_open_for_user
    extra_req = r_repo.create_request(
        request_id=uuid.uuid4(),
        user_id=user.id,
        otp_hash="a" * 64,
        otp_expires_at=t0 + timedelta(minutes=10),
        created_at=t0 + timedelta(seconds=15),
    )

    reset_time = t0 + timedelta(seconds=30)
    password_reset_service.reset_password(
        session,  # type: ignore[arg-type]
        ResetPasswordRequest(reset_token=verify_res.reset_token, new_password="BrandNewPassword1"),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=reset_time,
    )

    assert verify_password("BrandNewPassword1", user.password_hash) is True
    assert verify_password("OldPassw0rd1", user.password_hash) is False
    assert user.password_changed_at == reset_time
    assert extra_req.consumed_at == reset_time
    assert all(r.consumed_at is not None for r in store.requests.values())


def test_t13_reset_invalid_expired_or_reused_token_raises_400_invalid_reset_token() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    # Wrong token
    with pytest.raises(AppError) as exc_wrong:
        password_reset_service.reset_password(
            session,  # type: ignore[arg-type]
            ResetPasswordRequest(reset_token="nonexistent-token-value", new_password="BrandNewPassword1"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0,
        )
    assert exc_wrong.value.status_code == 400
    assert exc_wrong.value.type == "invalid_reset_token"

    # Expired token
    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp1 = sender.sent[0]
    verify1 = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp1),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(seconds=5),
    )

    with pytest.raises(AppError) as exc_expired:
        password_reset_service.reset_password(
            session,  # type: ignore[arg-type]
            ResetPasswordRequest(reset_token=verify1.reset_token, new_password="BrandNewPassword1"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=610),
        )
    assert exc_expired.value.status_code == 400
    assert exc_expired.value.type == "invalid_reset_token"

    # Valid reset, then reuse same token
    t2 = t0 + timedelta(minutes=15)
    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t2,
    )
    _, otp2 = sender.sent[-1]
    verify2 = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp2),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t2 + timedelta(seconds=5),
    )
    password_reset_service.reset_password(
        session,  # type: ignore[arg-type]
        ResetPasswordRequest(reset_token=verify2.reset_token, new_password="BrandNewPassword1"),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t2 + timedelta(seconds=10),
    )

    with pytest.raises(AppError) as exc_reused:
        password_reset_service.reset_password(
            session,  # type: ignore[arg-type]
            ResetPasswordRequest(reset_token=verify2.reset_token, new_password="AnotherPassword2"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t2 + timedelta(seconds=15),
        )
    assert exc_reused.value.status_code == 400
    assert exc_reused.value.type == "invalid_reset_token"


def test_t15_db_commit_failure_during_reset_rolls_back_all_changes() -> None:
    user = FakeUser(email="learner@example.com")
    original_hash = user.password_hash
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    verify_res = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(seconds=5),
    )
    req = next(iter(store.requests.values()))

    store.error_on_commit = RuntimeError("DB commit failed mid-reset")
    with pytest.raises(RuntimeError, match="DB commit failed mid-reset"):
        password_reset_service.reset_password(
            session,  # type: ignore[arg-type]
            ResetPasswordRequest(reset_token=verify_res.reset_token, new_password="BrandNewPassword1"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=10),
        )

    assert store.rollback_count == 1
    assert user.password_hash == original_hash
    assert user.password_changed_at is None
    assert req.consumed_at is None


def test_t16_reset_token_is_opaque_and_jwt_access_token_is_rejected() -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0,
    )
    _, otp = sender.sent[0]
    verify_res = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t0 + timedelta(seconds=5),
    )

    with pytest.raises(pyjwt.PyJWTError):
        decode_access_token(verify_res.reset_token)

    jwt_access_token = pyjwt.encode(
        {
            "sub": str(user.id),
            "iat": int(t0.timestamp()),
            "exp": int((t0 + timedelta(days=7)).timestamp()),
        },
        FIXED_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(AppError) as exc_jwt:
        password_reset_service.reset_password(
            session,  # type: ignore[arg-type]
            ResetPasswordRequest(reset_token=jwt_access_token, new_password="BrandNewPassword1"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0 + timedelta(seconds=10),
        )
    assert exc_jwt.value.status_code == 400
    assert exc_jwt.value.type == "invalid_reset_token"


def test_t17_access_token_issued_before_reset_password_is_rejected_by_get_current_user(monkeypatch) -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()

    t_token = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)
    class VerificationClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(t_token.timestamp(), tz)

    monkeypatch.setattr(pyjwt.api_jwt, "datetime", VerificationClock)
    old_access_token = pyjwt.encode(
        {
            "sub": str(user.id),
            "iat": int(t_token.timestamp()),
            "av": 0,
            "exp": int((t_token + timedelta(days=7)).timestamp()),
        },
        FIXED_SECRET,
        algorithm="HS256",
    )

    # Before reset, old_access_token is accepted by get_current_user
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=old_access_token)
    authed_user = get_current_user(credentials=creds, db=session)  # type: ignore[arg-type]
    assert authed_user.id == user.id

    t_reset = t_token + timedelta(seconds=5)
    password_reset_service.request_reset(
        session,  # type: ignore[arg-type]
        ForgotPasswordRequest(email=user.email),
        email_sender=sender,
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t_token + timedelta(seconds=1),
    )
    _, otp = sender.sent[0]
    verify_res = password_reset_service.verify_otp(
        session,  # type: ignore[arg-type]
        VerifyOtpRequest(email=user.email, otp=otp),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t_token + timedelta(seconds=2),
    )
    password_reset_service.reset_password(
        session,  # type: ignore[arg-type]
        ResetPasswordRequest(reset_token=verify_res.reset_token, new_password="BrandNewPassword1"),
        user_repo=u_repo,  # type: ignore[arg-type]
        reset_repo=r_repo,  # type: ignore[arg-type]
        now=t_reset,
    )

    with pytest.raises(AppError) as exc_info:
        get_current_user(credentials=creds, db=session)  # type: ignore[arg-type]
    assert exc_info.value.status_code == 401
    assert exc_info.value.type == "unauthorized"


def test_t18_smtp_failure_still_succeeds_and_logs_without_email_or_otp(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _failing_smtp(*_args: Any, **_kwargs: Any) -> Any:
        raise smtplib.SMTPException("SMTP connection refused by peer")

    monkeypatch.setattr("app.core.mailer.smtplib.SMTP", _failing_smtp)
    smtp_sender = SmtpEmailSender(
        host="smtp.example.test",
        port=587,
        from_email="noreply@example.test",
    )

    user = FakeUser(email="secret_user@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    t0 = datetime(2026, 11, 9, 10, 0, 0, tzinfo=timezone.utc)

    monkeypatch.setattr("app.services.password_reset_service.secrets.randbelow", lambda _n: 424242)

    with caplog.at_level(logging.DEBUG):
        res = password_reset_service.request_reset(
            session,  # type: ignore[arg-type]
            ForgotPasswordRequest(email=user.email),
            email_sender=smtp_sender,
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
            now=t0,
        )

    assert res.retry_after_seconds == 60
    combined_logs = " ".join(r.getMessage() for r in caplog.records)
    assert "email_send_failed" in combined_logs
    assert "secret_user@example.com" not in combined_logs
    assert "424242" not in combined_logs


def test_t19_console_email_sender_dev_only_and_blocked_in_prod(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with pytest.raises(RuntimeError):
        ConsoleEmailSender(environment="production", email_backend="console")

    with pytest.raises(RuntimeError):
        ConsoleEmailSender(environment="prod", email_backend="console")

    with pytest.raises(RuntimeError):
        ConsoleEmailSender(environment="dev", email_backend="smtp")

    with caplog.at_level(logging.INFO):
        sender = ConsoleEmailSender(environment="dev", email_backend="console")
        sender.send_otp_email("dev_target@example.com", "135790")

    messages = "\n".join(r.getMessage() for r in caplog.records)
    assert "console_email_sender_active_dev_only" in messages
    assert "135790" in messages
    assert "dev_target@example.com" not in messages
    assert "http://" not in messages and "https://" not in messages
    body = build_otp_email_body("135790", ttl_minutes=10)
    assert "http" not in body


def test_t20_missing_or_short_pepper_raises_runtime_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = FakeUser(email="learner@example.com")
    store = InMemoryResetStore([user])
    session = FakeSession(store)
    u_repo = FakeUserRepository(store)
    r_repo = FakePasswordResetRepository(store)
    sender = RecordingEmailSender()

    monkeypatch.setattr(settings, "PASSWORD_RESET_PEPPER", "")
    with pytest.raises(RuntimeError, match="PASSWORD_RESET_PEPPER"):
        password_reset_service.request_reset(
            session,  # type: ignore[arg-type]
            ForgotPasswordRequest(email=user.email),
            email_sender=sender,
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(settings, "PASSWORD_RESET_PEPPER", "short_pepper_only_20")
    with pytest.raises(RuntimeError, match="PASSWORD_RESET_PEPPER"):
        password_reset_service.verify_otp(
            session,  # type: ignore[arg-type]
            VerifyOtpRequest(email=user.email, otp="123456"),
            user_repo=u_repo,  # type: ignore[arg-type]
            reset_repo=r_repo,  # type: ignore[arg-type]
        )


def test_model_password_reset_request_table_and_indexes() -> None:
    table = cast(Table, PasswordResetRequest.__table__)
    assert table.name == "password_reset_requests"
    col_names = set(table.columns.keys())
    assert col_names == {
        "id",
        "user_id",
        "otp_hash",
        "otp_expires_at",
        "attempts",
        "reset_token_hash",
        "reset_token_expires_at",
        "consumed_at",
        "created_at",
    }
    index_names = {idx.name for idx in table.indexes}
    assert "ix_password_reset_requests_user_id_created_at" in index_names
    assert "ix_password_reset_requests_reset_token_hash" in index_names
    fks = list(table.columns["user_id"].foreign_keys)
    assert len(fks) == 1
    assert fks[0].target_fullname == "users.id"
    assert fks[0].ondelete == "CASCADE"


def test_get_email_sender_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "EMAIL_BACKEND", "console")
    monkeypatch.setattr(settings, "ENV", "dev")  # Not whatever backend/.env says.
    sender = get_email_sender()
    assert isinstance(sender, ConsoleEmailSender)

    monkeypatch.setattr(settings, "ENV", "production")
    with pytest.raises(RuntimeError, match="forbidden outside console dev mode"):
        get_email_sender()

    monkeypatch.setattr(settings, "EMAIL_BACKEND", "invalid_backend")
    with pytest.raises(RuntimeError, match="Unsupported EMAIL_BACKEND"):
        get_email_sender()
