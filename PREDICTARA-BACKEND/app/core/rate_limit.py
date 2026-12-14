"""
Small in-memory sliding-window rate limiter.

Per process: with several workers each keeps its own counters. That is enough to stop brute-force
guessing and runaway AI usage on a single instance; use a shared store (e.g. Redis) if you scale out.
"""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: int):
        self.max_events = max_events
        self.window = window_seconds
        self._events: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> Deque[float]:
        q = self._events[key]
        while q and q[0] <= now - self.window:
            q.popleft()
        return q

    def is_limited(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.time())) >= self.max_events

    def hit(self, key: str) -> None:
        with self._lock:
            now = time.time()
            self._prune(key, now).append(now)

    def check_and_hit(self, key: str) -> bool:
        """Records an event; returns False (and records nothing) if the key is already at its limit."""
        with self._lock:
            now = time.time()
            q = self._prune(key, now)
            if len(q) >= self.max_events:
                return False
            q.append(now)
            return True

    def retry_after(self, key: str) -> int:
        with self._lock:
            q = self._prune(key, time.time())
            return int(q[0] + self.window - time.time()) + 1 if q else 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()
