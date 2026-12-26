"""Lightweight sliding-window rate limiter for sensitive endpoints."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from app.core.exceptions import RateLimitExceededError


class InMemoryRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by client and scope."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, *, max_attempts: int, window_seconds: int) -> None:
        """Record a hit and raise RateLimitExceededError if the limit is exceeded."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                raise RateLimitExceededError()
            bucket.append(now)

    def reset(self) -> None:
        """Clear all recorded hits (intended for isolated tests)."""
        with self._lock:
            self._hits.clear()


auth_rate_limiter = InMemoryRateLimiter()
chat_rate_limiter = InMemoryRateLimiter()
