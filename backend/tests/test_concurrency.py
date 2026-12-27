"""Request limit and Argon2 limit. No database; every wait has a timeout so a bug fails, not hangs."""
import asyncio
import threading
import time

import pytest
from argon2.exceptions import VerifyMismatchError
from pydantic import ValidationError

from app.core import security
from app.core.concurrency import RequestLimitMiddleware
from app.core.config import Settings, settings
from app.main import app

TIMEOUT = 10
# Read once: a failed assert that mentions `settings` makes pytest print every secret in .env.
REQUEST_LIMIT = settings.MAX_CONCURRENT_REQUESTS
HASH_LIMIT = settings.MAX_CONCURRENT_PASSWORD_HASHES
LIMIT_FIELDS = ("DB_POOL_SIZE", "DB_MAX_OVERFLOW", "MAX_CONCURRENT_REQUESTS", "MAX_CONCURRENT_PASSWORD_HASHES")
REQUIRED = {"DATABASE_URL": "postgresql+psycopg2://unused", "JWT_SECRET_KEY": "test-only-secret", "ENV": "development"}


def http(path="/api/v1/home"):
    return {"type": "http", "path": path}


async def receive():
    return {"type": "http.request", "body": b"", "more_body": False}


async def send(_message):
    pass


class Probe:
    """Inner ASGI app that counts how many calls overlap, cleanup after the response included."""

    def __init__(self):
        self.running = self.peak = self.finished = 0
        self.fail = False

    async def __call__(self, scope, receive, send):
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(0.005)
            if self.fail:
                raise RuntimeError("request failed")
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            await asyncio.sleep(0.005)  # stands for get_db closing its session
            self.finished += 1
        finally:
            self.running -= 1


async def burst(middleware, count, **options):
    calls = (middleware(http(), receive, send) for _ in range(count))
    return await asyncio.wait_for(asyncio.gather(*calls, **options), TIMEOUT)


def run_threads(targets):
    """Run every target at once in daemon threads and return the errors they raised."""
    errors = []

    def guarded(target):
        try:
            target()
        except BaseException as error:  # noqa: BLE001 - the test asserts on it
            errors.append(error)

    threads = [threading.Thread(target=guarded, args=(target,), daemon=True) for target in targets]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + TIMEOUT * 2
    for thread in threads:
        thread.join(max(0, deadline - time.monotonic()))
    assert not any(thread.is_alive() for thread in threads), "threads are stuck"
    return errors


def test_limit_holds_until_cleanup_ends_and_every_request_finishes():
    probe = Probe()
    asyncio.run(burst(RequestLimitMiddleware(probe, limit=3), 20))
    assert (probe.peak, probe.finished) == (3, 20)


def test_failed_requests_give_their_slot_back():
    probe = Probe()
    middleware = RequestLimitMiddleware(probe, limit=3)

    async def scenario():
        probe.fail = True
        results = await burst(middleware, 10, return_exceptions=True)
        assert all(isinstance(result, RuntimeError) for result in results)
        probe.fail, probe.peak = False, 0
        await burst(middleware, 10)

    asyncio.run(scenario())
    assert (probe.peak, probe.finished) == (3, 10)


def test_cancelled_requests_give_their_slot_back():
    async def scenario():
        blocked, served = asyncio.Event(), []

        async def inner(scope, _receive, _send):
            if scope["path"] == "/blocked":
                await blocked.wait()
            served.append(scope["path"])

        middleware = RequestLimitMiddleware(inner, limit=1)
        tasks = [asyncio.create_task(middleware(http("/blocked"), receive, send)) for _ in range(2)]
        await asyncio.sleep(0.01)  # one task is running, the other waits for the slot
        for task in tasks:
            task.cancel()
        results = await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), TIMEOUT)
        assert all(isinstance(result, asyncio.CancelledError) for result in results)
        await asyncio.wait_for(middleware(http("/next"), receive, send), TIMEOUT)
        assert served == ["/next"]

    asyncio.run(scenario())


def test_static_files_and_lifespan_do_not_wait():
    async def scenario():
        release, served = asyncio.Event(), []

        async def inner(scope, _receive, _send):
            if scope.get("path") == "/slow":
                await release.wait()
            served.append(scope.get("path", scope["type"]))

        middleware = RequestLimitMiddleware(inner, limit=1, exempt_prefixes=("/static/media/",))
        slow = asyncio.create_task(middleware(http("/slow"), receive, send))
        await asyncio.sleep(0.01)
        api = asyncio.create_task(middleware(http("/health"), receive, send))

        await asyncio.wait_for(middleware(http("/static/media/a.mp3"), receive, send), TIMEOUT)
        await asyncio.wait_for(middleware({"type": "lifespan"}, receive, send), TIMEOUT)
        assert served == ["/static/media/a.mp3", "lifespan"]

        release.set()
        await asyncio.wait_for(asyncio.gather(slow, api), TIMEOUT)
        assert served[2:] == ["/slow", "/health"]

    asyncio.run(scenario())


def test_one_middleware_serves_several_event_loops():
    async def inner(_scope, _receive, _send):
        await asyncio.sleep(0.005)

    middleware = RequestLimitMiddleware(inner, limit=2)
    # Eight requests for two slots, so every loop really has to wait on its semaphore.
    assert run_threads([lambda: asyncio.run(burst(middleware, 8))] * 4) == []


def test_real_app_uses_the_configured_limit():
    outermost = app.user_middleware[0]
    assert outermost.cls is RequestLimitMiddleware
    assert outermost.kwargs == {"limit": REQUEST_LIMIT, "exempt_prefixes": ("/static/media/",)}


def test_hash_and_verify_share_one_limit(monkeypatch):
    class FakeHasher:
        def __init__(self):
            self.lock = threading.Lock()
            self.running = self.peak = self.calls = 0

        def work(self):
            with self.lock:
                self.calls += 1
                self.running += 1
                self.peak = max(self.peak, self.running)
            time.sleep(0.05)
            with self.lock:
                self.running -= 1

        def hash(self, _password):
            self.work()
            return "hashed"

        def verify(self, _hashed, password):
            self.work()
            if password == "wrong":
                raise VerifyMismatchError
            return True

    hasher = FakeHasher()
    monkeypatch.setattr(security, "_ph", hasher)
    results = []
    calls = [
        lambda: results.append(security.hash_password("right")),
        lambda: results.append(security.verify_password("wrong", "hashed")),
    ] * 5
    assert run_threads(calls) == []
    assert hasher.calls == 10
    assert hasher.peak == HASH_LIMIT
    assert results.count("hashed") == 5 and results.count(False) == 5


def make_settings(**values):
    return Settings(_env_file=None, **REQUIRED, **values)  # type: ignore[call-arg]


def test_limit_defaults(monkeypatch):
    for name in LIMIT_FIELDS:
        monkeypatch.delenv(name, raising=False)
    configured = make_settings()
    defaults = [getattr(configured, name) for name in LIMIT_FIELDS]
    assert defaults == [5, 10, 12, 2]


def test_request_limit_below_the_pool_is_accepted():
    limit = make_settings(DB_POOL_SIZE=5, DB_MAX_OVERFLOW=10, MAX_CONCURRENT_REQUESTS=14).MAX_CONCURRENT_REQUESTS
    assert limit == 14


@pytest.mark.parametrize("limit", [15, 16])
def test_request_limit_reaching_the_pool_stops_startup(limit):
    with pytest.raises(ValidationError) as caught:
        make_settings(DB_POOL_SIZE=5, DB_MAX_OVERFLOW=10, MAX_CONCURRENT_REQUESTS=limit)
    message = str(caught.value)
    assert all(name in message for name in LIMIT_FIELDS[:3])
    # Startup errors go to the server log, so the values from .env must stay out of them.
    assert not any(secret in message for secret in (REQUIRED["DATABASE_URL"], REQUIRED["JWT_SECRET_KEY"]))
