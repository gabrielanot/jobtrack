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

import pytest

from backend.app import config, rate_limit
from backend.app.rate_limit import RateLimiter
from backend.app.routers import settings as settings_router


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


@pytest.fixture
def key_check(monkeypatch):
    """Accept any key without calling Anthropic."""
    monkeypatch.setattr(settings_router, "check_api_key", lambda api_key: True)


def extract_from_url(client):
    # Refused before anything is fetched or sent to Anthropic, but still counted.
    return client.post("/api/ats/extract-from-url", json={"url": "ftp://example.com/job"})


def save_key(client):
    return client.put("/api/settings/api-key", json={"api_key": "sk-ant-api03-test"})


def test_ai_endpoints_and_the_key_check_share_one_limit(client, ai_limit, clock, key_check):
    assert extract_from_url(client).status_code == 400
    clock.now += 10
    assert save_key(client).status_code == 200
    clock.now += 10
    assert client.post("/api/ats/extract-job", json={}).status_code == 422
    clock.now += 10

    for response in (extract_from_url(client), save_key(client)):
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "30"
        assert response.json()["detail"] == (
            "Too many AI requests: JobTrack allows 3 every 60 seconds. Try again in 30 seconds."
        )


def test_requests_are_allowed_again_once_the_window_has_room(client, ai_limit, clock):
    for _ in range(3):
        extract_from_url(client)
    assert extract_from_url(client).status_code == 429

    clock.now += 59.5
    response = extract_from_url(client)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "1"  # never 0, which would invite a retry loop

    clock.now += 0.5
    assert extract_from_url(client).status_code == 400


def test_other_endpoints_are_not_limited(client, ai_limit, key_check):
    for _ in range(3):
        extract_from_url(client)
    assert extract_from_url(client).status_code == 429

    assert client.post("/api/jobs", json={"company": "Acme", "position": "x"}).status_code == 201
    assert client.get("/api/settings").status_code == 200
    assert client.get("/api/meta").status_code == 200
    assert client.delete("/api/settings/api-key").status_code == 200
