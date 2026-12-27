"""Append-only flashcard review history (contract 16.7)."""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.progress import memory_state_check

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.vocabulary import Vocabulary


class ReviewLog(Base):
    """One successful flashcard rating; rows are never updated or deleted by the app."""

    __tablename__ = "review_logs"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 4", name="rating_range"),
        CheckConstraint("elapsed_days >= 0", name="elapsed_days_nonnegative"),
        CheckConstraint("interval_after >= 0", name="interval_after_nonnegative"),
        CheckConstraint("predicted_r > 0 AND predicted_r <= 1", name="predicted_r_range"),
        CheckConstraint(
            "predicted_r IS NULL OR (elapsed_days IS NOT NULL AND stability_before IS NOT NULL)",
            name="predicted_r_has_prior_state",
        ),
        CheckConstraint(memory_state_check("stability_before", "difficulty_before"), name="state_before_valid"),
        CheckConstraint(memory_state_check("stability_after", "difficulty_after"), name="state_after_valid"),
        CheckConstraint(
            "(algorithm = 'fsrs' AND stability_after IS NOT NULL AND params_version IS NOT NULL) OR "
            "(algorithm = 'sm2' AND stability_after IS NULL AND predicted_r IS NULL AND params_version IS NULL)",
            name="algorithm_fields_consistent",
        ),
        Index(
            "ix_review_logs_user_id_vocabulary_id_reviewed_at", "user_id", "vocabulary_id", "reviewed_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    vocabulary_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("vocabularies.id", ondelete="RESTRICT"), nullable=False,
    )
    # Same values as fsrs_core.Rating: 1 again, 2 hard, 3 good, 4 easy.
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # No default on purpose: the service passes the instant it read after locking the card.
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Vietnam calendar days since the previous review; NULL for the first review.
    elapsed_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stability_before: Mapped[float | None] = mapped_column(Double, nullable=True)
    difficulty_before: Mapped[float | None] = mapped_column(Double, nullable=True)
    # Retrievability predicted before this rating updated the memory state.
    predicted_r: Mapped[float | None] = mapped_column(Double, nullable=True)
    stability_after: Mapped[float | None] = mapped_column(Double, nullable=True)
    difficulty_after: Mapped[float | None] = mapped_column(Double, nullable=True)
    # 0 means the card is still due today.
    interval_after: Mapped[int] = mapped_column(Integer, nullable=False)
    algorithm: Mapped[str] = mapped_column(String(16), nullable=False)
    params_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped["User"] = relationship(back_populates="review_logs")
    vocabulary: Mapped["Vocabulary"] = relationship(back_populates="review_logs")

    def __repr__(self) -> str:
        return f"<ReviewLog(vocabulary_id={self.vocabulary_id}, rating={self.rating}, algorithm={self.algorithm!r})>"
