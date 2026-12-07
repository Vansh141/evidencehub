"""Fixed-window rate limiting backed by Redis, with an in-process fallback.

Fixed windows are simple to reason about and good enough for abuse protection of
expensive endpoints (chat, uploads, sign-in). The key includes the bucket name and
the caller identity (user id, or client IP for anonymous endpoints).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Protocol

import redis

from evidencehub.config import get_settings
from evidencehub.errors import RateLimited

log = logging.getLogger(__name__)


class RateLimiter(Protocol):
    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Record one request. Returns (allowed, seconds_until_reset)."""
        ...


class MemoryRateLimiter:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._counts: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = int(self._clock())
        window = now // window_seconds
        with self._lock:
            current_window, count = self._counts.get(key, (window, 0))
            if current_window != window:
                count = 0
            count += 1
            self._counts[key] = (window, count)
        reset_in = window_seconds - (now % window_seconds)
        return count <= limit, reset_in


class RedisRateLimiter:
    def __init__(self, client: redis.Redis) -> None:
        self._redis = client

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = int(time.time())
        window = now // window_seconds
        redis_key = f"rl:{key}:{window}"
        pipe = self._redis.pipeline()
        pipe.incr(redis_key)
        pipe.expire(redis_key, window_seconds + 1)
        count, _ = pipe.execute()
        return int(count) <= limit, window_seconds - (now % window_seconds)


class FailOpenLimiter:
    """Wrap a Redis limiter so a Redis outage degrades to in-memory limiting."""

    def __init__(self, primary: RateLimiter) -> None:
        self._primary = primary
        self._fallback = MemoryRateLimiter()

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        try:
            return self._primary.hit(key, limit, window_seconds)
        except redis.RedisError:
            log.warning("rate_limiter_redis_unavailable_using_memory")
            return self._fallback.hit(key, limit, window_seconds)


@lru_cache
def get_rate_limiter() -> RateLimiter:
    settings = get_settings()
    if settings.redis_url and settings.queue_backend == "redis":
        client = redis.Redis.from_url(settings.redis_url, socket_timeout=1)
        return FailOpenLimiter(RedisRateLimiter(client))
    return MemoryRateLimiter()


def enforce(bucket: str, identity: str, limit: int, window_seconds: int = 60) -> None:
    allowed, reset_in = get_rate_limiter().hit(f"{bucket}:{identity}", limit, window_seconds)
    if not allowed:
        raise RateLimited(
            f"Too many requests. Try again in {reset_in} seconds.",
            details={"retry_after": reset_in, "bucket": bucket},
        )
