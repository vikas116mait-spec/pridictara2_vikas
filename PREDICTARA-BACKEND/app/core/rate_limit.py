"""
Small in-memory sliding-window rate limiter.

Per process: with several workers each keeps its own counters. That is enough to stop runaway AI usage on a
single instance. Login throttling uses SharedSlidingWindowLimiter instead, which keeps its counters in the
database so they hold across workers, restarts and serverless instances.
"""

import hashlib
import logging
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Deque, Dict, List, Sequence, Tuple

logger = logging.getLogger(__name__)


def _now_and_then(now: float) -> bool:
    """True on about 2% of writes: when to drop counters that have run out, so the table does not grow."""
    return int(now * 1000) % 50 == 0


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


class SharedSlidingWindowLimiter(SlidingWindowLimiter):
    """
    The same limiter, with its counters in the database (the llm_cache table, purpose "rate_limit", so no schema
    change is needed). Every server instance sees the same counts, and a restart does not reset them. If the
    database cannot be reached the in-memory counters are used, so sign-in keeps working.

    Two requests arriving at the same moment may each record one event without seeing the other's; for
    throttling password guesses that small slack does not matter.
    """

    PURPOSE = "rate_limit"

    def __init__(self, name: str, max_events: int, window_seconds: int):
        super().__init__(max_events, window_seconds)
        self.name = name

    def _row_key(self, key: str) -> str:
        # Hashed, so emails and addresses are not stored in readable form.
        return hashlib.sha256(f"rl|{self.name}|{key}".encode()).hexdigest()

    def _with_row(self, key: str, change):
        """Runs change(events) -> new_events_or_None on the stored events; returns (events, ok)."""
        from app.core.database import SessionLocal, utcnow
        from app.models.db_models import LLMCacheDB

        db = SessionLocal()
        try:
            now = time.time()
            row = db.get(LLMCacheDB, self._row_key(key))
            events: List[float] = []
            if row is not None and isinstance(row.payload, dict):
                events = [t for t in row.payload.get("t", []) if isinstance(t, (int, float)) and t > now - self.window]
            new = change(events, now)
            if new is not None:
                if _now_and_then(now):
                    db.query(LLMCacheDB).filter(LLMCacheDB.purpose == self.PURPOSE, LLMCacheDB.expires_at < utcnow()).delete()
                if new:
                    expires = utcnow() + timedelta(seconds=self.window)
                    if row is None:
                        db.add(LLMCacheDB(key=self._row_key(key), purpose=self.PURPOSE, payload={"t": new}, hits=0, expires_at=expires))
                    else:
                        row.payload = {"t": new}
                        row.expires_at = expires
                elif row is not None:
                    db.delete(row)
                db.commit()
                events = new
            return events
        finally:
            db.close()

    def _shared(self, key: str, change, fallback):
        try:
            return self._with_row(key, change)
        except Exception as exc:  # database unavailable: throttle per instance rather than not at all
            logger.warning("Shared rate limiter %s fell back to memory: %s", self.name, type(exc).__name__)
            return fallback()

    def is_limited(self, key: str) -> bool:
        events = self._shared(key, lambda ev, now: None, lambda: None)
        if events is None:
            return super().is_limited(key)
        return len(events) >= self.max_events

    def hit(self, key: str) -> None:
        self._shared(key, lambda ev, now: ev + [now], lambda: super(SharedSlidingWindowLimiter, self).hit(key))

    def check_and_hit(self, key: str) -> bool:
        allowed = []

        def change(ev, now):
            allowed.append(len(ev) < self.max_events)
            return ev + [now] if allowed[0] else None

        result = self._shared(key, change, lambda: None)
        if result is None and not allowed:
            return super().check_and_hit(key)
        return allowed[0]

    def retry_after(self, key: str) -> int:
        events = self._shared(key, lambda ev, now: None, lambda: None)
        if events is None:
            return super().retry_after(key)
        return int(min(events) + self.window - time.time()) + 1 if events else 0

    def reset(self, key: str) -> None:
        super().reset(key)
        self._shared(key, lambda ev, now: [] if ev else None, lambda: None)

    def _memory_events(self, key: str) -> List[float]:
        with self._lock:
            return list(self._prune(key, time.time()))

    def _live(self, row, now: float) -> List[float]:
        if row is None or not isinstance(row.payload, dict):
            return []
        return [t for t in row.payload.get("t", []) if isinstance(t, (int, float)) and t > now - self.window]

    def retry_after_events(self, events: List[float]) -> int:
        return int(min(events) + self.window - time.time()) + 1 if events else 0

    def clear(self) -> None:
        """Forgets every shared counter (of all shared limiters: the keys are hashed). Meant for tests and admin resets."""
        super().clear()
        from app.core.database import SessionLocal
        from app.models.db_models import LLMCacheDB

        db = SessionLocal()
        try:
            db.query(LLMCacheDB).filter(LLMCacheDB.purpose == self.PURPOSE).delete()
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()


Check = Tuple[SharedSlidingWindowLimiter, str]


def read_counters(checks: Sequence[Check]) -> Dict[Check, List[float]]:
    """
    The recent events of several shared counters, read with one database query instead of one session each (each
    session is several round trips to the database). Falls back to the in-memory counters if it cannot be reached.
    """
    from app.core.database import SessionLocal
    from app.models.db_models import LLMCacheDB

    keyed = {limiter._row_key(key): (limiter, key) for limiter, key in checks}
    try:
        db = SessionLocal()
        try:
            rows = {r.key: r for r in db.query(LLMCacheDB).filter(LLMCacheDB.key.in_(list(keyed)))}
        finally:
            db.close()
    except Exception as exc:
        logger.warning("Shared rate limiters fell back to memory: %s", type(exc).__name__)
        return {(limiter, key): limiter._memory_events(key) for limiter, key in checks}
    now = time.time()
    return {(limiter, key): limiter._live(rows.get(row_key), now) for row_key, (limiter, key) in keyed.items()}


def hit_counters(checks: Sequence[Check]) -> None:
    """
    Records one event on each of several shared counters, in one transaction. If another request made one of these
    counters at the same moment, each is recorded on its own instead, so one clash does not lose the others.
    """
    from sqlalchemy.exc import IntegrityError

    from app.core.database import SessionLocal, utcnow
    from app.models.db_models import LLMCacheDB

    keyed = {limiter._row_key(key): (limiter, key) for limiter, key in checks}
    try:
        db = SessionLocal()
        try:
            now = time.time()
            rows = {r.key: r for r in db.query(LLMCacheDB).filter(LLMCacheDB.key.in_(list(keyed)))}
            for row_key, (limiter, _key) in keyed.items():
                row = rows.get(row_key)
                events = limiter._live(row, now) + [now]
                expires = utcnow() + timedelta(seconds=limiter.window)
                if row is None:
                    db.add(LLMCacheDB(key=row_key, purpose=SharedSlidingWindowLimiter.PURPOSE, payload={"t": events},
                                      hits=0, expires_at=expires))
                else:
                    row.payload = {"t": events}
                    row.expires_at = expires
            # Resolve a concurrent insert before cleanup takes a SQLite write lock.
            db.flush()
            if _now_and_then(now):
                db.query(LLMCacheDB).filter(
                    LLMCacheDB.purpose == SharedSlidingWindowLimiter.PURPOSE, LLMCacheDB.expires_at < utcnow(),
                    LLMCacheDB.key.notin_(list(keyed)),
                ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()
    except IntegrityError:
        for limiter, key in checks:
            limiter.hit(key)  # its own transaction, falling back to memory if that fails too
    except Exception as exc:
        logger.warning("Shared rate limiters fell back to memory: %s", type(exc).__name__)
        for limiter, key in checks:
            SlidingWindowLimiter.hit(limiter, key)
