"""Append-only markers and outcomes for each application send attempt."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ReminderAttempt(Base):
    __tablename__ = "reminder_attempts"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    event_id: Mapped[UUID]
    device_id: Mapped[UUID]
    generation: Mapped[int]
    number: Mapped[int]
    worker: Mapped[UUID]
    version: Mapped[int]
    registration_revision: Mapped[int | None] = mapped_column(BigInteger)
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(12), server_default=text("'marked'"))
    category: Mapped[str | None] = mapped_column(String(16))
    provider_code: Mapped[str | None] = mapped_column(String(40))
    provider_type: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(String(64))
    retryable: Mapped[bool] = mapped_column(server_default=text("false"))
    uncertain: Mapped[bool] = mapped_column(server_default=text("false"))
    cleanup_evidence: Mapped[bool] = mapped_column(server_default=text("false"))
    cleanup_result: Mapped[str | None] = mapped_column(String(16))
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    simulated: Mapped[bool] = mapped_column(server_default=text("false"))
    __table_args__ = (
        ForeignKeyConstraint(["event_id", "device_id", "generation"],
                             ["reminder_receipts.event_id", "reminder_receipts.device_id", "reminder_receipts.generation"],
                             ondelete="RESTRICT", name="fk_attempt_receipt"),
        UniqueConstraint("event_id", "device_id", "generation", "number", name="uq_attempt_number"),
        CheckConstraint("number BETWEEN 1 AND 3 AND version >= 1", name="budget"),
        CheckConstraint("outcome IN ('marked','accepted','failed','unknown','skipped')", name="outcome"),
        CheckConstraint("(outcome = 'marked') = (settled_at IS NULL)", name="settled"),
    )
