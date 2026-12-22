"""Durable events and per-registration summaries with persistent retry budget."""
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ReminderEvent(Base):
    __tablename__ = "reminder_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))
    business_date: Mapped[date]
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "business_date", name="uq_reminder_event_day"),
        CheckConstraint("kind IN ('daily_reminder','review_due')", name="kind"),
    )


class ReminderReceipt(Base):
    __tablename__ = "reminder_receipts"
    event_id: Mapped[UUID] = mapped_column(ForeignKey("reminder_events.id", ondelete="RESTRICT"), primary_key=True)
    # Historical registration key survives logout and token deletion.
    device_id: Mapped[UUID] = mapped_column(primary_key=True)
    generation: Mapped[int] = mapped_column(primary_key=True)
    state: Mapped[str] = mapped_column(String(12), server_default=text("'pending'"))
    version: Mapped[int] = mapped_column(server_default=text("0"))
    worker: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_id: Mapped[UUID | None] = mapped_column(unique=True)
    marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    simulated: Mapped[bool] = mapped_column(server_default=text("false"))
    attempt_count: Mapped[int] = mapped_column(server_default=text("0"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("generation >= 1 AND version >= 0", name="versions"),
        CheckConstraint("attempt_count BETWEEN 0 AND 3", name="attempt_budget"),
        CheckConstraint("next_attempt_at IS NULL OR (state = 'failed' AND attempt_count < 3)", name="retry_schedule"),
        Index("ix_reminder_retry", "next_attempt_at", postgresql_where=text("next_attempt_at IS NOT NULL")),
        CheckConstraint("state IN ('pending','claimed','marked','accepted','failed','unknown','skipped')", name="state"),
        CheckConstraint("(state IN ('pending','claimed')) = (attempt_id IS NULL) AND "
                        "(attempt_id IS NULL) = (marked_at IS NULL)", name="marker"),
        CheckConstraint("(state IN ('claimed','marked')) = (lease_until IS NOT NULL) AND "
                        "(state = 'pending') = (worker IS NULL)", name="claim"),
        CheckConstraint("(state IN ('accepted','failed','unknown','skipped')) = (settled_at IS NOT NULL)", name="settled"),
        Index("ix_reminder_marked_expiry", "lease_until", postgresql_where=text("state = 'marked'")),
    )
