"""Send an already selected notification through an explicitly injected transport."""
from app.services.notification_payload import (
    NotificationPayload,
    NotificationPayloadError,
)
from app.services.notification_transport import (
    NotificationTransport,
    NotificationWiringError,
    require_message_id,
    validate_target_token,
)


class NotificationService:
    def __init__(self, transport: NotificationTransport) -> None:
        if transport is None or not callable(getattr(transport, "send", None)):
            raise NotificationWiringError("Notification transport is required")
        self._transport = transport

    @staticmethod
    def validate(*, token: str, payload: NotificationPayload) -> dict[str, str]:
        validate_target_token(token)
        if not isinstance(payload, NotificationPayload):
            raise NotificationPayloadError("A validated notification payload is required")
        # Revalidate before crossing the transport boundary; no API/DB/clock logic.
        return NotificationPayload.from_data(payload.to_data()).to_data()

    def send(self, *, token: str, payload: NotificationPayload) -> str:
        data = self.validate(token=token, payload=payload)
        return require_message_id(self._transport.send(token=token, data=data))
