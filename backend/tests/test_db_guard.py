"""No-DB tests for tests/db_guard.py: every engine is a fake, no connection is ever opened."""
from __future__ import annotations

import io
import os
from contextlib import redirect_stdout
from types import SimpleNamespace
from typing import Any, Self

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import URL, make_url

from tests import db_guard
from tests.db_guard import (
    STATE_AT_REVISION,
    STATE_DRIFT,
    STATE_EMPTY,
    STATE_HAS_DATA,
    Inventory,
    UnsafeTargetError,
)

FAKE_USER = "fakeuser_t1c"
FAKE_PASSWORD = "fake-password-not-real-123"


def _url(host: str = "localhost", database: str = "english_app", driver: str = "postgresql+psycopg2") -> URL:
    return URL.create(driver, username=FAKE_USER, password=FAKE_PASSWORD, host=host, port=5432, database=database)


class _FakeResult:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalar(self) -> Any:
        return self._value


class _FakeConnection:
    def __init__(self, log: list[str], scratch_exists: bool) -> None:
        self._log = log
        self._scratch_exists = scratch_exists

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _FakeResult:
        sql = str(statement)
        self._log.append(sql)
        if "pg_is_in_recovery" in sql:
            return _FakeResult(False)
        if "pg_database" in sql:
            return _FakeResult(1 if self._scratch_exists else None)
        return _FakeResult(None)


class _FakeEngine:
    def __init__(self, log: list[str], scratch_exists: bool) -> None:
        self._log = log
        self._scratch_exists = scratch_exists
        self.dialect = postgresql.psycopg2.dialect()

    def connect(self) -> _FakeConnection:
        return _FakeConnection(self._log, self._scratch_exists)

    def dispose(self) -> None:
        return None


def _install_fake_engine(monkeypatch: pytest.MonkeyPatch, scratch_exists: bool = False) -> tuple[list[str], list[URL]]:
    log: list[str] = []
    created: list[URL] = []

    def fake_create_engine(url: URL, **_: Any) -> _FakeEngine:
        created.append(url)
        return _FakeEngine(log, scratch_exists)

    monkeypatch.setattr(db_guard, "create_engine", fake_create_engine)
    return log, created


def _forbid_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> None:
        raise AssertionError("no engine may be created")

    monkeypatch.setattr(db_guard, "create_engine", boom)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_assert_local_postgres_accepts_local_hosts(host: str) -> None:
    db_guard.assert_local_postgres(_url(host=host))


@pytest.mark.parametrize("host", ["db.example.com", "10.0.0.5", ""])
def test_assert_local_postgres_rejects_remote_hosts(host: str) -> None:
    with pytest.raises(UnsafeTargetError):
        db_guard.assert_local_postgres(_url(host=host))


@pytest.mark.parametrize("driver", ["sqlite", "mysql+pymysql"])
def test_assert_local_postgres_rejects_non_postgres_driver(driver: str) -> None:
    with pytest.raises(UnsafeTargetError):
        db_guard.assert_local_postgres(_url(driver=driver))


@pytest.mark.parametrize("database", ["app_prod", "LIVE_db", "Staging_app", "myprodcopy"])
def test_assert_local_postgres_rejects_risky_database_names(database: str) -> None:
    with pytest.raises(UnsafeTargetError):
        db_guard.assert_local_postgres(_url(database=database))


def test_scratch_name_has_fixed_suffix() -> None:
    assert db_guard.scratch_database_name("english_app") == "english_app_scratch_t1"
    assert db_guard.scratch_database_name("English_App") == "english_app_scratch_t1"


@pytest.mark.parametrize("name", ["my db", "app'x", "app;drop", "ứng_dụng", "a" * 60])
def test_scratch_name_rejects_unsafe_identifiers(name: str) -> None:
    with pytest.raises(UnsafeTargetError):
        db_guard.scratch_database_name(name)


def test_assert_scratch_requires_suffix_and_differs_from_real() -> None:
    with pytest.raises(UnsafeTargetError):
        db_guard.assert_scratch(_url(database="english_app"))
    with pytest.raises(UnsafeTargetError):
        db_guard.assert_scratch(_url(database="english_app_scratch_t1"), real_database="english_app_scratch_t1")
    with pytest.raises(UnsafeTargetError):
        db_guard.assert_scratch(_url(host="db.example.com", database="english_app_scratch_t1"))
    db_guard.assert_scratch(_url(database="english_app_scratch_t1"), real_database="english_app")


def test_masked_has_no_credentials() -> None:
    text_out = db_guard.masked(_url())
    assert FAKE_USER not in text_out
    assert FAKE_PASSWORD not in text_out
    assert text_out == "postgresql+psycopg2://***@localhost:5432/english_app"


def test_create_scratch_executes_only_validated_quoted_ddl(monkeypatch: pytest.MonkeyPatch) -> None:
    log, created = _install_fake_engine(monkeypatch)
    result = db_guard.create_scratch_database(_url())
    assert result.database == "english_app_scratch_t1"
    assert all(url.database == "postgres" for url in created)
    ddl = [sql for sql in log if "pg_is_in_recovery" not in sql]
    assert len(ddl) == 2
    assert "pg_database" in ddl[0] and ddl[0].startswith("SELECT")
    assert ddl[1] == 'CREATE DATABASE "english_app_scratch_t1"'

    _forbid_engine(monkeypatch)
    with pytest.raises(UnsafeTargetError):
        db_guard.create_scratch_database(_url(host="db.example.com"))


def test_drop_refuses_non_scratch_before_any_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_engine(monkeypatch)
    with pytest.raises(UnsafeTargetError):
        db_guard.drop_scratch_database(_url(database="english_app"), "english_app")
    with pytest.raises(UnsafeTargetError):
        db_guard.drop_scratch_database(_url(database="english_app_scratch_t1"), "english_app_scratch_t1")


def test_create_scratch_refuses_when_already_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    log, _ = _install_fake_engine(monkeypatch, scratch_exists=True)
    with pytest.raises(UnsafeTargetError):
        db_guard.create_scratch_database(_url())
    assert not any("CREATE" in sql for sql in log)


@pytest.mark.parametrize(
    ("tables", "versions", "expected"),
    [
        (set(), [], STATE_EMPTY),
        ({"alembic_version", "users"}, ["rev_b"], STATE_AT_REVISION),
        ({"alembic_version", "users"}, ["unknown_rev"], STATE_DRIFT),
        ({"users", "levels"}, [], STATE_DRIFT),
        ({"alembic_version", "users"}, ["rev_a", "rev_b"], STATE_DRIFT),
    ],
)
def test_classify_state(tables: set[str], versions: list[str], expected: str) -> None:
    assert db_guard.classify_state(tables, versions, {"rev_a", "rev_b"}) == expected


def test_has_data_ignores_alembic_version() -> None:
    assert db_guard.has_data({"alembic_version": 1, "users": 0}) is False
    assert db_guard.has_data({"alembic_version": 1, "users": 3}) is True


def test_ensure_command_allowed_matrix() -> None:
    for cmd in ("upgrade", "downgrade", "check", "current"):
        db_guard.ensure_command_allowed(cmd, "scratch")
    for cmd in ("check", "current"):
        db_guard.ensure_command_allowed(cmd, "real")
    for cmd in ("downgrade", "stamp", "upgrade", "revision"):
        with pytest.raises(UnsafeTargetError):
            db_guard.ensure_command_allowed(cmd, "real")
    for cmd in ("stamp", "revision"):
        with pytest.raises(UnsafeTargetError):
            db_guard.ensure_command_allowed(cmd, "scratch")
    with pytest.raises(UnsafeTargetError):
        db_guard.ensure_command_allowed("check", "other")


def _fake_inventory(row_counts: dict[str, int], versions: list[str]) -> Inventory:
    return Inventory(database="english_app", server_version="16", in_recovery=False, row_counts=row_counts, versions=versions)


def test_apply_real_requires_matching_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_engine(monkeypatch)
    calls: list[str] = []

    def record_inventory(_u: URL) -> Inventory:
        calls.append("inventory")
        return _fake_inventory({}, [])

    with pytest.raises(UnsafeTargetError):
        db_guard.apply_real(
            "wrong_name",
            real=_url(),
            inventory_fn=record_inventory,
            revisions={"rev_a"},
            upgrade_fn=lambda _u: calls.append("upgrade"),
        )
    assert calls == []


def test_apply_real_refuses_drift_and_has_data() -> None:
    upgrades: list[URL] = []

    def run(row_counts: dict[str, int], versions: list[str], allow: bool) -> str:
        return db_guard.apply_real(
            "english_app",
            allow,
            real=_url(),
            inventory_fn=lambda _u: _fake_inventory(row_counts, versions),
            revisions={"rev_a"},
            upgrade_fn=upgrades.append,
        )

    with pytest.raises(UnsafeTargetError):
        run({"users": 0}, [], False)  # DRIFT
    with pytest.raises(UnsafeTargetError):
        run({"alembic_version": 1, "users": 2}, ["rev_a"], False)  # HAS_DATA
    assert upgrades == []
    assert run({"alembic_version": 1, "users": 2}, ["rev_a"], True) == STATE_HAS_DATA
    assert run({}, [], False) == STATE_EMPTY
    assert run({"alembic_version": 1, "users": 0}, ["rev_a"], False) == STATE_AT_REVISION
    assert len(upgrades) == 3


def test_point_settings_at_changes_only_database_name_check() -> None:
    fake_settings = SimpleNamespace(DATABASE_URL=_url().render_as_string(hide_password=False))
    target = _url(database="english_app_scratch_t1")
    db_guard.point_settings_at(target, fake_settings)
    assert make_url(fake_settings.DATABASE_URL).database == "english_app_scratch_t1"

    class _StickySettings:
        """Settings object that ignores writes, simulating a failed re-point."""

        _url: str

        def __init__(self) -> None:
            object.__setattr__(self, "_url", _url().render_as_string(hide_password=False))

        @property
        def DATABASE_URL(self) -> str:
            return self._url

        def __setattr__(self, name: str, value: object) -> None:
            return None

    sticky = _StickySettings()
    with pytest.raises((UnsafeTargetError, AttributeError)):
        db_guard.point_settings_at(target, sticky)


def test_apply_safe_timeouts_sets_expected_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGCONNECT_TIMEOUT", raising=False)
    monkeypatch.delenv("PGOPTIONS", raising=False)
    db_guard.apply_safe_timeouts()
    assert os.environ["PGCONNECT_TIMEOUT"] == "5"
    assert "lock_timeout=5000" in os.environ["PGOPTIONS"]
    assert "statement_timeout=120000" in os.environ["PGOPTIONS"]


def test_cli_output_never_contains_credentials() -> None:
    url = _url()
    lines = db_guard.format_describe(url, db_guard.gate_results(url), "english_app_scratch_t1")
    lines += db_guard.format_inventory(url, _fake_inventory({"users": 1001, "levels": 3}, []), STATE_DRIFT)
    message = db_guard.scrub(f"connection failed for user \"{FAKE_USER}\" via {url.render_as_string(hide_password=False)}", url)
    lines.append(message)
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        db_guard._emit(lines)
    output = buffer.getvalue()
    assert FAKE_USER not in output
    assert FAKE_PASSWORD not in output
    assert "password" not in output.lower()
    assert "***@localhost:5432/english_app" in output
    assert "1000+ rows" in output
