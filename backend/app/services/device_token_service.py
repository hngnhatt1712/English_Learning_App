"""Commit one atomic device registration, with owner from the authenticated user."""
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.repositories.device_token_repository import DeviceTokenRepository
from app.schemas.notification import DeviceTokenRequest


def _utcnow() -> datetime:
    return datetime.now(UTC)


def register_device_token(db: Session, user_id: UUID, payload: DeviceTokenRequest) -> None:
    # One aware UTC instant after authentication and before this write. It is a
    # registration timestamp, not a commit-order counter or an expiry decision.
    registered_at = _utcnow()
    try:
        DeviceTokenRepository(db).upsert(user_id, payload.fcm_token, payload.platform, registered_at)
        db.commit()
    except Exception:
        db.rollback()
        raise
