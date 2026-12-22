"""CLI-only configuration; Firebase imports and credential resolution are lazy."""
import os
from dataclasses import dataclass, field
from threading import Lock

from app.services.notification_service import NotificationService


class RuntimeConfigError(ValueError):
    """Static safe reason code."""


@dataclass(frozen=True)
class FirebaseConfig:
    mode: str
    path: str = field(repr=False)
    timeout: int = 15


def firebase_config() -> FirebaseConfig:
    flag = os.getenv("FCM_ENABLED", "false").lower()
    if flag == "false":
        raise RuntimeConfigError("FCM_DISABLED")
    if flag != "true":
        raise RuntimeConfigError("INVALID_FCM_ENABLED")
    mode = os.getenv("FCM_CREDENTIAL_MODE", "")
    path = os.getenv("FCM_CREDENTIALS_PATH", "")
    if mode not in {"file", "adc"} or (mode == "file") != bool(path):
        raise RuntimeConfigError("INVALID_FCM_CREDENTIAL_MODE")
    return FirebaseConfig(mode, path)


_lock = Lock()
_cached: tuple[FirebaseConfig, NotificationService] | None = None


def firebase_service(config: FirebaseConfig) -> NotificationService:
    global _cached
    with _lock:
        if _cached is not None:
            if _cached[0] != config:
                raise RuntimeConfigError("FCM_CONFIG_CHANGED")
            return _cached[1]
        from firebase_admin import credentials, initialize_app

        from app.services.firebase_notification_transport import (
            FirebaseNotificationTransport,
        )

        try:
            credential = credentials.Certificate(config.path) if config.mode == "file" else credentials.ApplicationDefault()
            credential.get_credential()  # Explicitly resolve lazy ADC before the first claim.
            project = credential.project_id or os.getenv("GOOGLE_CLOUD_PROJECT")
            if not project:
                raise ValueError("Missing Firebase project")
            app = initialize_app(credential, {"httpTimeout": config.timeout, "projectId": project}, name="owla-reminders")
            service = NotificationService(FirebaseNotificationTransport(app))
        except Exception:  # noqa: BLE001 -- SDK errors may include sensitive configuration.
            raise RuntimeConfigError("FCM_INIT_FAILED") from None
        _cached = (config, service)
        return service
