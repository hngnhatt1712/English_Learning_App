"""Unit tests for ChangePasswordRequest schema (contract 2.4, 4.4, 7.2; D-02)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.auth import RegisterRequest
from app.schemas.password import ChangePasswordRequest


def test_valid_payload_is_accepted() -> None:
    req = ChangePasswordRequest.model_validate(
        {"currentPassword": "Passw0rdOK", "newPassword": "NewPassw0rd1"}
    )
    assert req.current_password == "Passw0rdOK"
    assert req.new_password == "NewPassw0rd1"


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        ({"newPassword": "NewPassw0rd1"}, "currentPassword"),
        ({"currentPassword": "Passw0rdOK"}, "newPassword"),
    ],
)
def test_missing_fields_are_required(payload: dict[str, str], expected_field: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ChangePasswordRequest.model_validate(payload)
    errors = exc_info.value.errors()
    assert any(
        err["loc"] == (expected_field,) and err["type"] == "missing" for err in errors
    )


@pytest.mark.parametrize(
    ("payload", "expected_field"),
    [
        ({"currentPassword": None, "newPassword": "NewPassw0rd1"}, "currentPassword"),
        ({"currentPassword": "Passw0rdOK", "newPassword": None}, "newPassword"),
    ],
)
def test_null_values_are_rejected(payload: dict[str, str | None], expected_field: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ChangePasswordRequest.model_validate(payload)
    errors = exc_info.value.errors()
    assert any(err["loc"] == (expected_field,) for err in errors)


def test_current_password_length_limits() -> None:
    with pytest.raises(ValidationError) as exc_short:
        ChangePasswordRequest.model_validate(
            {"currentPassword": "", "newPassword": "NewPassw0rd1"}
        )
    assert any(err["loc"] == ("currentPassword",) for err in exc_short.value.errors())

    max_len_current = "x" * 64
    req = ChangePasswordRequest.model_validate(
        {"currentPassword": max_len_current, "newPassword": "NewPassw0rd1"}
    )
    assert req.current_password == max_len_current
    assert len(req.current_password) == 64

    with pytest.raises(ValidationError) as exc_long:
        ChangePasswordRequest.model_validate(
            {"currentPassword": "x" * 65, "newPassword": "NewPassw0rd1"}
        )
    assert any(err["loc"] == ("currentPassword",) for err in exc_long.value.errors())


@pytest.mark.parametrize(
    "invalid_new_password",
    [
        "Short1a",
        "A1" + ("b" * 63),
        "OnlyLettersHere",
        "1234567890",
    ],
)
def test_new_password_policy(invalid_new_password: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        ChangePasswordRequest.model_validate(
            {"currentPassword": "OldPassw0rd", "newPassword": invalid_new_password}
        )
    assert any(err["loc"] == ("newPassword",) for err in exc_info.value.errors())

    req_min = ChangePasswordRequest.model_validate(
        {"currentPassword": "OldPassw0rd", "newPassword": "Abcdef12"}
    )
    assert len(req_min.new_password) == 8

    valid_64 = "A1" + ("b" * 62)
    req_max = ChangePasswordRequest.model_validate(
        {"currentPassword": "OldPassw0rd", "newPassword": valid_64}
    )
    assert req_max.new_password == valid_64
    assert len(req_max.new_password) == 64


def test_new_password_must_differ_from_current() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ChangePasswordRequest.model_validate(
            {"currentPassword": "SamePassw0rd1", "newPassword": "SamePassw0rd1"}
        )
    errors = exc_info.value.errors()
    assert any(err["loc"] == ("newPassword",) for err in errors)


def test_new_password_policy_matches_register_request() -> None:
    samples = [
        "",
        "Short1",
        "Abcdef1",
        "Abcdef12",
        "Passw0rdOK",
        "NewPassw0rd1",
        "OnlyLettersHere",
        "1234567890",
        "!@#$%^&*()",
        "  Passw0rd1  ",
        "A1" + ("a" * 62),
        "A1" + ("a" * 63),
    ]
    for candidate in samples:
        try:
            RegisterRequest.model_validate(
                {
                    "username": "sample_user",
                    "email": "sample@example.com",
                    "password": candidate,
                }
            )
            register_ok = True
        except ValidationError:
            register_ok = False

        try:
            ChangePasswordRequest.model_validate(
                {
                    "currentPassword": "DifferentOldPassword!",
                    "newPassword": candidate,
                }
            )
            change_ok = True
        except ValidationError:
            change_ok = False

        assert change_ok == register_ok, f"Policy mismatch for candidate length={len(candidate)}"


def test_unknown_fields_are_ignored() -> None:
    req = ChangePasswordRequest.model_validate(
        {
            "currentPassword": "Passw0rdOK",
            "newPassword": "NewPassw0rd1",
            "extraField": "ignored",
            "userId": "00000000-0000-4000-8000-000000000001",
            "passwordHash": "ignored",
        }
    )
    dumped = req.model_dump()
    assert set(dumped.keys()) == {"current_password", "new_password"}


def test_passwords_are_not_modified() -> None:
    raw_current = "  OldPassw0rd!  "
    raw_new = "  NewPassw0rd1  "
    req = ChangePasswordRequest.model_validate(
        {"currentPassword": raw_current, "newPassword": raw_new}
    )
    assert req.current_password == raw_current
    assert req.new_password == raw_new

