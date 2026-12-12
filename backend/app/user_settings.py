"""
Settings the user saves from the app: for now, the Anthropic API key.

They are kept in a small JSON file next to the database, so they live wherever
the rest of the user's data lives: the project folder, the Docker data volume,
or the desktop app's data folder.
"""

import json
import os
from pathlib import Path
from typing import Any

from .config import SETTINGS_PATH

settings_path: Path = SETTINGS_PATH

_API_KEY = "anthropic_api_key"


def _load() -> dict[str, Any]:
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _store(data: dict[str, Any]) -> None:
    """Replace the settings file in one step, readable only by its owner."""
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = settings_path.with_suffix(".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    os.replace(temporary, settings_path)


def saved_api_key() -> str | None:
    key = _load().get(_API_KEY)
    return key if isinstance(key, str) and key else None


def save_api_key(api_key: str) -> None:
    _store({**_load(), _API_KEY: api_key})


def forget_api_key() -> None:
    data = _load()
    if data.pop(_API_KEY, None) is not None:
        _store(data)
