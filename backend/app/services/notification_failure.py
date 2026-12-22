"""Structured safe send outcomes and conservative retry planning."""
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from typing import Any


@dataclass(frozen=True)
class SendFailure:
    category: str
    provider_code: str | None = None
    provider_type: str | None = None
    retryable: bool = False
    cleanup_evidence: bool = False
    uncertain: bool = False
    retry_after: datetime | None = None
    reason: str = "UNCLASSIFIED"


def retry_after(value: str | None, now: datetime) -> datetime | None:
    if not value:
        return None
    try:
        if value.isascii() and value.isdigit():
            # Honor a very large valid delay by excluding this business day.
            if len(value) > 10:
                return datetime.max.replace(tzinfo=UTC)
            return now + timedelta(seconds=int(value))
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is not None:
            return max(now, parsed.astimezone(UTC))
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def classify_sdk_error(exc: Exception, now: datetime, *, before_network: bool = False) -> SendFailure:
    from firebase_admin import exceptions, messaging

    if before_network:
        return SendFailure("payload", reason="LOCAL_VALIDATION")
    if not isinstance(exc, exceptions.FirebaseError):
        return SendFailure("unknown", uncertain=True, reason="TRANSPORT_AMBIGUOUS")
    code = exc.code if exc.code in {
        "INVALID_ARGUMENT", "NOT_FOUND", "PERMISSION_DENIED", "UNAUTHENTICATED",
        "RESOURCE_EXHAUSTED", "UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED",
    } else None
    response = exc.http_response
    known_types = (messaging.UnregisteredError, messaging.SenderIdMismatchError, messaging.QuotaExceededError,
                   exceptions.InvalidArgumentError, exceptions.PermissionDeniedError, exceptions.UnauthenticatedError,
                   exceptions.UnavailableError, exceptions.InternalError, exceptions.ResourceExhaustedError,
                   exceptions.NotFoundError)
    provider_type = next((t.__name__ for t in known_types if isinstance(exc, t)), "FirebaseError")
    # urllib3 retains all completed retries on the final requests response.
    # No response/history evidence means that earlier read failures cannot be ruled out.
    retries = getattr(getattr(response, "raw", None), "retries", None)
    history = getattr(retries, "history", None)
    known_history = isinstance(history, tuple)
    prior_unknown = not known_history or any(item.error is not None for item in history)
    after = retry_after(response.headers.get("Retry-After"), now) if response is not None else None
    if prior_unknown:
        return SendFailure("unknown", code, provider_type, uncertain=True, retry_after=after,
                           reason="SDK_RETRY_HISTORY_UNCERTAIN")
    if isinstance(exc, messaging.UnregisteredError):
        return SendFailure("permanent", code, "UnregisteredError", cleanup_evidence=True,
                           reason="TOKEN_UNREGISTERED")
    if isinstance(exc, (messaging.SenderIdMismatchError, exceptions.PermissionDeniedError,
                        exceptions.UnauthenticatedError)):
        return SendFailure("config", code, provider_type, reason="AUTH_OR_PROJECT_REVIEW")
    if isinstance(exc, exceptions.InvalidArgumentError):
        details: list[Any] = []
        try:
            payload = response.json() if response is not None else {}
            if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                value = payload["error"].get("details", [])
                if isinstance(value, list):
                    details = value
        except (ValueError, TypeError):
            pass
        fcm_invalid = any(isinstance(d, dict) and d.get("@type") ==
                          "type.googleapis.com/google.firebase.fcm.v1.FcmError" and
                          d.get("errorCode") == "INVALID_ARGUMENT" for d in details)
        fields = [v.get("field") for d in details if isinstance(d, dict) and
                  d.get("@type") == "type.googleapis.com/google.rpc.BadRequest" and
                  isinstance(d.get("fieldViolations"), list)
                  for v in d["fieldViolations"] if isinstance(v, dict)]
        token_invalid = fcm_invalid and bool(fields) and all(f == "message.token" for f in fields)
        return SendFailure("permanent" if token_invalid else "payload", code, "InvalidArgumentError",
                           cleanup_evidence=token_invalid,
                           reason="TOKEN_FIELD_INVALID" if token_invalid else "INVALID_ARGUMENT_REVIEW")
    if isinstance(exc, (messaging.QuotaExceededError, exceptions.ResourceExhaustedError)):
        return SendFailure("quota", code, provider_type, retryable=True, retry_after=after,
                           reason="QUOTA_REJECTED")
    if isinstance(exc, (exceptions.UnavailableError, exceptions.InternalError)):
        return SendFailure("transient", code, provider_type, retryable=True, retry_after=after,
                           reason="PROVIDER_REJECTED")
    return SendFailure("permanent", code, provider_type, reason="PROVIDER_REVIEW")


def next_attempt(failure: SendFailure, attempt_count: int, now: datetime, jitter: float) -> datetime | None:
    from app.services.reminder_policy import VN

    if not failure.retryable or failure.uncertain or attempt_count >= 3:
        return None
    base = min(900, 60 * 2 ** (attempt_count - 1))
    delay = min(900, base * (1 + min(1.0, max(0.0, jitter))))
    planned = max(now + timedelta(seconds=delay), failure.retry_after or now)
    end = datetime.combine(now.astimezone(VN).date() + timedelta(days=1), time.min, VN).astimezone(UTC)
    return planned if planned < end else None
