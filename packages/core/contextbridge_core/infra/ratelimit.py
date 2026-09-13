"""Sliding-window rate limiter kept in memory (one process). Enforced by services, so the REST
API, CLI and MCP adapters all get the same limits (PLAN §18.8, §15.4).
"""

import math
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Protocol

MAX_TRACKED_KEYS: Final = 10_000


class _Clock(Protocol):
    def now(self) -> datetime: ...


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    retry_after_seconds: int = 0


class InMemoryRateLimiter:
    def __init__(self, clock: _Clock) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[str, deque[datetime]] = {}

    def hit(self, key: str, *, limit: int, window: timedelta) -> RateDecision:
        now = self._clock.now()
        with self._lock:
            if len(self._hits) > MAX_TRACKED_KEYS:
                self._prune(now, window)
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                wait = (hits[0] + window - now).total_seconds()
                return RateDecision(False, max(1, math.ceil(wait)))
            hits.append(now)
            return RateDecision(True)

    def _prune(self, now: datetime, window: timedelta) -> None:
        stale = [key for key, hits in self._hits.items() if not hits or hits[-1] <= now - window]
        for key in stale:
            del self._hits[key]
