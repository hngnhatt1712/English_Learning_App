"""Read defaults without writes and commit complete settings replacements."""
from uuid import UUID

from sqlalchemy import ColumnDefault
from sqlalchemy.orm import Session

from app.database.base import Base
from app.repositories.notification_settings_repository import (
    NotificationSettingsRepository,
)
from app.schemas.notification import (
    NotificationSettingsDto,
    NotificationSettingsUpdateRequest,
)


def _default_settings() -> NotificationSettingsDto:
    # Reuse the scalar ORM defaults from S10-BE-02; constructing an ORM object
    # without flushing does not apply these defaults. No settings row is needed.
    table = Base.metadata.tables["notification_settings"]
    values = {}
    for field in NotificationSettingsDto.model_fields:
        default = table.c[field].default
        if not isinstance(default, ColumnDefault) or not default.is_scalar:
            raise RuntimeError("Notification settings require scalar storage defaults")
        values[field] = default.arg
    return NotificationSettingsDto.model_validate(values)


def get_settings(db: Session, user_id: UUID) -> NotificationSettingsDto:
    row = NotificationSettingsRepository(db).get(user_id)
    return NotificationSettingsDto.model_validate(row) if row is not None else _default_settings()


def replace_settings(
    db: Session, user_id: UUID, payload: NotificationSettingsUpdateRequest,
) -> NotificationSettingsDto:
    try:
        values = NotificationSettingsRepository(db).replace(
            user_id, daily_reminder_enabled=payload.daily_reminder_enabled,
            reminder_time=payload.reminder_time,
            review_reminder_enabled=payload.review_reminder_enabled,
        )
        result = NotificationSettingsDto.model_validate(dict(values))
        # CurrentUser's SELECT already begins this request's transaction.
        # Match existing services: commit here, rollback any write/mapping error.
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result
