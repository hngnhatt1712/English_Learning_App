"""Small synchronous transport boundary; lifecycle/retry policy is external."""
from collections.abc import Mapping
from typing import Protocol

from app.services.notification_failure import SendFailure


class NotificationWiringError(RuntimeError):
    """Required transport/app or result is missing; no disabled/fake fallback."""


class NotificationTransportError(RuntimeError):
    """Safe application message; original SDK exception is retained as __cause__."""

    def __init__(self, *, provider_code: str | None = None, failure: SendFailure | None = None) -> None:
        super().__init__("Notification transport failed")
        self.provider_code = provider_code
        self.failure = failure


class NotificationTransport(Protocol):
    def send(self, *, token: str, data: Mapping[str, str]) -> str:
        """Return provider message ID, not proof of Android display."""
        ...


def validate_target_token(token: str) -> None:
    if not isinstance(token, str) or not token or token.isspace():
        raise ValueError("Notification target must be a nonblank string")


def require_message_id(message_id: str) -> str:
    if not isinstance(message_id, str) or not message_id:
        raise NotificationWiringError("Notification transport returned no message ID")
    return message_id
