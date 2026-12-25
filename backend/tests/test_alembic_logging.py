"""Running Alembic inside the test process must leave the application loggers alone."""
import io
import logging
from collections.abc import Iterator

import pytest
from alembic.config import Config

import app.main  # noqa: F401  # Creates the application loggers.
from alembic import command
from tests import db_guard


@pytest.fixture
def restored_logging() -> Iterator[None]:
    """fileConfig still installs its own root handler, so put the root logger back."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def _app_loggers() -> dict[str, logging.Logger]:
    return {name: item for name, item in logging.Logger.manager.loggerDict.items()
            if name.split(".")[0] == "app" and isinstance(item, logging.Logger)}


def test_migration_command_does_not_disable_application_loggers(restored_logging: None) -> None:
    config: Config = db_guard.alembic_config()
    assert config.config_file_name is not None, "Without the ini file env.py never calls fileConfig"
    config.output_buffer = io.StringIO()  # Offline mode prints SQL and opens no connection.
    before = _app_loggers()
    assert before
    assert [name for name, item in before.items() if item.disabled] == [], "An earlier test disabled these loggers"

    command.upgrade(config, "head", sql=True)

    assert "CREATE TABLE users" in config.output_buffer.getvalue()
    assert logging.getLogger("alembic").level == logging.INFO, "fileConfig did not run"
    assert [name for name, item in before.items() if item.disabled] == []
