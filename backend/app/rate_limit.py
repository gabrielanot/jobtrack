"""
Limit on how often the AI endpoints can be called.

Each AI request is billed to the user's Anthropic account, so a script, a
stuck browser tab or a page that keeps retrying must not be able to run up
costs unnoticed. The limit is kept in memory: it covers this process only and
starts afresh on restart, which is enough for a single-user app.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException

from .config import AI_RATE_LIMIT_REQUESTS, AI_RATE_LIMIT_WINDOW_SECONDS


class RateLimiter:
    """
    Allows at most `limit` calls in any rolling window of `window` seconds.

    Only allowed calls are counted, so a client that keeps retrying while
    refused gets through as soon as the window has room again. `clock` is a
    monotonic clock in seconds, replaceable in tests. A limit of 0 turns
    limiting off. Safe to share between threads: sync endpoints run in a
    thread pool.
    """

    def __init__(
        self, limit: int, window: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit = limit
        self.window = window
        self.clock = clock
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def try_acquire(self) -> float | None:
        """Count a call and return None, or return the seconds to wait if the limit is reached."""
        if self.limit <= 0:
            return None
        with self._lock:
            now = self.clock()
            while self._calls and self._calls[0] <= now - self.window:
                self._calls.popleft()
            if len(self._calls) >= self.limit:
                return self._calls[0] + self.window - now
            self._calls.append(now)
            return None

    def reset(self) -> None:
        """Forget every call counted so far."""
        with self._lock:
            self._calls.clear()


# One limiter shared by every endpoint that calls Anthropic.
ai_limiter = RateLimiter(AI_RATE_LIMIT_REQUESTS, AI_RATE_LIMIT_WINDOW_SECONDS)


def limit_ai_requests() -> None:
    """FastAPI dependency: refuse the request with a 429 when the AI limit is reached."""
    wait = ai_limiter.try_acquire()
    if wait is None:
        return
    seconds = max(1, math.ceil(wait))
    raise HTTPException(
        status_code=429,
        detail=(
            f"Too many AI requests: JobTrack allows {ai_limiter.limit} every "
            f"{ai_limiter.window:g} seconds. Try again in {seconds} "
            f"{'second' if seconds == 1 else 'seconds'}."
        ),
        headers={"Retry-After": str(seconds)},
    )
