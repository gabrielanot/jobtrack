"""
Runtime configuration.

Every setting is read from the environment once, here, so the rest of the
code never touches os.environ or builds project paths on its own.
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# The packaged desktop app is configured by its launcher (desktop.py), never by
# a .env file that happens to sit near wherever it was started from.
if not getattr(sys, "frozen", False):
    # Prefer the project's .env; fall back to python-dotenv's default lookup.
    _env_file = PROJECT_ROOT / ".env"
    load_dotenv(_env_file if _env_file.exists() else None)

DATABASE_PATH = os.getenv("DATABASE_PATH", "jobtrack.db")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", PROJECT_ROOT / "uploads" / "resumes"))
FRONTEND_DIR = PROJECT_ROOT / "frontend"

# Settings saved from the app (the API key) live next to the database, so they
# stay with the rest of the user's data.
SETTINGS_PATH = Path(
    os.getenv("SETTINGS_PATH", Path(DATABASE_PATH).resolve().parent / "settings.json")
)

# Host names the app answers to. Empty means any; the desktop app limits it to
# this computer so that web pages cannot reach it through DNS rebinding.
ALLOWED_HOSTS = [h for h in os.getenv("JOBTRACK_ALLOWED_HOSTS", "").split(",") if h.strip()]

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


# Problems found in the settings above, logged as warnings at startup (main.py).
# A mistyped setting falls back to its default instead of stopping the app,
# the same way an unsupported model turns only the AI features off.
SETTING_WARNINGS: list[str] = []


def _int_setting(
    name: str, default: int, minimum: int = 0, warnings: list[str] = SETTING_WARNINGS
) -> int:
    """A whole number from the environment; an invalid one is reported in `warnings`."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        value = minimum - 1
    if value < minimum:
        warnings.append(
            f"{name} must be a whole number of {minimum} or more, not {raw!r}; "
            f"using the default, {default}."
        )
        return default
    return value


# How many AI requests (each one billed to the user's Anthropic account) are
# allowed in any rolling window of this many seconds. 0 requests turns the
# limit off.
DEFAULT_AI_RATE_LIMIT_REQUESTS = 20
DEFAULT_AI_RATE_LIMIT_WINDOW_SECONDS = 60
AI_RATE_LIMIT_REQUESTS = _int_setting("JOBTRACK_AI_RATE_LIMIT", DEFAULT_AI_RATE_LIMIT_REQUESTS)
AI_RATE_LIMIT_WINDOW_SECONDS = _int_setting(
    "JOBTRACK_AI_RATE_WINDOW_SECONDS", DEFAULT_AI_RATE_LIMIT_WINDOW_SECONDS, minimum=1
)

# Models the AI features can use. The requests in ats_service.py send the
# server-side fallback beta, fallbacks="default" and output_config.effort,
# which other models reject, so any other value turns the AI features off
# (with a message naming this setting) instead of failing every request.
# The first one is the default; claude-sonnet-5-5 trades some quality for
# lower cost.
SUPPORTED_MODELS: tuple[str, ...] = (
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
    "claude-fable-5-2",
    "claude-fable-5-1",
)

# Claude model used for the AI features. Left empty (as in "ANTHROPIC_MODEL="
# in a .env file) it means the default, not a model named "".
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "").strip() or SUPPORTED_MODELS[0]
