"""Shared pytest fixtures."""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

# The app reads its settings once, when backend.app.config is imported, from
# the environment and from the project's .env file (which never overrides a
# variable that is already set). Every setting is pinned here, before the
# app is imported, so neither a developer's shell nor their .env can change
# what the tests see: empty means the default, and the data paths point
# into a throwaway folder in case a test forgets its own fixture.
_SANDBOX = Path(tempfile.mkdtemp(prefix="jobtrack-tests-"))
atexit.register(shutil.rmtree, _SANDBOX, ignore_errors=True)
PINNED_SETTINGS = {
    "DATABASE_PATH": str(_SANDBOX / "jobtrack.db"),
    "UPLOAD_DIR": str(_SANDBOX / "uploads"),
    "SETTINGS_PATH": str(_SANDBOX / "settings.json"),
    "JOBTRACK_ALLOWED_HOSTS": "",
    "ANTHROPIC_MODEL": "",
    "JOBTRACK_AI_RATE_LIMIT": "",
    "JOBTRACK_AI_RATE_WINDOW_SECONDS": "",
    "ANTHROPIC_API_KEY": "",
    "ANTHROPIC_AUTH_TOKEN": "",
}
os.environ.update(PINNED_SETTINGS)

import pytest  # noqa: E402 - the app must be imported after the settings are pinned
from fastapi.testclient import TestClient  # noqa: E402

from backend.app import ats_service, config, rate_limit, user_settings  # noqa: E402
from backend.app.database import Database, db  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.routers import resumes  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Keep a key saved on the developer's machine out of every test."""
    monkeypatch.setattr(user_settings, "settings_path", tmp_path / "settings.json")
    return user_settings.settings_path


@pytest.fixture(autouse=True)
def upload_dir(tmp_path, monkeypatch):
    """
    Keep uploaded resume files out of the working tree, in every test.

    The resumes router imports UPLOAD_DIR by value, so it is replaced there
    as well as in config.
    """
    target = tmp_path / "uploads"
    monkeypatch.setattr(config, "UPLOAD_DIR", target)
    monkeypatch.setattr(resumes, "UPLOAD_DIR", target)
    return target


@pytest.fixture(autouse=True)
def default_ai_settings(monkeypatch):
    """Every test starts with the default model, whatever was pinned or patched before."""
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", config.SUPPORTED_MODELS[0])


@pytest.fixture(autouse=True)
def fresh_ai_rate_limit(monkeypatch):
    """
    Start every test with the default limit and no AI requests counted,
    so tests cannot use up each other's limit.
    """
    limiter = rate_limit.ai_limiter
    monkeypatch.setattr(limiter, "limit", config.DEFAULT_AI_RATE_LIMIT_REQUESTS)
    monkeypatch.setattr(limiter, "window", config.DEFAULT_AI_RATE_LIMIT_WINDOW_SECONDS)
    limiter.reset()
    yield limiter
    limiter.reset()


@pytest.fixture
def test_db(tmp_path):
    """A fresh, initialized database backed by a temporary file."""
    database = Database(str(tmp_path / "test.db"))
    database.initialize_schema()
    return database


@pytest.fixture
def client(tmp_path, monkeypatch):
    """API test client wired to a temporary database."""
    monkeypatch.setattr(db, "db_path", str(tmp_path / "api.db"))

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def job_id(client):
    """The id of a freshly created job."""
    response = client.post("/api/jobs", json={"company": "Acme", "position": "Engineer"})
    return response.json()["id"]
