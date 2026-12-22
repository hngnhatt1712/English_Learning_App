"""Send with the explicit Firebase App supplied by the reminder CLI runtime."""
from collections.abc import Mapping
from datetime import UTC, datetime

from firebase_admin import App, exceptions, messaging

from app.services.notification_failure import classify_sdk_error
from app.services.notification_payload import NotificationPayload
from app.services.notification_transport import (
    NotificationTransportError,
    NotificationWiringError,
    require_message_id,
    validate_target_token,
)


class FirebaseNotificationTransport:
    def __init__(self, app: App) -> None:
        if not isinstance(app, App):
            raise NotificationWiringError("An explicit Firebase app is required")
        self._app = app

    def send(self, *, token: str, data: Mapping[str, str]) -> str:
        validate_target_token(token)
        payload = NotificationPayload.from_data(data)
        try:
            # SDK 7.7 retains token addressing but deprecates it. Registration
            # tokens are not FIDs; keep the public contract and identity intact.
            message = messaging.Message(token=token, data=payload.to_data())
            message_id = messaging.send(message, app=self._app)
        except Exception as exc:
            # Do not echo/log SDK messages, which can contain target/credentials.
            # Task 09 can inspect type/code/cause without choosing policy here.
            code = exc.code if isinstance(exc, exceptions.FirebaseError) else None
            raise NotificationTransportError(provider_code=code, failure=classify_sdk_error(exc, datetime.now(UTC))) from exc
        return require_message_id(message_id)
