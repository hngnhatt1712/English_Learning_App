"""Daily wall-clock preferences; absence of a row is allowed (contract 7.10)."""
import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, Uuid, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class NotificationSettings(Base):
    """One optional settings row per user, deleted by the database with its user.

    HH:mm is a local daily time in Asia/Ho_Chi_Minh, never a UTC instant.
    The database CHECK also prevents seconds, 24:00 and unpadded input.
    """

    __tablename__ = "notification_settings"
    __table_args__ = (
        CheckConstraint(
            "reminder_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'",
            name="reminder_time_valid",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_notification_settings_user_id_users"),
        primary_key=True,
    )
    daily_reminder_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true(),
    )
    reminder_time: Mapped[str] = mapped_column(
        String(5), nullable=False, default="20:00", server_default=text("'20:00'"),
    )
    review_reminder_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true(),
    )
