"""Policy clock boundaries and isolated Firebase composition (no external I/O)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import product
from unittest.mock import Mock
from uuid import uuid4

import pytest
from firebase_admin import App, credentials
from google.auth.credentials import AnonymousCredentials

from app.cli import send_reminders as cli
from app.services import reminder_runtime as runtime
from app.services.notification_facts_service import NotificationFacts
from app.services.reminder_policy import eligible_types
from app.services.streak_service import today_vn

NOW = datetime(2026, 12, 4, 13, tzinfo=UTC)  # 20:00 Vietnam


def facts(now=NOW, daily=True, review=True, learned=False, due=2):
    return NotificationFacts(uuid4(), now, today_vn(now), None, learned, daily, "20:00", review, due, True)


@pytest.mark.parametrize("daily,review,learned,due", list(product([False, True], [False, True], [False, True], [0, 1])))
def test_switches_and_content(daily, review, learned, due):
    kinds = eligible_types(facts(daily=daily, review=review, learned=learned, due=due), today_vn(NOW))
    assert ("daily_reminder" in kinds) == (daily and not learned)
    assert ("review_due" in kinds) == (review and due > 0)
    assert len(kinds) == len(set(kinds))


@pytest.mark.parametrize("hour,minute,second,eligible", [(12, 59, 59, False), (13, 0, 0, True),
                                                        (16, 59, 59, True), (17, 0, 0, False)])
def test_window(hour, minute, second, eligible):
    now = NOW.replace(hour=hour, minute=minute, second=second)
    assert bool(eligible_types(facts(now), today_vn(NOW))) is eligible


@pytest.mark.parametrize("flag,mode,path,code", [
    ("false", "", "", "FCM_DISABLED"), ("yes", "", "", "INVALID_FCM_ENABLED"),
    ("true", "", "", "INVALID_FCM_CREDENTIAL_MODE"), ("true", "file", "", "INVALID_FCM_CREDENTIAL_MODE"),
    ("true", "adc", "wrong", "INVALID_FCM_CREDENTIAL_MODE"),
])
def test_config_failure_precedes_engine_or_init(flag, mode, path, code, monkeypatch, capsys):
    monkeypatch.setenv("FCM_ENABLED", flag)
    monkeypatch.setenv("FCM_CREDENTIAL_MODE", mode)
    monkeypatch.setenv("FCM_CREDENTIALS_PATH", path)
    init, engine = Mock(side_effect=AssertionError), Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "firebase_service", init)
    monkeypatch.setattr(cli, "create_engine", engine)
    assert cli.main(["--execute"]) == 3 and code in capsys.readouterr().out
    init.assert_not_called()
    engine.assert_not_called()


@pytest.mark.parametrize("mode", ["file", "adc"])
def test_explicit_init_once_under_concurrent_calls(mode, monkeypatch):
    import firebase_admin
    monkeypatch.setattr(runtime, "_cached", None)
    config = runtime.FirebaseConfig(mode, "synthetic-path" if mode == "file" else "")
    cred = Mock(project_id="offline-project")
    file, adc = Mock(return_value=cred), Mock(return_value=cred)
    app = App("offline", AnonymousCredentials(), {"projectId": "offline-project"})
    init = Mock(return_value=app)
    monkeypatch.setattr(credentials, "Certificate", file)
    monkeypatch.setattr(credentials, "ApplicationDefault", adc)
    monkeypatch.setattr(firebase_admin, "initialize_app", init)
    with ThreadPoolExecutor(4) as pool:
        services = list(pool.map(runtime.firebase_service, [config] * 8))
    assert all(service is services[0] for service in services)
    assert file.call_count == (mode == "file") and adc.call_count == (mode == "adc")
    cred.get_credential.assert_called_once()
    init.assert_called_once_with(cred, {"httpTimeout": 15, "projectId": "offline-project"}, name="owla-reminders")


def test_invalid_file_does_not_fall_back_or_claim(monkeypatch, capsys):
    monkeypatch.setattr(runtime, "_cached", None)
    monkeypatch.setenv("FCM_ENABLED", "true")
    monkeypatch.setenv("FCM_CREDENTIAL_MODE", "file")
    monkeypatch.setenv("FCM_CREDENTIALS_PATH", "private-synthetic-path")
    monkeypatch.setenv(cli.EXECUTE_ENV, "postgresql://127.0.0.1:9/offline")
    bad, adc, engine = Mock(side_effect=ValueError("private-detail")), Mock(), Mock()
    monkeypatch.setattr(credentials, "Certificate", bad)
    monkeypatch.setattr(credentials, "ApplicationDefault", adc)
    monkeypatch.setattr(cli, "create_engine", engine)
    assert cli.main(["--preflight"]) == 0 and "CONFIG_PRESENT_UNVERIFIED" in capsys.readouterr().out
    bad.assert_not_called()
    assert cli.main(["--execute"]) == 3
    output = capsys.readouterr().out
    assert "FCM_INIT_FAILED" in output and "private" not in output
    bad.assert_called_once()
    adc.assert_not_called()
    engine.assert_not_called()
