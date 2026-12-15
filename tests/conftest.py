"""Shared pytest fixtures."""

import pytest
from fastapi.testclient import TestClient

from backend.app import config, rate_limit, user_settings
from backend.app.database import Database, db
from backend.app.main import app
from backend.app.routers import resumes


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
def fresh_ai_rate_limit():
    """Start every test with no AI requests counted, so tests cannot use up each other's limit."""
    rate_limit.ai_limiter.reset()
    yield rate_limit.ai_limiter
    rate_limit.ai_limiter.reset()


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
