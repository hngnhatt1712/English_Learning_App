"""Unit tests for password_service.change_password (contract 4.1, 7.2; D-03 to D-08)."""
from __future__ import annotations

import logging
import uuid
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from typing import Any

import jwt as pyjwt
import pytest

from app.core.errors import AppError
from app.core.jwt import decode_access_token
from app.core.security import hash_password, verify_password
from app.schemas.password import ChangePasswordRequest
from app.services import password_service

FIXED_SECRET = "x" * 40


class FakeUser:
    """In-memory User double for service tests."""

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


class FakeSession:
    """In-memory Session double tracking commit, rollback, and flush counts."""

    def __init__(self, *, error_on_commit: Exception | None = None) -> None:
        self.error_on_commit = error_on_commit
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0

    no_autoflush = nullcontext()

    def refresh(self, user, *, with_for_update=False):
        """No concurrent writer in this unit double; PostgreSQL tests verify refresh/lock."""

    def commit(self) -> None:
        self.commit_count += 1
        if self.error_on_commit is not None:
            raise self.error_on_commit

    def rollback(self) -> None:
        self.rollback_count += 1

    def flush(self) -> None:
        self.flush_count += 1


@pytest.fixture(autouse=True)
def _mock_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.core.jwt._get_secret", lambda: FIXED_SECRET)


def _valid_request(
    current_password: str = "OldPassw0rd1",
    new_password: str = "NewPassw0rd2",
) -> ChangePasswordRequest:
    return ChangePasswordRequest(
        current_password=current_password,
        new_password=new_password,
    )


def test_change_password_sets_new_hash_and_changed_at() -> None:
    session = FakeSession()
    user = FakeUser()
    now = datetime.now(timezone.utc)

    password_service.change_password(session, user, _valid_request(), now=now)

    assert user.password_hash.startswith("$argon2")
    assert verify_password("NewPassw0rd2", user.password_hash) is True
    assert verify_password("OldPassw0rd1", user.password_hash) is False
    assert user.password_changed_at == now
    assert user.password_changed_at is not None and user.password_changed_at.tzinfo == timezone.utc


def test_change_password_returns_auth_result() -> None:
    session = FakeSession()
    user = FakeUser()
    now = datetime.now(timezone.utc)

    result = password_service.change_password(session, user, _valid_request(), now=now)

    assert result.token_type == "Bearer"
    assert result.expires_in == 604800
    assert isinstance(result.access_token, str) and result.access_token
    dumped_user = result.user.model_dump(by_alias=True)
    assert set(dumped_user.keys()) == {
        "id",
        "username",
        "email",
        "selectedLevelId",
        "currentStreak",
        "lastLearningDate",
        "createdAt",
    }
    assert all(not k.lower().startswith("password") for k in dumped_user)


def test_new_token_is_accepted_by_dependency_rule() -> None:
    session = FakeSession()
    user = FakeUser()
    now = datetime.now(timezone.utc)

    result = password_service.change_password(session, user, _valid_request(), now=now)
    decoded = decode_access_token(result.access_token)

    assert decoded["sub"] == str(user.id)
    assert user.password_changed_at is not None
    assert decoded["av"] == user.auth_version == 1


def test_old_token_is_rejected_by_dependency_rule() -> None:
    session = FakeSession()
    user = FakeUser()
    now = datetime.now(timezone.utc)
    old_iat = int((now - timedelta(hours=1)).timestamp())
    old_exp = int((now + timedelta(days=6)).timestamp())
    old_token = pyjwt.encode(
        {"sub": str(user.id), "iat": old_iat, "exp": old_exp, "av": 0},
        FIXED_SECRET,
        algorithm="HS256",
    )

    password_service.change_password(session, user, _valid_request(), now=now)
    decoded_old = decode_access_token(old_token)

    assert user.password_changed_at is not None
    assert decoded_old["av"] == 0 and user.auth_version == 1


def test_wrong_current_password_raises_400_wrong_password() -> None:
    session = FakeSession()
    user = FakeUser()

    with pytest.raises(AppError) as exc_info:
        password_service.change_password(
            session,
            user,
            _valid_request(current_password="WrongCurrent1"),
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.type == "wrong-password"
    assert exc_info.value.detail == "Current password is incorrect"


def test_wrong_current_password_writes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    session = FakeSession()
    user = FakeUser()
    original_hash = user.password_hash
    original_changed_at = user.password_changed_at
    token_called = False

    def _forbidden_token(*args: Any, **kwargs: Any) -> str:
        nonlocal token_called
        token_called = True
        return "should_not_be_called"

    monkeypatch.setattr(password_service, "create_access_token", _forbidden_token)

    with pytest.raises(AppError):
        password_service.change_password(
            session,
            user,
            _valid_request(current_password="WrongCurrent1"),
        )

    assert user.password_hash == original_hash
    assert user.password_changed_at == original_changed_at
    assert session.commit_count == 0
    assert session.rollback_count == 1
    assert session.flush_count == 0
    assert token_called is False


def test_commit_exactly_once_on_success() -> None:
    session = FakeSession()
    user = FakeUser()

    password_service.change_password(session, user, _valid_request())

    assert session.commit_count == 1
    assert session.rollback_count == 0
    assert session.flush_count == 0


def test_commit_error_rolls_back_and_reraises() -> None:
    db_err = RuntimeError("Database commit failed")
    session = FakeSession(error_on_commit=db_err)
    user = FakeUser()
    returned_result = None

    with pytest.raises(RuntimeError, match="Database commit failed"):
        returned_result = password_service.change_password(
            session, user, _valid_request()
        )

    assert returned_result is None
    assert session.commit_count == 1
    assert session.rollback_count == 1


def test_token_creation_failure_aborts_before_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    user = FakeUser()

    def _fail_token(*args: Any, **kwargs: Any) -> str:
        raise RuntimeError("Token signing failed")

    monkeypatch.setattr(password_service, "create_access_token", _fail_token)

    with pytest.raises(RuntimeError, match="Token signing failed") as exc_info:
        password_service.change_password(session, user, _valid_request())

    assert not isinstance(exc_info.value, AppError)
    assert session.commit_count == 0
    assert session.rollback_count == 1


def test_token_failure_leaves_user_attributes_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    initial_changed_at = datetime(2026, 10, 2, 8, 0, 0, tzinfo=timezone.utc)
    user = FakeUser(password_changed_at=initial_changed_at)
    original_hash = user.password_hash

    monkeypatch.setattr(
        password_service,
        "create_access_token",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("Token failure")),
    )

    with pytest.raises(RuntimeError, match="Token failure"):
        password_service.change_password(session, user, _valid_request())

    assert user.password_hash == original_hash
    assert user.password_changed_at == initial_changed_at


def test_dto_build_failure_aborts_before_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    user = FakeUser()

    monkeypatch.setattr(
        password_service,
        "to_user_dto",
        lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("DTO failure")),
    )

    with pytest.raises(ValueError, match="DTO failure"):
        password_service.change_password(session, user, _valid_request())

    assert session.commit_count == 0
    assert session.rollback_count == 1


def test_hash_failure_aborts_before_any_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = FakeSession()
    user = FakeUser()
    original_hash = user.password_hash
    original_changed_at = user.password_changed_at
    token_called = False

    def _forbidden_token(*args: Any, **kwargs: Any) -> str:
        nonlocal token_called
        token_called = True
        return "unused"

    monkeypatch.setattr(
        password_service,
        "hash_password",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("Hasher error")),
    )
    monkeypatch.setattr(password_service, "create_access_token", _forbidden_token)

    with pytest.raises(RuntimeError, match="Hasher error"):
        password_service.change_password(session, user, _valid_request())

    assert session.commit_count == 0
    assert session.rollback_count == 0
    assert user.password_hash == original_hash
    assert user.password_changed_at == original_changed_at
    assert token_called is False


def test_result_is_returned_only_after_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_order: list[str] = []
    real_create_token = password_service.create_access_token

    def _tracked_token(*args: Any, **kwargs: Any) -> str:
        call_order.append("create_token")
        return real_create_token(*args, **kwargs)

    class OrderTrackingSession(FakeSession):
        def commit(self) -> None:
            call_order.append("commit")
            super().commit()

    monkeypatch.setattr(password_service, "create_access_token", _tracked_token)

    session_ok = OrderTrackingSession()
    user_ok = FakeUser()
    res = password_service.change_password(session_ok, user_ok, _valid_request())
    call_order.append("return")

    assert res is not None
    assert call_order == ["create_token", "commit", "return"]

    call_order.clear()
    session_fail = OrderTrackingSession(error_on_commit=RuntimeError("Commit failed"))
    user_fail = FakeUser()
    with pytest.raises(RuntimeError, match="Commit failed"):
        password_service.change_password(session_fail, user_fail, _valid_request())
        call_order.append("return")

    assert call_order == ["create_token", "commit"]


def test_service_does_not_touch_other_user_fields() -> None:
    level_id = uuid.uuid4()
    learning_date = date(2026, 10, 10)
    created_at = datetime(2026, 10, 1, 9, 30, 0, tzinfo=timezone.utc)
    user = FakeUser(
        username="unchanged_name",
        email="unchanged@example.com",
        selected_level_id=level_id,
        current_streak=7,
        last_learning_date=learning_date,
        created_at=created_at,
    )
    original_id = user.id
    session = FakeSession()

    password_service.change_password(session, user, _valid_request())

    assert user.id == original_id
    assert user.username == "unchanged_name"
    assert user.email == "unchanged@example.com"
    assert user.selected_level_id == level_id
    assert user.current_streak == 7
    assert user.last_learning_date == learning_date
    assert user.created_at == created_at


def test_second_change_moves_changed_at_forward() -> None:
    session = FakeSession()
    user = FakeUser()
    t1 = datetime(2026, 10, 15, 12, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 10, 15, 13, 0, 0, tzinfo=timezone.utc)

    password_service.change_password(
        session,
        user,
        ChangePasswordRequest(
            current_password="OldPassw0rd1",
            new_password="MidPassw0rd2",
        ),
        now=t1,
    )
    assert user.password_changed_at == t1

    password_service.change_password(
        session,
        user,
        ChangePasswordRequest(
            current_password="MidPassw0rd2",
            new_password="FinalPassw0rd3",
        ),
        now=t2,
    )
    assert user.password_changed_at == t2
    assert user.password_changed_at is not None and user.password_changed_at > t1


def test_service_does_not_log_or_print(
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    session = FakeSession()
    user = FakeUser()
    old_pw = "OldPassw0rd1"
    new_pw = "NewPassw0rd2"

    with caplog.at_level(logging.DEBUG):
        result = password_service.change_password(
            session,
            user,
            ChangePasswordRequest(current_password=old_pw, new_password=new_pw),
        )

    app_records = [r for r in caplog.records if r.name.startswith("app")]
    assert app_records == []

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""

    combined_logs = " ".join(r.getMessage() for r in caplog.records)
    assert old_pw not in combined_logs
    assert new_pw not in combined_logs
    assert user.password_hash not in combined_logs
    assert result.access_token not in combined_logs

