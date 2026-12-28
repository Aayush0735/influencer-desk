"""Retry with exponential backoff and jitter, plus a small thread-safe rate limiter."""

import random
import threading
import time
from collections.abc import Callable
from typing import TypeVar

from tenacity import RetryCallState, Retrying, retry_if_exception_type, stop_after_attempt

from app.config import get_settings
from app.integrations.errors import RateLimited, TransientError

T = TypeVar("T")
MAX_WAIT = 60.0


def _wait(state: RetryCallState) -> float:
    base = get_settings().retry_base_seconds
    delay = min(base * 2 ** (state.attempt_number - 1), MAX_WAIT)
    delay += random.uniform(0, delay / 4)
    error = state.outcome.exception() if state.outcome else None
    if isinstance(error, RateLimited) and error.retry_after:
        delay = max(delay, min(error.retry_after, MAX_WAIT))
    return delay


def with_retry(fn: Callable[[], T], on_retry: Callable[[], None] | None = None, retry_on: type[Exception] = TransientError) -> T:
    """Retry only errors that can succeed later. Permission, auth and not-found errors fail at once."""

    def before_sleep(_: RetryCallState) -> None:
        if on_retry:
            on_retry()

    return Retrying(
        retry=retry_if_exception_type(retry_on),
        stop=stop_after_attempt(get_settings().max_retries),
        wait=_wait,
        before_sleep=before_sleep,
        reraise=True,
    )(fn)


class RateLimiter:
    """Spaces calls evenly. One instance is shared by every thread that uses a provider."""

    def __init__(self, per_minute: int):
        self.interval = 60.0 / per_minute if per_minute > 0 else 0.0
        self._next = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            slot = max(self._next, now)
            self._next = slot + self.interval
        if slot > now:
            time.sleep(slot - now)
