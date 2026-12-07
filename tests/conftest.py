"""Shared pytest fixtures."""

import pytest
from fastapi.testclient import TestClient

from backend.app.database import Database, db
from backend.app.main import app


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
    monkeypatch.setattr(db, "_schema_initialized", False)

    with TestClient(app) as test_client:
        yield test_client
