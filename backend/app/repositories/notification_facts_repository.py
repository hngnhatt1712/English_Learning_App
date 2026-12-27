"""Read only device presence for one user, without loading token identities."""
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models.device_token import DeviceToken


class NotificationFactsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def has_registered_device(self, user_id: UUID) -> bool:
        statement = select(exists().where(DeviceToken.user_id == user_id))
        return bool(self.db.scalar(statement))
