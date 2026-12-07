"""
Runtime configuration.

Every setting is read from the environment once, here, so the rest of the
code never touches os.environ or builds project paths on its own.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Prefer the project's .env; fall back to python-dotenv's default lookup.
_env_file = PROJECT_ROOT / ".env"
load_dotenv(_env_file if _env_file.exists() else None)

DATABASE_PATH = os.getenv("DATABASE_PATH", "jobtrack.db")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", PROJECT_ROOT / "uploads" / "resumes"))
FRONTEND_DIR = PROJECT_ROOT / "frontend"

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
