"""Bodies above 1 MB get 413 payload-too-large in the standard envelope (contract 3.3, 4.4). No database."""
import asyncio

import httpx
import pytest

from app.core.body_limit import MAX_BODY_BYTES, BodyLimitMiddleware
from app.core.concurrency import RequestLimitMiddleware
from app.database.session import get_db
from app.main import app
from tests.conftest import assert_error

LOGIN = "/api/v1/auth/login"
CHUNK = 65_536


class Chunks:
    """An unsized request body: httpx then sends it chunked, without Content-Length."""

    def __init__(self, size):
        self.size = size
        self.sent = 0

    async def __aiter__(self):
        yield b"{}"
        self.sent = 2
        while self.sent < self.size:
            part = b" " * min(CHUNK, self.size - self.sent)
            self.sent += len(part)
            yield part


@pytest.fixture(autouse=True)
def no_database():
    app.dependency_overrides[get_db] = lambda: None
    yield
    app.dependency_overrides.pop(get_db, None)


def post(content):
    async def call():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(LOGIN, content=content, headers={"Content-Type": "application/json"})

    return asyncio.run(asyncio.wait_for(call(), 30))


def sized(size):
    return b"{}".ljust(size)


def assert_too_large(response):
    assert response.status_code == 413
    body = response.json()
    assert_error(body, "payload-too-large")
    assert body["message"] == "Payload Too Large"
    assert body["error"]["errors"] is None
    assert response.headers["X-Request-Id"] == body["error"]["traceId"]


def test_limit_is_the_contract_value():
    assert MAX_BODY_BYTES == 1_048_576


def test_content_length_above_the_limit():
    response = post(sized(MAX_BODY_BYTES + 1))
    assert response.request.headers["Content-Length"] == str(MAX_BODY_BYTES + 1)
    assert_too_large(response)


def test_chunked_body_above_the_limit_stops_being_read():
    body = Chunks(MAX_BODY_BYTES * 4)
    response = post(body)
    assert "Content-Length" not in response.request.headers
    assert_too_large(response)
    assert body.sent <= MAX_BODY_BYTES + CHUNK


@pytest.mark.parametrize("content", [sized(MAX_BODY_BYTES), Chunks(MAX_BODY_BYTES)], ids=["sized", "chunked"])
def test_body_of_exactly_the_limit_is_read(content):
    response = post(content)
    # The padded "{}" was parsed: the route complains about missing fields, not about the size.
    assert response.status_code == 422
    assert_error(response.json(), "validation-error", "REQUIRED")


def test_middleware_order_from_the_outside_in():
    classes = [middleware.cls for middleware in app.user_middleware]
    assert len(classes) == 3
    assert classes[0] is RequestLimitMiddleware
    assert classes[2] is BodyLimitMiddleware
