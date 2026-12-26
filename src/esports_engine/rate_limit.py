"""Small thread-safe token-bucket limiter used by API connectors."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

__all__ = ["RateLimiter"]


@dataclass
class RateLimiter:
    """Token-bucket pacing with injectable clock/sleeper for deterministic tests.

    ``rate_per_second`` controls refill speed.  A request consumes one token;
    ``acquire`` blocks until one is available.  The limiter is local to one
    process and is not a substitute for respecting a provider's terms or
    account-wide quotas.
    """

    rate_per_second: float
    capacity: float | None = None
    clock: Callable[[], float] = time.monotonic
    sleeper: Callable[[float], None] = time.sleep
    _tokens: float = field(init=False)
    _updated_at: float = field(init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive")
        if self.capacity is None:
            self.capacity = max(1.0, self.rate_per_second)
        if self.capacity <= 0:
            raise ValueError("capacity must be positive")
        self._tokens = float(self.capacity)
        self._updated_at = self.clock()

    def acquire(self, tokens: float = 1.0) -> None:
        """Wait until *tokens* are available, then consume them."""

        if tokens <= 0 or tokens > float(self.capacity):
            raise ValueError("tokens must be greater than zero and no more than capacity")
        while True:
            with self._lock:
                now = self.clock()
                elapsed = max(0.0, now - self._updated_at)
                self._tokens = min(float(self.capacity), self._tokens + elapsed * self.rate_per_second)
                self._updated_at = now
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return
                wait_for = (tokens - self._tokens) / self.rate_per_second
            self.sleeper(max(0.0, wait_for))
