"""Model DeviceToken đại diện cho token thiết bị FCM của người dùng."""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class DeviceToken(Base):
    """Bảng lưu trữ device token (FCM) phục vụ gửi thông báo đẩy."""

    __tablename__ = "device_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_device_tokens_user_id_users"),
        nullable=False,
        index=True,
    )
    fcm_token: Mapped[str] = mapped_column(String(4096), nullable=False)
    generation: Mapped[int] = mapped_column(server_default=text("1"))
    registration_revision: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    platform: Mapped[str] = mapped_column(
        String(7), nullable=False, default="android", server_default=text("'android'"),
    )
    # SQLAlchemy-emitted updates apply onupdate; raw SQL needs an explicit SET.
    # This is not a database trigger or evidence of device activity.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        default=func.now(), server_default=func.now(), onupdate=func.now(),
    )

    # Fixed-size SHA-256 keys support all VARCHAR(4096) values without the raw
    # B-tree tuple-size limit. Upsert also compares exact original token bytes.
    __table_args__ = (
        CheckConstraint("generation >= 1", name="generation_positive"),
        CheckConstraint("registration_revision >= 1", name="registration_revision_positive"),
        CheckConstraint("platform = 'android'", name="platform_valid"),
        Index("ix_device_tokens_fcm_token", func.device_token_fingerprint(fcm_token), unique=True),
    )

    def __repr__(self) -> str:
        return f"<DeviceToken(id={self.id}, user_id={self.user_id})>"
