"""A failed query must not put user data in the server log; guarded scratch PostgreSQL."""
import os

import pytest

if os.environ.get("ELA_RUN_DB_TESTS") != "1":
    pytest.skip("Set ELA_RUN_DB_TESTS=1 for guarded PostgreSQL", allow_module_level=True)

import traceback
from importlib.util import module_from_spec, spec_from_file_location

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.database import session
from app.main import app
from tests.scratch_schema import scratch_schema

ACCOUNT = {"username": "log_probe", "email": "log_probe@example.com", "password": "Synthetic1x"}


@pytest.fixture
def scratch(monkeypatch):
    """Run the app on the real engine settings of session.py, pointed at a scratch schema."""
    with scratch_schema("session_errors") as schema:
        monkeypatch.setattr(settings, "DATABASE_URL", schema.engine.url.render_as_string(hide_password=False))
        # A private copy: reloading the shared module would replace the get_db that every route uses.
        spec = spec_from_file_location("session_under_test", session.__file__)
        assert spec is not None and spec.loader is not None
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        monkeypatch.setitem(app.dependency_overrides, session.get_db, module.get_db)
        try:
            yield schema
        finally:
            module.engine.dispose()


def test_failed_insert_hides_account_data(scratch):
    with scratch.engine.begin() as conn:
        conn.execute(text("CREATE FUNCTION fail_insert() RETURNS trigger LANGUAGE plpgsql AS "
                          "'BEGIN RAISE EXCEPTION ''synthetic failure''; END'"))
        conn.execute(text("CREATE TRIGGER fail_insert BEFORE INSERT ON users "
                          "FOR EACH ROW EXECUTE FUNCTION fail_insert()"))

    # The server logs this same exception after it has answered 500.
    with pytest.raises(DBAPIError) as failed:
        TestClient(app).post("/api/v1/auth/register", json=ACCOUNT)
    logged = "".join(traceback.format_exception(failed.value))
    assert "synthetic failure" in logged and "INSERT INTO users" in logged  # Still enough to debug.

    assert isinstance(failed.value.params, dict)
    values = [str(value) for value in failed.value.params.values()]
    assert ACCOUNT["email"] in values and any(value.startswith("$") for value in values)  # The hash was sent.
    for secret in (*ACCOUNT.values(), *(value for value in values if value.startswith("$"))):
        assert secret not in logged

    response = TestClient(app, raise_server_exceptions=False).post("/api/v1/auth/register", json=ACCOUNT)
    assert response.status_code == 500 and response.json()["error"]["type"] == "internal-error"
    assert ACCOUNT["email"] not in response.text and "INSERT" not in response.text
