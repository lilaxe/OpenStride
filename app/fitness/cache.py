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

import threading
import time
import weakref
from collections.abc import Callable
from datetime import date, timedelta

from sqlalchemy import event, func, inspect
from sqlalchemy.orm import Session

from app.fitness.copying import fast_copy
from app.db.database import commits
from app.db.models import Activity, ActivityStream, AthleteZones
from app.fitness import aerobic_fitness, footing_heat, history, recent_runs_level
from app.fitness.vdot import vdot_from_mas

_lock = threading.Lock()
_marker: tuple | None = None
_values: dict[tuple, object] = {}
_computing = weakref.WeakValueDictionary()  # only one computation at a time per key


_generation = 0  # raised by invalidate(): the markers already read are read again
MARKER_MAX_AGE_S = 1.0


def data_marker(db: Session) -> tuple:
    """Lightweight fingerprint of the data the cached computations depend on. One request asks for it about ten
    times: read once per session, again after a write of that session, invalidate() or MARKER_MAX_AGE_S."""
    kept = db.info.get("data_marker")
    if kept and kept[0] == _generation and time.monotonic() - kept[1] < MARKER_MAX_AGE_S:
        return kept[2]
    generation, now, marker = _generation, time.monotonic(), _read_marker(db)
    db.info["data_marker"] = (generation, now, marker)
    return marker


@event.listens_for(Session, "before_flush")
def _weather_changed(session: Session, *_args) -> None:
    if any(isinstance(a, Activity) and inspect(a).attrs.weather_temp_c.history.has_changes()
           for a in session.dirty):
        session.info["invalidate_heat"] = True


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    if session.info.pop("invalidate_heat", False):
        invalidate()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop("invalidate_heat", None)


@event.listens_for(Session, "after_flush")
@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_rollback")
def _forget_marker(session: Session, *_args) -> None:
    session.info.pop("data_marker", None)


def _read_marker(db: Session) -> tuple:
    acts = db.query(func.count(Activity.id), func.max(Activity.id), func.max(Activity.synced_at)).one()
    # max(fetched_at) would require reading the whole streams table (slow): count + highest id,
    # a stream rewritten for the same run invalidates the cache (app.fitness.streams_cache)
    streams = db.query(func.count(ActivityStream.activity_id), func.max(ActivityStream.activity_id)).one()
    zones = db.query(func.max(AthleteZones.fetched_at)).scalar()
    return (*acts, *streams, zones)


def invalidate() -> None:
    """Clear the cache (after a sync)."""
    global _marker, _generation
    with _lock:
        _generation += 1
        _marker = None
        _values.clear()
        _last_shared.clear()


def _lookup(marker: tuple, key: tuple) -> tuple[bool, object]:
    global _marker
    with _lock:
        if marker != _marker:
            _marker = marker
            _values.clear()
        if key in _values:
            return True, fast_copy(_values[key])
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
                _values[key] = fast_copy(value)
    return value


SAME_MOMENT_S = 10.0
_last_shared: dict[tuple, tuple[int, float, object]] = {}


def same_moment(key: tuple, compute: Callable[[], object]) -> object:
    """Value of `compute()` shared by the requests of one display: computed once, reused for SAME_MOMENT_S at most and
    only while nothing is saved in the database (settings included). A single value is kept."""
    with _lock:
        key_lock = _computing.setdefault(("same_moment", *key), threading.Lock())
    with key_lock:
        saved = commits()
        kept = _last_shared.get(key)
        if kept is None or kept[0] != saved or time.monotonic() - kept[1] > SAME_MOMENT_S:
            kept = (saved, time.monotonic(), compute())
            _last_shared.clear()
            _last_shared[key] = kept
        return fast_copy(kept[2])


def heat_env(db: Session, today: date) -> dict:
    """Heat effect of the runner's easy runs, cached weather only: the same for every level computation of the day."""
    return cached(db, ("heat_env", today), lambda: footing_heat.footing_heat(db, today))


def _race_reference(db: Session, today: date) -> dict:
    """Level of the reference race (app.fitness.aerobic_fitness), cached."""
    return cached(db, ("race_reference", today),
                  lambda: aerobic_fitness.fitness_reference(db, today, heat_env(db, today)))


def fitness_reference(db: Session, today: date) -> dict:
    """Level of the runner, cached: that of the last runs (app.fitness.recent_runs_level, details in `runs`); without
    enough runs with a heart rate, that of the reference race (app.fitness.aerobic_fitness, `runs` None). Heat correction
    calibrated on the runner's easy-run sensitivity (app.fitness.footing_heat, cached weather only)."""
    def compute() -> dict:
        level = recent_runs_level.recent_runs_level(db, today, heat_env(db, today))
        if level is None:
            return {**_race_reference(db, today), "runs": None}
        return {"vdot": round(vdot_from_mas(level["mas"]), 1), "method": f"last {level['runs_used']} runs",
                "confidence": level["confidence"], "n_runs_current": level["runs_used"], "runs": level}
    return cached(db, ("fitness_reference", today), compute)


def detected_races(db: Session, today: date) -> list[dict]:
    """Races that can set the level without enough runs with a heart rate."""
    return _race_reference(db, today).get("detected", [])


def level_series(db: Session, today: date, ends: tuple[date, ...]) -> list[float | None]:
    """VDOT before calibration at each date of `ends` (ascending), cached: each run read once, then each day with the
    runs known then; same rule and same heat correction as fitness_reference."""
    def compute() -> list[float | None]:
        if not ends:
            return []
        heat = heat_env(db, today)
        since = ends[0] - timedelta(weeks=recent_runs_level.MAX_AGE_WEEKS)
        levels = recent_runs_level.run_levels(db, since, ends[-1], heat)
        found = [recent_runs_level.level_on(levels, day) for day in ends]
        races = aerobic_fitness.level_series(db, list(ends), heat) if None in found else found
        return [round(vdot_from_mas(x["mas"]), 1) if x else race for x, race in zip(found, races, strict=True)]
    return cached(db, ("level_series", today, ends), compute)


def training_history(db: Session, today: date) -> dict:
    """app.fitness.history.training_history, cached."""
    return cached(db, ("training_history", today), lambda: history.training_history(db, today))
