"""Keep concurrent public profile reads inside a single scan's time and rate budgets."""

from contextlib import contextmanager
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError

import public

# One discovery pass per runner process. Nested category workers share these gates.
_lock = Lock()
_deadline = None
_next = {}
_limited = False


@contextmanager
def budget(seconds):
    global _deadline, _limited
    _deadline = monotonic() + seconds
    _limited = False
    _next.clear()
    try:
        yield
    finally:
        _deadline = None


def exhausted():
    return _deadline is not None and (_limited or monotonic() >= _deadline)


def _reserve(url):
    # Below the per-10-second limits, including retries. No waiting inside the lock.
    if url.startswith(public.GAMMA):
        lane, rate = "events", 25
    elif url.endswith(("/positions", "/activity")):
        lane, rate = "history", 14
    else:
        lane, rate = "profiles", 30
    with _lock:
        now = monotonic()
        slot = max(now, _next.get(lane, now))
        if _limited or slot >= _deadline:
            raise TimeoutError("Discovery budget exhausted")
        _next[lane] = slot + 1 / rate
    if slot > now:
        sleep(slot - now)
    if exhausted():
        raise TimeoutError("Discovery budget exhausted")


def get(url, **params):
    global _limited
    if _deadline is None:
        return public.get(url, **params)
    try:
        return public.get(url, before_read=lambda: _reserve(url),
                          retry_rate_limit=False, **params)
    except HTTPError as exc:
        if exc.code == 429:
            _limited = True
        raise
