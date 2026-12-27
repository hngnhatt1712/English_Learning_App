"""Limits on POST /auth/login and /auth/register (contract 7.2). No database and no real waiting."""
import threading
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.mailer import get_email_sender
from app.core.rate_limit import MAX_KEYS, RateLimiter, auth_limiter
from app.database.session import get_db
from app.main import app
from app.schemas.password import ForgotPasswordResultDto, VerifyOtpResultDto
from app.services import auth_service, password_reset_service
from tests.conftest import assert_envelope, assert_error
from tests.factories import stored_user

TIMEOUT = 20
PASSWORD = "Synthetic1x"
LIMITS = {"LOGIN_ATTEMPTS_PER_MINUTE": 10, "AUTH_ATTEMPTS_PER_MINUTE_PER_IP": 60}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def limiter(clock):
    return RateLimiter(clock=clock)


# --- Counter ---


class SlowKey:
    """Gives other threads a turn at every dictionary access, so a missing lock always shows."""

    def __hash__(self):
        time.sleep(0.0001)
        return 1


def test_simultaneous_attempts_cannot_pass_the_limit():
    limiter, key, waits = RateLimiter(), SlowKey(), []
    start = threading.Barrier(20)

    def work():
        start.wait(TIMEOUT)
        for _ in range(10):
            waits.append(limiter.hit((key, 10)))

    threads = [threading.Thread(target=work, daemon=True) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(TIMEOUT)
    assert len(waits) == 200
    assert waits.count(0) == 10


def test_window_slides_and_the_wait_is_rounded_up(limiter, clock):
    assert [limiter.hit(("a", 10)) for _ in range(11)] == [0] * 10 + [60]
    clock.now += 59.5
    assert limiter.hit(("a", 10)) == 1
    clock.now += 0.5
    assert limiter.hit(("a", 10)) == 0


def test_attempts_across_a_minute_boundary_count_together(limiter, clock):
    for _ in range(5):
        assert limiter.hit(("a", 10)) == 0
    clock.now += 50
    for _ in range(5):
        assert limiter.hit(("a", 10)) == 0
    assert limiter.hit(("a", 10)) == 10
    clock.now += 10  # Only the first five have left the window.
    assert [limiter.hit(("a", 10)) for _ in range(6)] == [0] * 5 + [50]


def test_refused_attempts_do_not_extend_the_wait(limiter, clock):
    for _ in range(10):
        limiter.hit(("a", 10))
    for second in range(59):
        assert limiter.hit(("a", 10)) == 60 - second
        clock.now += 1
    clock.now += 1
    assert limiter.hit(("a", 10)) == 0


def test_refused_attempts_do_not_use_up_the_other_key(limiter):
    waits = [limiter.hit(("ip", 12), ("blocked", 10)) for _ in range(30)]
    assert waits.count(0) == 10
    assert [limiter.hit(("ip", 12), ("other", 10)) == 0 for _ in range(3)] == [True, True, False]


def test_the_longer_wait_wins(limiter, clock):
    limiter.hit(("early", 1))
    clock.now += 20
    limiter.hit(("late", 1))
    clock.now += 10
    assert limiter.hit(("early", 1), ("late", 1)) == limiter.hit(("late", 1), ("early", 1)) == 50


def test_memory_has_a_ceiling_and_expired_keys_are_removed(clock):
    limiter = RateLimiter(max_keys=100, clock=clock)
    limiter.hit(("busy", 100))
    for number in range(1000):
        limiter.hit((number, 1))
        limiter.hit(("busy", 5000))
        clock.now += 0.01
    assert len(limiter) == 100
    # The least recently used keys went first; a key in constant use stays.
    assert limiter.hit(("busy", 1)) > 0 and limiter.hit((999, 1)) > 0 and limiter.hit((901, 1)) > 0
    assert limiter.hit((900, 1)) == 0
    clock.now += 60
    limiter.hit(("new", 1))
    assert len(limiter) == 1


def test_production_ceiling_is_ten_thousand_keys():
    for number in range(MAX_KEYS + 5):
        auth_limiter.hit((number, 1))
    assert len(auth_limiter) == MAX_KEYS == 10_000


# --- Settings ---


def make_settings(**values):
    required = {"DATABASE_URL": "postgresql+psycopg2://unused", "JWT_SECRET_KEY": "test-only", "ENV": "development"}
    return Settings(_env_file=None, **required, **values)  # type: ignore[call-arg]


def test_default_limits(monkeypatch):
    for name in LIMITS:
        monkeypatch.delenv(name, raising=False)
    made = make_settings()
    assert {name: getattr(made, name) for name in LIMITS} == LIMITS


@pytest.mark.parametrize("name", LIMITS)
def test_limit_below_one_is_rejected(name):
    with pytest.raises(ValidationError) as caught:
        make_settings(**{name: 0})
    assert [error["loc"] for error in caught.value.errors()] == [(name,)]


# --- API ---


class Backend:
    """Stands in for the users table and Argon2, and counts how often they are used."""

    def __init__(self):
        self.user = stored_user(username="nhat", email="nhat@example.com")
        self.queries = self.hashes = 0

    def find(self, value):
        self.queries += 1
        return self.user if value in (self.user.username, self.user.email) else None

    def verify(self, password, _hashed):
        self.hashes += 1
        return password == PASSWORD


@pytest.fixture
def backend(monkeypatch, clock):
    fake = Backend()
    for name, value in LIMITS.items():
        monkeypatch.setattr(settings, name, value)  # .env may hold looser limits.
    monkeypatch.setattr(auth_limiter, "_clock", clock)
    monkeypatch.setattr(auth_service.UserRepository, "get_by_email", fake.find)
    monkeypatch.setattr(auth_service.UserRepository, "get_by_username", fake.find)
    monkeypatch.setattr(auth_service, "verify_password", fake.verify)
    monkeypatch.setattr(auth_service, "_get_dummy_hash", lambda: "unused")
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    return fake


def client(ip="testclient"):
    return TestClient(app, client=(ip, 50000))


def login(identifier="nhat", password="wrong", ip="testclient"):
    return client(ip).post("/api/v1/auth/login", json={"identifier": identifier, "password": password})


def register(ip="testclient"):
    account = {"username": "someone", "email": "nhat@example.com", "password": PASSWORD}
    return client(ip).post("/api/v1/auth/register", json=account)


def statuses(responses):
    return [response.status_code for response in responses]


def test_eleventh_login_gets_429_in_the_contract_envelope(backend, clock):
    assert statuses(login() for _ in range(10)) == [401] * 10
    clock.now += 20.5
    response = login()
    assert response.status_code == 429
    assert_error(response.json(), "rate-limited")
    assert response.json()["error"]["errors"] is None
    assert response.headers["Retry-After"] == "40"
    assert response.headers["X-Request-Id"] == response.json()["error"]["traceId"]
    clock.now += 39.5
    assert login().status_code == 401


def test_successful_logins_count_too(backend):
    answers = [login(password=PASSWORD) for _ in range(11)]
    assert statuses(answers) == [200] * 10 + [429]
    assert_envelope(answers[0].json())


def test_case_and_outer_spaces_do_not_give_a_new_quota(backend):
    spellings = ["nhat", "NHAT", " nhat ", "Nhat\t"]
    assert statuses(login(spellings[number % 4]) for number in range(10)) == [401] * 10
    assert statuses(login(spelling) for spelling in spellings) == [429] * 4


def test_other_accounts_and_other_addresses_are_not_affected(backend):
    assert statuses(login(ip="192.0.2.1") for _ in range(11))[-1] == 429
    assert login("someone_else", ip="192.0.2.1").status_code == 401
    assert login(password=PASSWORD, ip="192.0.2.2").status_code == 200


def test_429_is_the_same_for_known_and_unknown_accounts(backend):
    answers = []
    for identifier in ("nhat", "nobody"):
        response = [login(identifier) for _ in range(11)][-1]
        body = response.json()
        headers = dict(response.headers)
        assert body["error"].pop("traceId") == headers.pop("x-request-id")
        answers.append((response.status_code, body, headers))
    assert answers[0] == answers[1] and answers[0][0] == 429


def test_refused_requests_use_no_database_and_no_argon2(backend):
    for _ in range(10):
        login()
    assert (backend.queries, backend.hashes) == (10, 10)
    assert login().status_code == 429
    for number in range(50):
        login(f"other_{number}")
    used = backend.queries, backend.hashes
    assert used == (60, 60)
    assert statuses([login("fresh"), register()]) == [429, 429]
    assert (backend.queries, backend.hashes) == used


def test_login_and_register_share_the_address_quota(backend):
    assert statuses(register() for _ in range(30)) == [409] * 30
    assert statuses(login(f"user_{number}") for number in range(30)) == [401] * 30
    refused = [register(), login("user_new")]
    assert statuses(refused) == [429, 429]
    for response in refused:
        assert_error(response.json(), "rate-limited")
        assert response.headers["Retry-After"] == "60"
    assert statuses([register("192.0.2.9"), login("user_new", ip="192.0.2.9")]) == [409, 401]


def test_invalid_requests_are_not_counted(backend):
    assert statuses(login("   ") for _ in range(70)) == [422] * 70
    assert login().status_code == 401


def test_password_reset_never_answers_429(backend, monkeypatch):
    # The real sender refuses production mode, the default when ENV is not set (as in CI).
    monkeypatch.setitem(app.dependency_overrides, get_email_sender, lambda: None)
    monkeypatch.setattr(password_reset_service, "request_reset",
                        lambda *_, **__: ForgotPasswordResultDto(retry_after_seconds=60))
    monkeypatch.setattr(password_reset_service, "verify_otp",
                        lambda *_, **__: VerifyOtpResultDto(reset_token="opaque", expires_in_seconds=600))
    monkeypatch.setattr(password_reset_service, "reset_password", lambda *_, **__: None)
    for number in range(60):
        login(f"user_{number}")
    assert login("one_more").status_code == 429
    calls = {
        "forgot-password": {"email": "nhat@example.com"},
        "forgot-password/verify-otp": {"email": "nhat@example.com", "otp": "123456"},
        "reset-password": {"resetToken": "opaque", "newPassword": PASSWORD},
    }
    for path, body in calls.items():
        assert statuses(client().post(f"/api/v1/auth/{path}", json=body) for _ in range(70)) == [200] * 70


def test_openapi_declares_429_for_exactly_two_endpoints():
    found = {(method, path) for path, methods in app.openapi()["paths"].items()
             for method, operation in methods.items() if "429" in operation["responses"]}
    assert found == {("post", "/api/v1/auth/login"), ("post", "/api/v1/auth/register")}
