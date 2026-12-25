"""Model User đại diện cho người dùng của hệ thống."""
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.progress import UserRoundProgress, UserVocabularyProgress
    from app.models.review_log import ReviewLog


class User(Base):
    """Bảng lưu thông tin tài khoản người dùng, tiến độ streak và level đã chọn."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # Assigned by PostgreSQL on insert; credential rotation always reads a persisted row.
    auth_version: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    __table_args__ = (CheckConstraint("auth_version >= 0", name="auth_version_nonnegative"),)

    selected_level_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("levels.id", ondelete="SET NULL", name="fk_users_selected_level_id_levels"),
        nullable=True,
        default=None,
    )

    current_streak: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_learning_date: Mapped[date | None] = mapped_column(Date, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # The database owns CASCADE deletion, including when children are already loaded.
    round_progress: Mapped[list["UserRoundProgress"]] = relationship(
        back_populates="user", passive_deletes="all",
    )
    vocabulary_progress: Mapped[list["UserVocabularyProgress"]] = relationship(
        back_populates="user", passive_deletes="all",
    )
    review_logs: Mapped[list["ReviewLog"]] = relationship(back_populates="user", passive_deletes="all")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username='{self.username}', email='{self.email}')>"

