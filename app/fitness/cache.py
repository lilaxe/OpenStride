"""In-memory cache of the computations that re-read the whole history (streams included): reference
race times, current level (fitness_reference), training history.

These computations take several seconds and depend only on the loaded data and the day:
the result is kept as long as the data marker (`data_marker`: count, highest id
and last sync of activities, count and highest id of streams, cached zones) and the
day do not change. A sync changes the marker; `invalidate()` also clears the cache
explicitly after it and after a stream is written.
Each read returns a deep copy: a caller that modifies the result does not touch
the cache (results identical to a direct computation).
"""

import copy
import threading
from collections.abc import Callable
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityStream, AthleteZones
from app.fitness import aerobic_fitness, footing_heat, history

_lock = threading.Lock()
_marker: tuple | None = None
_values: dict[tuple, object] = {}
_computing: dict[tuple, threading.Lock] = {}  # only one computation at a time per key


def data_marker(db: Session) -> tuple:
    """Lightweight fingerprint of the data the cached computations depend on."""
    acts = db.query(func.count(Activity.id), func.max(Activity.id), func.max(Activity.synced_at)).one()
    # max(fetched_at) would require reading the whole streams table (slow): count + highest id,
    # a stream rewritten for the same run invalidates the cache (app.fitness.streams_cache)
    streams = db.query(func.count(ActivityStream.activity_id), func.max(ActivityStream.activity_id)).one()
    zones = db.query(func.max(AthleteZones.fetched_at)).scalar()
    return (*acts, *streams, zones)


def invalidate() -> None:
    """Clear the cache (after a sync)."""
    global _marker
    with _lock:
        _marker = None
        _values.clear()


def _lookup(marker: tuple, key: tuple) -> tuple[bool, object]:
    global _marker
    with _lock:
        if marker != _marker:
            _marker = marker
            _values.clear()
        if key in _values:
            return True, copy.deepcopy(_values[key])
        return False, None


def cached(db: Session, key: tuple, compute: Callable[[], object]) -> object:
    """Value of `compute()` for `key`, recomputed if the data has changed since. Two
    simultaneous requests (preloading + display) compute only once: the second waits."""
    marker = data_marker(db)
    found, value = _lookup(marker, key)
    if found:
        return value
    with _lock:
        key_lock = _computing.setdefault(key, threading.Lock())
    with key_lock:
        found, value = _lookup(marker, key)
        if found:
            return value
        value = compute()
        with _lock:
            if marker == _marker:
                _values[key] = copy.deepcopy(value)
    return value


def fitness_reference(db: Session, today: date) -> dict:
    """app.fitness.aerobic_fitness.fitness_reference, cached; heat correction calibrated on
    the runner's easy-run sensitivity (app.fitness.footing_heat, cached weather only)."""
    def compute() -> dict:
        heat_env = footing_heat.footing_heat(db, today, fetch_weather=False)
        return aerobic_fitness.fitness_reference(db, today, heat_env)
    return cached(db, ("fitness_reference", today), compute)


def level_series(db: Session, today: date, ends: tuple[date, ...]) -> list[float | None]:
    """app.fitness.aerobic_fitness.level_series (VDOT before calibration at each date of `ends`), cached;
    same heat correction as fitness_reference."""
    def compute() -> list[float | None]:
        heat_env = footing_heat.footing_heat(db, today, fetch_weather=False)
        return aerobic_fitness.level_series(db, list(ends), heat_env)
    return cached(db, ("level_series", today, ends), compute)


def training_history(db: Session, today: date) -> dict:
    """app.fitness.history.training_history, cached."""
    return cached(db, ("training_history", today), lambda: history.training_history(db, today))
