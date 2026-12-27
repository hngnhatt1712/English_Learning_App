"""Notification settings wire schemas (contract 2.3 and 7.10)."""
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StringConstraints, field_validator

from app.core.schemas import CamelModel

ReminderTime = Annotated[
    str,
    StringConstraints(
        strict=True, min_length=5, max_length=5,
        pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$",
    ),
]


class NotificationSettingsUpdateRequest(CamelModel):
    """PUT replaces all three fields; no request defaults or coercion."""

    daily_reminder_enabled: StrictBool
    reminder_time: ReminderTime
    review_reminder_enabled: StrictBool


class NotificationSettingsDto(CamelModel):
    daily_reminder_enabled: StrictBool
    reminder_time: ReminderTime
    review_reminder_enabled: StrictBool


class DeviceTokenRequest(CamelModel):
    # Existing auth.FcmToken and device_tokens VARCHAR both cap length at 4096.
    # Unlike legacy logout validation, never strip an accepted opaque token.
    fcm_token: str = Field(strict=True, min_length=1, max_length=4096, repr=False)
    platform: Literal["android"]

    @field_validator("fcm_token")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if value.isspace():
            raise ValueError("Token must not be blank")
        return value
