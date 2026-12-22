"""Bounded keyset scan of user IDs for the facts preview."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


def list_user_ids(db: Session, *, after: UUID | None, limit: int) -> list[UUID]:
    query = select(User.id).order_by(User.id)
    if after is not None:
        query = query.where(User.id > after)
    return list(db.scalars(query.limit(limit)))
