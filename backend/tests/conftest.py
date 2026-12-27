"""Shared API assertions imported by the existing backend regression tests."""
import pytest

from app.core.config import settings
from app.core.rate_limit import auth_limiter


# Every test shares one process and the address "testclient". Without this, sign-ins of one test
# would use up the limit of another, depending on the order of the files.
@pytest.fixture(autouse=True)
def empty_auth_limiter():
    auth_limiter.clear()


# monkeypatch restores the setting after each test, so a mode never leaks out.
@pytest.fixture
def srs_fsrs(monkeypatch):
    monkeypatch.setattr(settings, "SRS_ALGORITHM", "fsrs")


@pytest.fixture
def srs_sm2(monkeypatch):
    monkeypatch.setattr(settings, "SRS_ALGORITHM", "sm2")


@pytest.fixture(params=["fsrs", "sm2"])
def srs_algorithm(request, monkeypatch):
    """Run the test once per scheduler."""
    monkeypatch.setattr(settings, "SRS_ALGORITHM", request.param)
    return request.param


def assert_envelope(data: dict, ok: bool = True) -> None:
    assert isinstance(data, dict)
    assert set(data) == {"status", "message", "data", "error"}
    assert data["status"] is ok
    assert isinstance(data["message"], str)
    if ok:
        assert data["error"] is None
    else:
        assert data["data"] is None
        error = data["error"]
        assert isinstance(error, dict)
        assert set(error) == {"type", "detail", "traceId", "errors"}
        assert isinstance(error["type"], str)
        assert isinstance(error["detail"], str)
        assert isinstance(error["traceId"], str) and error["traceId"]
        assert error["errors"] is None or isinstance(error["errors"], list)


def assert_error(data: dict, error_type: str, code: str | None = None) -> None:
    assert_envelope(data, ok=False)
    assert data["error"]["type"] == error_type
    if code is not None:
        errors = data["error"]["errors"]
        assert isinstance(errors, list) and errors
        assert any(item["code"] == code for item in errors)
