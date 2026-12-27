"""/health and OpenAPI must report the same version, taken from one constant."""
import pytest
from fastapi.testclient import TestClient

from app.core.version import APP_VERSION
from app.database.session import get_db
from app.main import app


class FakeSession:
    def execute(self, _statement):
        return None


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = FakeSession
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_health_and_openapi_report_the_same_version(client):
    health = client.get("/health")
    openapi = client.get("/openapi.json")
    assert (health.status_code, openapi.status_code) == (200, 200)
    assert health.json()["data"]["version"] == APP_VERSION
    assert openapi.json()["info"]["version"] == APP_VERSION
