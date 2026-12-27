"""CLI contract and offline crash examples."""
import json
import os
import subprocess
import sys
from datetime import datetime
from unittest.mock import Mock
from uuid import UUID

import pytest

from app.cli import send_reminders as cli
from app.services.reminder_preview import (
    InvalidPreviewTarget,
    PreviewCounts,
    scratch_target,
)
from app.services.streak_service import today_vn
from tests.notification_fakes import FakeNotificationTransport


def test_offline_entry_points_in_clean_process():
    code = """
import os, runpy, sys
from unittest.mock import patch
from sqlalchemy.engine import Engine
def guard(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo'):
        raise AssertionError('network')
    if event == 'open' and str(args[0]).endswith('.env'):
        raise AssertionError('dotenv')
    if event == 'import' and args[0].split('.')[0] in {'google', 'firebase_admin'}:
        raise AssertionError('SDK')
sys.addaudithook(guard)
with patch.object(Engine, 'connect', side_effect=AssertionError('DB')) as connection:
    for args, expected in [(['--help'], 0), ([], 3), (['--execute'], 3), (['--dry-run'], 3)]:
        sys.argv = ['send_reminders', *args]
        try:
            runpy.run_module('app.cli.send_reminders', run_name='__main__')
        except SystemExit as exc:
            assert exc.code == expected
        else:
            raise AssertionError('exit')
    connection.assert_not_called()
assert 'app.core.config' not in sys.modules and 'app.database.session' not in sys.modules
"""
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE", "APPDATA",
    }}
    result = subprocess.run([sys.executable, "-B", "-"], input=code, env=env,
                            capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stderr
    reports = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    assert [r["mode"] for r in reports] == ["preflight", "execute", "dry-run"]
    assert reports[-1]["reason"] == "SCRATCH_TARGET_REQUIRED"
    assert all(r["open_decisions"] == {} and r["policy_approval"] == "S10-BE-08B/15" for r in reports)


@pytest.mark.parametrize("args", [[], ["--preflight"], ["--execute"]])
def test_gate_precedes_source_or_transport(monkeypatch, capsys, args):
    monkeypatch.delenv("FCM_ENABLED", raising=False)
    monkeypatch.setenv(cli.TARGET_ENV, "postgresql://127.0.0.1:9/preview_scratch_t1")
    read = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "read_preview", read)
    assert cli.main(args) == 3
    read.assert_not_called()
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "blocked" and report["policy_approval"] == "S10-BE-08B/15"
    assert report["preview"] is None and report["reason"] == "FCM_DISABLED"
    assert report["open_decisions"] == {}
    assert report["dry_run_target"] == ("unchecked" if args == ["--execute"] else "syntax_valid")


@pytest.mark.parametrize("value", [
    "bad-sensitive-value", "sqlite:///preview_scratch_t1",
    "postgresql://example.test:5432/preview_scratch_t1", "postgresql://127.0.0.1/app_scratch_t1",
    "postgresql://127.0.0.1:5432/dev", "postgresql://127.0.0.1:5432/live_scratch_t1",
    "postgresql://127.0.0.1:5432/x_scratch_t1?host=elsewhere",
    "postgresql://127.0.0.1:bad/x_scratch_t1",
])
def test_invalid_target_is_rejected_without_echo(value, monkeypatch, capsys):
    with pytest.raises(InvalidPreviewTarget):
        scratch_target(value)
    monkeypatch.setenv(cli.TARGET_ENV, value)
    assert cli.main(["--dry-run"]) == 3
    output = capsys.readouterr()
    assert value not in output.out + output.err
    assert json.loads(output.out)["reason"] == "INVALID_SCRATCH_TARGET"


@pytest.mark.parametrize("args", [["--execute", "--dry-run"], ["--exe"], ["--limit", "501"],
                                   ["--batch-size", "0"], ["--token", "private"], ["--limit", "private"]])
def test_usage_error_hides_argument_values(args, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2 and "private" not in capsys.readouterr().err


def test_preview_reports_policy_plan_without_attempt(capsys, monkeypatch):
    monkeypatch.setenv(cli.TARGET_ENV, "synthetic-test-input")
    read = Mock(return_value=PreviewCounts(2, 2, 2, 2, True, 3, 6))
    monkeypatch.setattr(cli, "read_preview", read)
    assert cli.main(["--dry-run", "--limit", "2", "--batch-size", "1"]) == 0
    report = json.loads(capsys.readouterr().out)
    cutoff = datetime.fromisoformat(report["cutoff"])
    read.assert_called_once_with("synthetic-test-input", cutoff, 2, 1)
    assert UUID(report["run_id"]).version == 4 and report["duration_ms"] >= 0
    assert report["business_date"] == today_vn(cutoff).isoformat()
    assert report["preview"]["users_with_due_content"] == 2
    assert report["events_planned"] == 3 and report["recipients_planned"] == 6
    assert all(report[k] == 0 for k in ("claimed",
                                        "attempted", "accepted", "skipped", "failed", "unknown"))


def test_read_failure_is_separate_and_sanitized(capsys, monkeypatch):
    monkeypatch.setenv(cli.TARGET_ENV, "private-source")
    monkeypatch.setattr(cli, "read_preview", Mock(side_effect=RuntimeError("private-exception")))
    assert cli.main(["--dry-run"]) == 1
    output = capsys.readouterr()
    assert "private" not in output.out + output.err
    report = json.loads(output.out)
    assert report["status"] == "failure" and report["reason"] == "PREVIEW_FAILED"
    assert report["preview"] is None and report["failed"] == 0


@pytest.mark.parametrize("crash,visible,calls", [
    ("before_claim", "pending", 0), ("after_claim", "claimed", 0),
    ("after_marker", "attempt_marked", 0), ("lost_reply", "attempt_marked", 1),
    ("persist_failed", "attempt_marked", 1), ("before_report", "receipt_saved", 1),
])
def test_simulated_crash_observations(crash, visible, calls):
    # Design evidence only. Even a caller with a durable attempt marker
    # cannot distinguish the three attempt_marked cases after restart.
    transport = FakeNotificationTransport()
    receipt = {"simulated": True, "state": "pending"}
    data = {"type": "daily_reminder", "deepLink": "englishlearning://home", "title": "T", "body": "B"}

    def interrupt(stage):
        if crash == stage:
            raise InterruptedError(stage)

    def simulate(send):
        interrupt("before_claim")
        receipt["state"] = "claimed"
        interrupt("after_claim")
        receipt["state"] = "attempt_marked"
        interrupt("after_marker")
        synthetic_id = send(token="synthetic-target", data=data)
        interrupt("lost_reply")
        assert synthetic_id.startswith("synthetic-")
        interrupt("persist_failed")
        receipt["state"] = "receipt_saved"
        interrupt("before_report")

    with pytest.raises(InterruptedError, match=crash):
        simulate(transport.send)
    assert receipt == {"simulated": True, "state": visible}
    assert len(transport.requests) == calls
