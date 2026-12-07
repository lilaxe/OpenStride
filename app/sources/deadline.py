"""Time bound of an operation that talks to the source (sync, on-demand download).

Shared by the API routes, the caches and the source clients: past the bound, a client sends no new
request and stops waiting for its quota (it raises instead, the caller keeps what is already stored).
"""

import time
from contextlib import contextmanager
from contextvars import ContextVar

# latest end of the current operation; one per thread / task (a sync and an on-demand download
# running at the same time each keep their own bound, none restores the other's)
_deadline: ContextVar[float | None] = ContextVar("source_deadline", default=None)


@contextmanager
def deadline(seconds: float):
    """Bound the duration of an operation (sync): past this delay, no new request nor
    quota wait; RuntimeError instead (the caller keeps what is already stored).
    Without this bound, an exhausted quota made each request wait up to 5 × 61 s: a sync
    endless from the interface's point of view."""
    token = _deadline.set(time.time() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def exceeded(extra_s: float = 0.0) -> bool:
    """The current operation would end past its bound if it waited `extra_s` more seconds."""
    at = _deadline.get()
    return at is not None and time.time() + extra_s > at
