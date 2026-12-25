"""Explicit offline transport for tests, never a production fallback."""
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.services.notification_payload import NotificationPayload
from app.services.notification_transport import validate_target_token


@dataclass
class FakeNotificationTransport:
    error: Exception | None = field(default=None, repr=False)
    requests: list[tuple[str, dict[str, str]]] = field(default_factory=list, repr=False)

    def send(self, *, token: str, data: Mapping[str, str]) -> str:
        validate_target_token(token)
        snapshot = NotificationPayload.from_data(data).to_data()
        self.requests.append((token, snapshot))
        if self.error is not None:
            raise self.error
        return f"synthetic-notification-{len(self.requests)}"
