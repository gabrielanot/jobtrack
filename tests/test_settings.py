"""
Settings tests: saving the Anthropic API key from the app.

The Claude API is never called: the key check and the API client are replaced,
so these cover what is stored, what is reported and which key the AI uses.
"""

import json
import os
import stat
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from backend.app import ats_service, user_settings
from backend.app.ats_service import InvalidAPIKeyError
from backend.app.routers import settings as settings_router

KEY = "sk-ant-api03-example-key-WXYZ"


@pytest.fixture
def environment_key(monkeypatch):
    """Make the SDK see an environment key, or none, whatever this machine has."""
    found = {"key": None}

    def client_with(api_key):
        return SimpleNamespace(api_key=api_key or found["key"], auth_token=None, credentials=None)

    monkeypatch.setattr(ats_service, "_client_with", client_with)
    return found


@pytest.fixture
def key_check(monkeypatch):
    """Replace the call to Anthropic that checks a key; set .result to its outcome."""
    check = SimpleNamespace(result=True, keys=[])

    def check_api_key(api_key):
        check.keys.append(api_key)
        if isinstance(check.result, Exception):
            raise check.result
        return check.result

    monkeypatch.setattr(settings_router, "check_api_key", check_api_key)
    return check


def test_nothing_set_up(client, environment_key):
    response = client.get("/api/settings")

    assert response.status_code == 200
    ai = response.json()["ai"]
    assert ai["configured"] is False
    assert ai["source"] is None
    assert ai["key_ending"] is None


def test_data_folder_is_the_database_folder(client, environment_key, tmp_path):
    assert Path(client.get("/api/settings").json()["data_folder"]) == tmp_path.resolve()


def test_saving_a_key_checks_it_and_stores_it(
    client, environment_key, key_check, isolated_settings
):
    response = client.put("/api/settings/api-key", json={"api_key": f"  {KEY}\n"})

    assert response.status_code == 200
    body = response.json()
    assert body["verified"] is True
    assert body["ai"] == {
        "configured": True,
        "problem": None,
        "problem_code": None,
        "source": "app",
        "key_ending": "WXYZ",
        "model": ats_service.ANTHROPIC_MODEL,
    }
    assert KEY not in response.text
    assert key_check.keys == [KEY]
    assert user_settings.saved_api_key() == KEY
    if sys.platform != "win32":
        assert os.stat(isolated_settings).st_mode & 0o777 == 0o600


def test_a_key_that_cannot_be_checked_is_still_saved(client, environment_key, key_check):
    key_check.result = False

    response = client.put("/api/settings/api-key", json={"api_key": KEY})

    assert response.status_code == 200
    assert response.json()["verified"] is False
    assert user_settings.saved_api_key() == KEY


def test_a_rejected_key_is_not_saved(client, environment_key, key_check):
    key_check.result = InvalidAPIKeyError("Anthropic did not accept this API key.")

    response = client.put("/api/settings/api-key", json={"api_key": KEY})

    assert response.status_code == 400
    assert "did not accept" in response.json()["detail"]
    assert user_settings.saved_api_key() is None


def test_empty_key_is_refused(client, environment_key, key_check):
    assert client.put("/api/settings/api-key", json={"api_key": ""}).status_code == 422
    assert key_check.keys == []


def test_forgetting_the_key_falls_back_to_the_environment(client, environment_key, key_check):
    environment_key["key"] = "sk-ant-from-env"
    client.put("/api/settings/api-key", json={"api_key": KEY})

    response = client.delete("/api/settings/api-key")

    assert response.status_code == 200
    ai = response.json()["ai"]
    assert ai["source"] == "environment"
    assert ai["key_ending"] is None
    assert user_settings.saved_api_key() is None


def test_ai_requests_use_the_saved_key():
    user_settings.save_api_key(KEY)

    assert ats_service._client().api_key == KEY


def test_unreadable_settings_file_counts_as_empty(isolated_settings):
    isolated_settings.write_text("{not json", encoding="utf-8")

    assert user_settings.saved_api_key() is None
    user_settings.save_api_key(KEY)
    assert user_settings.saved_api_key() == KEY


class FakeAnthropic:
    """Stands in for the SDK client in check_api_key; models.list raises `error`."""

    error = None

    def __init__(self, **options):
        self.options = options
        self.models = SimpleNamespace(list=self._list)

    def _list(self, **params):
        if self.error is not None:
            raise self.error
        return []


def _status_error(cls, status):
    request = httpx2.Request("GET", "https://api.anthropic.com/v1/models")
    return cls("error", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (None, True),
        (anthropic.APIConnectionError(request=None), False),
        (_status_error(anthropic.InternalServerError, 500), False),
    ],
)
def test_check_api_key_outcomes(monkeypatch, error, expected):
    monkeypatch.setattr(FakeAnthropic, "error", error)
    monkeypatch.setattr(ats_service.anthropic, "Anthropic", FakeAnthropic)

    assert ats_service.check_api_key(KEY) is expected


def test_check_api_key_rejection(monkeypatch):
    monkeypatch.setattr(FakeAnthropic, "error", _status_error(anthropic.AuthenticationError, 401))
    monkeypatch.setattr(ats_service.anthropic, "Anthropic", FakeAnthropic)

    with pytest.raises(InvalidAPIKeyError):
        ats_service.check_api_key(KEY)


def test_other_websites_get_no_cross_origin_access(client):
    response = client.get("/api/jobs", headers={"Origin": "https://example.com"})

    assert "access-control-allow-origin" not in response.headers


def test_concurrent_changes_do_not_interfere(isolated_settings):
    """Requests run on several threads; their saves must not trip over each other."""
    isolated_settings.write_text(json.dumps({"other": "kept"}), encoding="utf-8")
    start = threading.Barrier(8)
    errors = []

    def change_repeatedly(worker):
        start.wait()
        try:
            for round_ in range(50):
                if (worker + round_) % 2:
                    user_settings.save_api_key(f"{KEY}-{worker}")
                else:
                    user_settings.forget_api_key()
        except Exception as error:  # noqa: BLE001 - collected and reported below
            errors.append(error)

    threads = [threading.Thread(target=change_repeatedly, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert json.loads(isolated_settings.read_text(encoding="utf-8"))["other"] == "kept"
    assert [path.name for path in isolated_settings.parent.iterdir()] == ["settings.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")
def test_the_settings_file_is_readable_only_by_its_owner(isolated_settings):
    user_settings.save_api_key(KEY)

    assert stat.S_IMODE(isolated_settings.stat().st_mode) == 0o600
