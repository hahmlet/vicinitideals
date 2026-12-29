"""Work a page needs once per process, done by one thread while the others wait.

``functools.lru_cache`` remembers an answer but does not stop two threads
working out the same one side by side. After a deploy the start-up warming and
the first page opened did exactly that: every one of them read the whole rule
set for itself, all taking turns on the one interpreter, and the page check
took 53 s to open instead of about ten (FOLLOWUPS 581).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Hashable
from functools import lru_cache, wraps
from typing import TypeVar

K = TypeVar("K", bound=Hashable)
T = TypeVar("T")


def once(make: Callable[[], T]) -> Callable[[], T]:
    """``make()``, worked out once per process; a caller that arrives meanwhile
    waits for that answer. A failure is not remembered. The lock may be taken
    again by its own thread, so one of these can call another."""
    lock = threading.RLock()
    cached = lru_cache(maxsize=1)(make)

    @wraps(make)
    def shared() -> T:
        with lock:
            return cached()

    shared.cache_clear = cached.cache_clear  # type: ignore[attr-defined]
    shared.cache_info = cached.cache_info  # type: ignore[attr-defined]
    return shared


def once_per_key(make: Callable[[K], T]) -> Callable[[K], T]:
    """:func:`once` for each argument: ``make(key)`` is worked out once per key,
    and only callers after the same key wait for each other."""
    guard = threading.Lock()
    made: dict[K, Callable[[], T]] = {}

    @wraps(make)
    def shared(key: K) -> T:
        with guard:
            ask = made.setdefault(key, once(lambda: make(key)))
        return ask()

    shared.cache_clear = made.clear  # type: ignore[attr-defined]
    return shared


__all__ = ["once", "once_per_key"]
