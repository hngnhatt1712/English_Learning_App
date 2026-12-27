"""Pinned SDK errors, retry histories and deterministic delay planning."""
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from firebase_admin import exceptions, messaging
from requests import Response
from urllib3.util.retry import RequestHistory, Retry

from app.services.notification_failure import (
    SendFailure,
    classify_sdk_error,
    next_attempt,
    retry_after,
)

NOW = datetime(2026, 12, 5, 13, tzinfo=UTC)


def response(status=503, details=None, history=(), after=None):
    result = Response()
    result.status_code = status
    result._content = json.dumps({"error": {"details": details or []}}).encode()
    result.raw = SimpleNamespace(retries=Retry(history=history))
    if after is not None:
        result.headers["Retry-After"] = after
    return result


@pytest.mark.parametrize("kind,category,retry,cleanup", [
    (messaging.UnregisteredError, "permanent", False, True),
    (exceptions.InvalidArgumentError, "payload", False, False),
    (messaging.SenderIdMismatchError, "config", False, False),
    (exceptions.PermissionDeniedError, "config", False, False),
    (exceptions.UnauthenticatedError, "config", False, False),
    (messaging.QuotaExceededError, "quota", True, False),
    (exceptions.UnavailableError, "transient", True, False),
    (exceptions.InternalError, "transient", True, False),
    (exceptions.NotFoundError, "permanent", False, False),
])
def test_error_matrix(kind, category, retry, cleanup):
    failure = classify_sdk_error(kind("private-message", http_response=response()), NOW)
    assert (failure.category, failure.retryable, failure.cleanup_evidence) == (category, retry, cleanup)
    assert not failure.uncertain and "private-message" not in repr(failure)


@pytest.mark.parametrize("fields,cleanup", [(["message.token"], True), (["message.data"], False),
                                           (["message.token", "message.android.ttl"], False), ([], False)])
def test_invalid_argument_requires_structured_token_evidence(fields, cleanup):
    details = [
        {"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError", "errorCode": "INVALID_ARGUMENT"},
        {"@type": "type.googleapis.com/google.rpc.BadRequest",
         "fieldViolations": [{"field": field, "description": "private"} for field in fields]},
    ]
    failure = classify_sdk_error(exceptions.InvalidArgumentError("private", http_response=response(400, details)), NOW)
    assert failure.cleanup_evidence is cleanup and not failure.retryable


@pytest.mark.parametrize("kind", [messaging.UnregisteredError, exceptions.InvalidArgumentError,
                                  exceptions.InternalError, exceptions.UnavailableError])
def test_prior_read_uncertainty_overrides_terminal_or_retryable(kind):
    history = (RequestHistory("POST", "/", TimeoutError(), None, None),)
    error = kind("private", http_response=response(history=history))
    result = classify_sdk_error(error, NOW)
    assert result.uncertain and not result.cleanup_evidence and not result.retryable


def test_history_missing_network_timeout_and_local_validation():
    for error in [TimeoutError("private"), ConnectionResetError("private"),
                  messaging.UnregisteredError("private")]:
        result = classify_sdk_error(error, NOW)
        assert result.uncertain and not result.cleanup_evidence and not result.retryable
    assert classify_sdk_error(ValueError("private"), NOW).uncertain
    result = classify_sdk_error(ValueError("private payload"), NOW, before_network=True)
    assert result.category == "payload" and not result.uncertain


@pytest.mark.parametrize("header,seconds", [("60", 60), ("0", 0),
    ("Fri, 05 Dec 2026 13:02:00 GMT", 120), ("bad", None), ("-10", None),
    ("NaN", None), ("1.5", None), ("Sat, 05 Dec 2026 12:00:00 GMT", 0)])
def test_retry_after(header, seconds):
    result = retry_after(header, NOW)
    assert result == (None if seconds is None else NOW + timedelta(seconds=seconds))


@pytest.mark.parametrize("attempt,jitter,seconds", [(1, 0, 60), (1, 1, 120), (2, 0, 120), (2, 1, 240)])
def test_backoff(attempt, jitter, seconds):
    assert next_attempt(SendFailure("quota", retryable=True), attempt, NOW, jitter) == NOW + timedelta(seconds=seconds)


def test_budget_retry_after_and_midnight():
    failure = SendFailure("transient", retryable=True, retry_after=NOW + timedelta(minutes=30))
    assert next_attempt(failure, 1, NOW, 0) == failure.retry_after
    assert next_attempt(failure, 3, NOW, 0) is None
    assert next_attempt(SendFailure("unknown", retryable=True, uncertain=True), 1, NOW, 0) is None
    assert next_attempt(failure, 1, NOW.replace(hour=16, minute=59, second=30), 0) is None
    assert next_attempt(SendFailure("quota", retryable=True, retry_after=retry_after("9" * 40, NOW)), 1, NOW, 0) is None


def test_pinned_sdk_retry_configuration_and_response_headers():
    # Test-only inspection. Production does not alter Firebase private objects.
    from firebase_admin import _http_client
    retry = _http_client.DEFAULT_RETRY_CONFIG
    assert (retry.connect, retry.read, retry.status) == (1, 1, 4)
    assert set(retry.status_forcelist) == {500, 503} and retry.allowed_methods is None
    assert retry.respect_retry_after_header
    assert retry.is_retry("POST", 429, has_retry_after=True)
    assert not retry.is_retry("POST", 429, has_retry_after=False)
    history = (RequestHistory("POST", "/", None, 503, None),)
    failure = classify_sdk_error(exceptions.UnavailableError("private", http_response=response(
        history=history, after="180")), NOW)
    assert failure.retryable and failure.retry_after == NOW + timedelta(seconds=180)
    assert next_attempt(failure, 1, NOW, 0) == failure.retry_after
