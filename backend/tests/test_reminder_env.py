"""Explicit dotenv boundary with synthetic files only."""
import json
import os
from unittest.mock import Mock

import pytest

from app.cli import send_reminders as cli
from app.services.cli_environment import load_env_file


def test_quoted_values_comments_spaces_and_precedence(tmp_path, monkeypatch, capsys):
    path = tmp_path / "synthetic config.env"
    path.write_text('FCM_ENABLED=true\nFCM_CREDENTIAL_MODE=adc\n'
                    'FCM_CREDENTIALS_PATH=""\nOWLA_REMINDER_DATABASE_URL="postgresql://127.0.0.1:9/test" # comment\n'
                    'SYNTHETIC_PATH="C:/some path/file.json"\n', encoding="utf-8")
    for key in ["FCM_CREDENTIAL_MODE", "FCM_CREDENTIALS_PATH", cli.EXECUTE_ENV, "SYNTHETIC_PATH"]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FCM_ENABLED", "false")
    assert cli.main(["--env-file", str(path), "--execute"]) == 3
    output = capsys.readouterr().out
    assert json.loads(output)["reason"] == "FCM_DISABLED"
    assert os.environ["SYNTHETIC_PATH"] == "C:/some path/file.json"
    assert "postgresql" not in output and "file.json" not in output
    assert cli.main(["--env-file", str(path), "--preflight"]) == 3


def test_env_help_missing_and_invalid_config_fail_before_io(tmp_path, monkeypatch, capsys):
    read, init, engine = Mock(side_effect=AssertionError), Mock(side_effect=AssertionError), Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "load_env_file", read)
    monkeypatch.setattr(cli, "firebase_service", init)
    monkeypatch.setattr(cli, "create_engine", engine)
    with pytest.raises(SystemExit) as result:
        cli.main(["--help", "--env-file", str(tmp_path / "private.env")])
    assert result.value.code == 0
    read.assert_not_called()
    capsys.readouterr()
    monkeypatch.setattr(cli, "load_env_file", load_env_file)
    assert cli.main(["--env-file", str(tmp_path / "missing.env"), "--execute"]) == 3
    assert json.loads(capsys.readouterr().out)["reason"] == "ENV_FILE_UNREADABLE"
    bad = tmp_path / "bad.env"
    bad.write_text("FCM_ENABLED=maybe\n", encoding="utf-8")
    monkeypatch.delenv("FCM_ENABLED", raising=False)
    assert cli.main(["--env-file", str(bad), "--execute"]) == 3
    assert json.loads(capsys.readouterr().out)["reason"] == "INVALID_FCM_ENABLED"
    init.assert_not_called()
    engine.assert_not_called()


def test_absent_option_does_not_search_or_load(monkeypatch, capsys):
    monkeypatch.setenv("FCM_ENABLED", "false")
    path = Mock(side_effect=AssertionError)
    monkeypatch.setattr("app.services.cli_environment.Path", path)
    assert cli.main([]) == 3
    assert json.loads(capsys.readouterr().out)["reason"] == "FCM_DISABLED"
    path.assert_not_called()
