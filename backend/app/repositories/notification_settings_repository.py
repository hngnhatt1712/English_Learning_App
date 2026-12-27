"""User-scoped notification preferences, with atomic PostgreSQL replacement."""
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from app.models.notification_settings import NotificationSettings


class NotificationSettingsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: UUID) -> NotificationSettings | None:
        return self.db.get(NotificationSettings, user_id)

    def replace(
        self, user_id: UUID, *, daily_reminder_enabled: bool,
        reminder_time: str, review_reminder_enabled: bool,
    ) -> RowMapping:
        statement = insert(NotificationSettings).values(
            user_id=user_id, daily_reminder_enabled=daily_reminder_enabled,
            reminder_time=reminder_time, review_reminder_enabled=review_reminder_enabled,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[NotificationSettings.user_id],
            set_={
                "daily_reminder_enabled": statement.excluded.daily_reminder_enabled,
                "reminder_time": statement.excluded.reminder_time,
                "review_reminder_enabled": statement.excluded.review_reminder_enabled,
            },
        ).returning(
            NotificationSettings.daily_reminder_enabled,
            NotificationSettings.reminder_time,
            NotificationSettings.review_reminder_enabled,
        )
        # RETURNING belongs to this write, even if another request writes next.
        # Transaction ownership remains in the service.
        return self.db.execute(statement).mappings().one()
