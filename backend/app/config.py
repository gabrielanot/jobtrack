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

# Claude model used for the AI features. The requests in ats_service.py are
# written for the current Opus and Sonnet models (e.g. claude-sonnet-5-5 to
# trade some quality for lower cost).
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")
