"""The shared fake user must look like a stored row, or auth tests fail for the wrong reason."""
from uuid import UUID

import pytest

from app.models.user import User
from tests.factories import stored_user


def test_stored_user_has_a_value_for_every_required_column():
    user = stored_user()
    missing = [column.name for column in User.__table__.columns
               if not column.nullable and getattr(user, column.name) is None]
    assert missing == [], "Add the new required User columns to tests/factories.py"


def test_stored_user_keeps_overrides_and_rejects_unknown_columns():
    user = stored_user(id=UUID(int=7), username="learner", auth_version=3)
    assert (user.id, user.username, user.auth_version) == (UUID(int=7), "learner", 3)
    assert stored_user().id != stored_user().id
    with pytest.raises(TypeError):
        stored_user(auth_versoin=1)
