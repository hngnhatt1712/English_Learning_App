"""Explicit dotenv loading for operator commands; process values win."""
import os
from pathlib import Path

from dotenv import dotenv_values

from app.services.reminder_runtime import RuntimeConfigError


def load_env_file(path: str | None) -> None:
    if path is None:
        return
    try:
        with Path(path).open(encoding="utf-8") as stream:
            # Disable interpolation so values cannot silently pull secrets from
            # another source. python-dotenv handles quoting/comments/spaces.
            values = dotenv_values(stream=stream, interpolate=False)
    except (OSError, UnicodeError):
        raise RuntimeConfigError("ENV_FILE_UNREADABLE") from None
    for name, value in values.items():
        if value is not None:
            os.environ.setdefault(name, value)
