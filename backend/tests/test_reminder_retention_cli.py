"""Retention CLI routes and explicit env-file with safe output."""
import json
from unittest.mock import Mock

from app.cli import send_reminders as cli


def test_retention_preflight_and_missing_target_do_not_open_engine(monkeypatch, capsys):
    engine = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "create_engine", engine)
    monkeypatch.delenv(cli.TARGET_ENV, raising=False)
    monkeypatch.delenv(cli.EXECUTE_ENV, raising=False)
    for args in [["--retention", "--dry-run"], ["--retention", "--execute"], ["--retention"]]:
        assert cli.main(args) == 3
        assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    engine.assert_not_called()
