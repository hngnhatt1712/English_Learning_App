"""Internal, immutable FCM data payloads (contract 7.10); no eligibility logic."""
from collections.abc import Mapping
from dataclasses import dataclass


class NotificationPayloadError(ValueError):
    """Invalid internal payload; messages never echo supplied values."""


def _deep_link(notification_type: str) -> str:
    if not isinstance(notification_type, str):
        raise NotificationPayloadError("Notification type must be a supported string")
    if notification_type == "daily_reminder":
        return "englishlearning://home"
    if notification_type == "review_due":
        return "englishlearning://review"
    raise NotificationPayloadError("Unsupported notification type")


@dataclass(frozen=True, slots=True)
class NotificationPayload:
    type: str
    deep_link: str
    title: str
    body: str

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) for value in (self.type, self.deep_link, self.title, self.body)):
            raise NotificationPayloadError("Notification data values must be strings")
        if self.deep_link != _deep_link(self.type):
            raise NotificationPayloadError("Notification type and deepLink do not match")

    def to_data(self) -> dict[str, str]:
        # A fresh dictionary for each request, never shared mutable SDK data.
        return {"type": self.type, "deepLink": self.deep_link, "title": self.title, "body": self.body}

    @classmethod
    def from_data(cls, data: Mapping[str, str]) -> "NotificationPayload":
        if not isinstance(data, Mapping) or set(data) != {"type", "deepLink", "title", "body"}:
            raise NotificationPayloadError("Notification data must have exactly four supported keys")
        return cls(type=data["type"], deep_link=data["deepLink"], title=data["title"], body=data["body"])


def build_notification_payload(notification_type: str, *, title: str, body: str) -> NotificationPayload:
    """Content/counts are supplied by the caller; do not query users or due data."""
    return NotificationPayload(type=notification_type, deep_link=_deep_link(notification_type), title=title, body=body)
