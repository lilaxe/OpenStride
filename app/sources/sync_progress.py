"""Progress of the running sync: number of new activities stored so far, phase and percentage.

The sources report each new activity as they read them; the interface polls
`GET /api/sync/progress` once per second after a few seconds of syncing, to show the
user that the sync is working. One sync at a time (see routes_sync), so a single state.
"""

import threading
import time

_lock = threading.Lock()
_state = {"running": False, "synced": 0, "started": 0.0, "phase": None, "percent": None}


def start() -> None:
    with _lock:
        _state.update(running=True, synced=0, started=time.monotonic(), phase=None, percent=None)


def update(synced: int, percent: int | None = None, phase: str | None = None) -> None:
    """Number of new activities found so far by the running sync; `percent` (0-100) of the current
    `phase` when it can be known (position of the activities read in the history period)."""
    with _lock:
        _state["synced"] = synced
        if phase is not None:
            _state["phase"] = phase
        if percent is not None:
            _state["percent"] = max(0, min(100, int(percent)))


def period_percent(day: str | None, start: str, today: str) -> int | None:
    """Percentage of the history period (start -> today, ISO dates) covered up to `day`."""
    if not day:
        return None
    from datetime import date

    total = (date.fromisoformat(today) - date.fromisoformat(start)).days
    if total <= 0:
        return None
    return round(100 * (date.fromisoformat(day[:10]) - date.fromisoformat(start)).days / total)


def finish() -> None:
    with _lock:
        _state["running"] = False


def snapshot() -> dict:
    with _lock:
        elapsed = time.monotonic() - _state["started"] if _state["running"] else 0.0
        return {"running": _state["running"], "synced": _state["synced"], "elapsed_s": round(elapsed),
                "phase": _state["phase"], "percent": _state["percent"]}
