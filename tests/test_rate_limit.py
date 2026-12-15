"""
AI rate limit tests.

The clock is replaced, so nothing here waits for real time to pass.
"""

import os
import subprocess
import sys
import threading
from collections import deque
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app import ats_service, config, rate_limit
from backend.app.ats_service import JobPosting
from backend.app.rate_limit import RateLimiter


class FakeClock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def ai_limit(fresh_ai_rate_limit, clock, monkeypatch):
    """The shared AI limiter, on the fake clock, allowing 3 requests a minute."""
    monkeypatch.setattr(fresh_ai_rate_limit, "clock", clock)
    monkeypatch.setattr(fresh_ai_rate_limit, "limit", 3)
    monkeypatch.setattr(fresh_ai_rate_limit, "window", 60)
    return fresh_ai_rate_limit


# ---------- The limiter ----------


def test_limiter_allows_the_limit_then_says_how_long_to_wait(clock):
    limiter = RateLimiter(2, 60, clock=clock)

    assert limiter.try_acquire() is None
    clock.now += 10
    assert limiter.try_acquire() is None
    clock.now += 5

    assert limiter.try_acquire() == 45  # the first call leaves the window in 45 s


def test_limiter_window_rolls_instead_of_resetting(clock):
    limiter = RateLimiter(2, 60, clock=clock)
    limiter.try_acquire()
    clock.now += 30
    limiter.try_acquire()

    clock.now += 30  # the first call has just left the window, the second has not
    assert limiter.try_acquire() is None
    assert limiter.try_acquire() == 30


def test_refused_calls_are_not_counted(clock):
    limiter = RateLimiter(1, 60, clock=clock)
    limiter.try_acquire()
    for _ in range(10):
        clock.now += 5
        assert limiter.try_acquire() is not None

    clock.now += 10
    assert limiter.try_acquire() is None


def test_checking_the_wait_counts_nothing(clock):
    limiter = RateLimiter(1, 60, clock=clock)

    assert [limiter.wait_time() for _ in range(5)] == [None] * 5
    assert limiter.try_acquire() is None
    clock.now += 15
    assert limiter.wait_time() == 45
    assert limiter.try_acquire() == 45


def test_a_limit_of_zero_turns_limiting_off(clock):
    limiter = RateLimiter(0, 60, clock=clock)

    assert all(limiter.try_acquire() is None for _ in range(1000))


def test_two_threads_cannot_both_take_the_last_place(clock):
    """
    Each call, once it has found room and is about to record itself, waits
    until the other call has got that far too.

    Without a lock around the whole check-and-record, both calls would find
    the window empty and both be let through. With it, the second call cannot
    start checking until the first has recorded itself, so the wait gives up
    (after at most 0.2 s of real time; the limiter's own clock never moves).
    """
    both_found_room = threading.Barrier(2, timeout=0.2)

    class CallsThatWaitBeforeRecording(deque):
        def append(self, item):
            with suppress(threading.BrokenBarrierError):
                both_found_room.wait()
            super().append(item)

    limiter = RateLimiter(1, 60, clock=clock)
    limiter._calls = CallsThatWaitBeforeRecording()
    results = []
    threads = [
        threading.Thread(target=lambda: results.append(limiter.try_acquire())) for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results, key=lambda wait: wait is None) == [60, None]


def test_default_limit_is_20_requests_a_minute():
    assert (config.AI_RATE_LIMIT_REQUESTS, config.AI_RATE_LIMIT_WINDOW_SECONDS) == (20, 60)
    assert (rate_limit.ai_limiter.limit, rate_limit.ai_limiter.window) == (20, 60)


def test_limit_settings_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("JOBTRACK_AI_RATE_LIMIT", " 5 ")
    assert config._int_setting("JOBTRACK_AI_RATE_LIMIT", 20) == 5

    monkeypatch.setenv("JOBTRACK_AI_RATE_LIMIT", "")
    assert config._int_setting("JOBTRACK_AI_RATE_LIMIT", 20) == 20


@pytest.mark.parametrize("bad", ["lots", "-1", "2.5"])
def test_an_invalid_limit_setting_falls_back_to_the_default_with_a_warning(monkeypatch, bad):
    monkeypatch.setenv("JOBTRACK_AI_RATE_LIMIT", bad)
    warnings = []

    assert config._int_setting("JOBTRACK_AI_RATE_LIMIT", 20, warnings=warnings) == 20
    assert warnings == [
        f"JOBTRACK_AI_RATE_LIMIT must be a whole number of 0 or more, not {bad!r}; "
        "using the default, 20."
    ]


def test_a_zero_window_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv("JOBTRACK_AI_RATE_WINDOW_SECONDS", "0")
    warnings = []

    value = config._int_setting("JOBTRACK_AI_RATE_WINDOW_SECONDS", 60, minimum=1, warnings=warnings)

    assert value == 60
    assert "JOBTRACK_AI_RATE_WINDOW_SECONDS must be a whole number of 1 or more" in warnings[0]


def test_the_app_starts_with_invalid_limit_settings_and_says_so(tmp_path):
    script = (
        "import logging\n"
        "logging.basicConfig(format='%(levelname)s %(message)s')\n"
        "from fastapi.testclient import TestClient\n"
        "from backend.app import rate_limit\n"
        "from backend.app.main import app\n"
        "with TestClient(app) as client:\n"
        "    print(client.get('/api').status_code)\n"
        "print(rate_limit.ai_limiter.limit, rate_limit.ai_limiter.window)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
        env={
            **os.environ,
            "DATABASE_PATH": str(tmp_path / "api.db"),
            "JOBTRACK_AI_RATE_LIMIT": "lots",
            "JOBTRACK_AI_RATE_WINDOW_SECONDS": "-5",
        },
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["200", "20", "60"]
    assert "WARNING JOBTRACK_AI_RATE_LIMIT must be a whole number" in result.stderr
    assert "WARNING JOBTRACK_AI_RATE_WINDOW_SECONDS must be a whole number" in result.stderr


# ---------- The endpoints ----------


class FakeAnthropic:
    """Stands in for the Claude API: counts what would have been sent to Anthropic."""

    def __init__(self):
        self.sent = []
        self.api_key = "test-key"
        self.auth_token = None
        self.credentials = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self.models = SimpleNamespace(list=lambda **kwargs: self.sent.append("key check"))

    def _parse(self, **request):
        self.sent.append(request["model"])
        details = JobPosting(
            company="Acme",
            position="Engineer",
            location=None,
            salary_min=None,
            salary_max=None,
            job_description=None,
        )
        return SimpleNamespace(stop_reason="end_turn", parsed_output=details, content=[])


@pytest.fixture
def anthropic_api(monkeypatch):
    fake = FakeAnthropic()
    monkeypatch.setattr(ats_service, "_client", lambda: fake)
    # check_api_key builds its own client for the key being checked.
    monkeypatch.setattr(ats_service.anthropic, "Anthropic", lambda **kwargs: fake)
    return fake


def extract_job(client):
    return client.post("/api/ats/extract-job", json={"job_description": "Engineer at Acme"})


def save_key(client):
    return client.put("/api/settings/api-key", json={"api_key": "sk-ant-api03-test"})


def test_ai_requests_and_the_key_check_share_one_limit(client, ai_limit, clock, anthropic_api):
    assert extract_job(client).status_code == 200
    clock.now += 10
    assert save_key(client).json()["verified"] is True
    clock.now += 10
    assert extract_job(client).status_code == 200
    clock.now += 10

    for response in (extract_job(client), save_key(client)):
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "30"
        assert response.json()["detail"] == (
            "Too many AI requests: JobTrack allows 3 every 60 seconds. Try again in 30 seconds."
        )
    # The refused requests never reached Anthropic, and the refused key was not saved.
    assert anthropic_api.sent == ["claude-opus-5-5", "key check", "claude-opus-5-5"]


def test_requests_are_allowed_again_once_the_window_has_room(
    client, ai_limit, clock, anthropic_api
):
    for _ in range(3):
        extract_job(client)
    assert extract_job(client).status_code == 429

    clock.now += 59.5
    response = extract_job(client)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "1"  # never 0, which would invite a retry loop

    clock.now += 0.5
    assert extract_job(client).status_code == 200


def test_requests_that_never_reach_anthropic_do_not_count(
    client, ai_limit, anthropic_api, monkeypatch
):
    # Invalid request bodies: 422.
    assert client.post("/api/ats/extract-job", json={}).status_code == 422
    assert client.put("/api/settings/api-key", json={"api_key": ""}).status_code == 422
    # A URL that is refused before anything is fetched: 400.
    url = {"url": "ftp://example.com/job"}
    assert client.post("/api/ats/extract-from-url", json=url).status_code == 400
    # AI not set up (unsupported model): 503.
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", "not-a-model")
    assert extract_job(client).status_code == 503
    monkeypatch.setattr(ats_service, "ANTHROPIC_MODEL", "claude-opus-5-5")

    # None of those used up the limit of 3, or reached Anthropic.
    assert anthropic_api.sent == []
    assert [extract_job(client).status_code for _ in range(3)] == [200, 200, 200]
    assert extract_job(client).status_code == 429


def test_other_endpoints_are_not_limited(client, ai_limit, anthropic_api):
    for _ in range(3):
        extract_job(client)
    assert extract_job(client).status_code == 429

    assert client.post("/api/jobs", json={"company": "Acme", "position": "x"}).status_code == 201
    assert client.get("/api/settings").status_code == 200
    assert client.get("/api/meta").status_code == 200
    assert client.delete("/api/settings/api-key").status_code == 200


@pytest.fixture
def job_page(monkeypatch):
    """Replace the page download; records each URL that would have been fetched."""
    fetched = []

    def fetch_page_text(url):
        fetched.append(url)
        return "Acme is hiring an Engineer"

    monkeypatch.setattr(ats_service, "fetch_page_text", fetch_page_text)
    return fetched


def import_url(client):
    return client.post("/api/ats/extract-from-url", json={"url": "https://example.com/job"})


def test_no_page_is_fetched_once_the_limit_is_reached(client, ai_limit, anthropic_api, job_page):
    assert import_url(client).status_code == 200
    for _ in range(2):
        extract_job(client)

    responses = [import_url(client) for _ in range(5)]

    assert [response.status_code for response in responses] == [429] * 5
    assert responses[0].headers["Retry-After"] == "60"
    assert job_page == ["https://example.com/job"]  # only the import that was allowed
    assert len(anthropic_api.sent) == 3


def test_fetching_a_page_does_not_use_up_the_limit_by_itself(
    client, ai_limit, anthropic_api, job_page, monkeypatch
):
    def unreadable(url):
        job_page.append(url)
        raise ats_service.JobPageError("That page could not be read.")

    monkeypatch.setattr(ats_service, "fetch_page_text", unreadable)
    assert [import_url(client).status_code for _ in range(5)] == [400] * 5

    # Five pages fetched, none sent to Anthropic: the limit of 3 is untouched.
    assert len(job_page) == 5
    assert [extract_job(client).status_code for _ in range(4)] == [200, 200, 200, 429]
