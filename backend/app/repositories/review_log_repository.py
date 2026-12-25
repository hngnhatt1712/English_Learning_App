"""Append and read flashcard review history; the caller owns the transaction."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.review_log import ReviewLog

MAX_RECENT_LOGS = 50


class ReviewLogRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, log: ReviewLog) -> ReviewLog:
        """Stage one log in the current transaction without committing it."""
        self.db.add(log)
        return log

    def list_recent(
        self, user_id: UUID, vocabulary_id: UUID, limit: int = MAX_RECENT_LOGS, *,
        reviewed_until: datetime | None = None,
    ) -> list[ReviewLog]:
        """Return the newest logs of one user's word; ``limit`` is clamped to 1-50.

        ``reviewed_until`` (inclusive) hides reviews saved after the caller read the card.
        """
        logs = select(ReviewLog).where(ReviewLog.user_id == user_id, ReviewLog.vocabulary_id == vocabulary_id)
        if reviewed_until is not None:
            logs = logs.where(ReviewLog.reviewed_at <= reviewed_until)
        return list(self.db.scalars(
            logs.order_by(ReviewLog.reviewed_at.desc(), ReviewLog.id.desc())
            .limit(min(max(limit, 1), MAX_RECENT_LOGS))
        ))
