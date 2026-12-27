"""Plain objects shared by tests that run without a database."""
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.models.user import User


def stored_user(**values: Any) -> User:
    """A ``User`` as PostgreSQL returns it.

    ``User(...)`` alone leaves server defaults such as ``auth_version`` at ``None``
    until the row is inserted, so a token issued for it is rejected with 401.
    ``test_factories`` fails when a new required column is missing here.
    """
    user_id = values.pop("id", None) or uuid4()
    return User(**{
        "id": user_id,
        "username": f"user_{user_id.hex}",
        "email": f"{user_id.hex}@example.test",
        "password_hash": "test-only",
        "auth_version": 0,
        "password_changed_at": None,
        "selected_level_id": None,
        "current_streak": 0,
        "last_learning_date": None,
        "created_at": datetime(2026, 10, 1, tzinfo=UTC),
        **values,
    })
