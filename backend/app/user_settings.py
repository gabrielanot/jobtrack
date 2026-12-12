"""
Settings the user saves from the app: for now, the Anthropic API key.

They are kept in a small JSON file next to the database, so they live wherever
the rest of the user's data lives: the project folder, the Docker data volume,
or the desktop app's data folder.
"""

import json
import os
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .config import SETTINGS_PATH

settings_path: Path = SETTINGS_PATH

_API_KEY = "anthropic_api_key"

# Requests run on several threads: every change reads, edits and writes the
# file while holding this lock, so one change cannot undo another.
_lock = threading.Lock()


def _load() -> dict[str, Any]:
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _store(data: dict[str, Any]) -> None:
    """Replace the settings file in one step, readable only by its owner."""
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    # A temporary file of its own, so a write in progress is never moved into place
    # by another one. mkstemp creates it readable only by its owner.
    fd, temporary = tempfile.mkstemp(
        dir=settings_path.parent, prefix=f".{settings_path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
        os.replace(temporary, settings_path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _change(edit: Callable[[dict[str, Any]], bool]) -> None:
    """Apply `edit` to the saved settings; it returns whether anything changed."""
    with _lock:
        data = _load()
        if edit(data):
            _store(data)


def saved_api_key() -> str | None:
    key = _load().get(_API_KEY)
    return key if isinstance(key, str) and key else None


def save_api_key(api_key: str) -> None:
    def edit(data: dict[str, Any]) -> bool:
        data[_API_KEY] = api_key
        return True

    _change(edit)


def forget_api_key() -> None:
    _change(lambda data: data.pop(_API_KEY, None) is not None)
