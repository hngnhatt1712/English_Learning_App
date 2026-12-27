"""Repository truy cập và quản lý dữ liệu bảng device_tokens."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.device_token import DeviceToken


class DeviceTokenRepository:
    """Quản lý các thao tác truy vấn và xóa thực thể DeviceToken."""

    def __init__(self, db: Session | Any) -> None:
        self.db = db
        self.session = db

    def delete_by_user_and_token(self, user_id: uuid.UUID, fcm_token: str) -> None:
        """Xóa token thiết bị theo cặp (user_id, fcm_token).

        Idempotent, không ném lỗi nếu không tìm thấy bản ghi.
        """
        stmt = delete(DeviceToken).where(
            DeviceToken.user_id == user_id,
            # Exact bytes, independent of collation, normalization or digest
            # collision. The owner predicate stays in the same DELETE statement.
            func.convert_to(DeviceToken.fcm_token, "UTF8") == func.convert_to(fcm_token, "UTF8"),
        )
        self.db.execute(stmt)

    def upsert(
        self, user_id: uuid.UUID, fcm_token: str, platform: str, registered_at: datetime,
    ) -> None:
        statement = insert(DeviceToken).values(
            user_id=user_id, fcm_token=fcm_token, platform=platform, updated_at=registered_at,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[func.device_token_fingerprint(DeviceToken.fcm_token)],
            set_={
                "user_id": statement.excluded.user_id,
                "platform": statement.excluded.platform,
                "updated_at": statement.excluded.updated_at,
            },
            # Fail closed on a fingerprint collision: never transfer a different
            # opaque token. Compare bytea, independent of database collation.
            where=func.convert_to(DeviceToken.fcm_token, "UTF8") == func.convert_to(statement.excluded.fcm_token, "UTF8"),
        ).returning(DeviceToken.id)
        # UUID/created_at defaults only take effect for insert. A conflict keeps
        # the original identity/token/created_at; onupdate is not used implicitly.
        if self.db.execute(statement).scalar_one_or_none() is None:
            raise RuntimeError("Device token fingerprint collision; registration was not applied")
