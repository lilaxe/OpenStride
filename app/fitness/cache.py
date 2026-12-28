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
from app.db.models import Activity, ActivityFeedback, ActivityStream, AppSetting, AthleteZones, DailyWellness
from app.fitness import aerobic_fitness, footing_heat, history, mas_test, physio_settings, recent_runs_level
from app.fitness.period import MAX_PERIOD_WEEKS
from app.fitness.vdot import mas_kmh, vdot_from_mas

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
def _level_inputs_changed(session: Session, *_args) -> None:
    """Changes that the activity marker alone cannot see, including a switch of calibration model."""
    for row in session.new.union(session.dirty).union(session.deleted):
        if ((isinstance(row, Activity) and inspect(row).attrs.weather_temp_c.history.has_changes())
                or (isinstance(row, DailyWellness) and (row in session.deleted or inspect(row).attrs.resting_hr.history.has_changes()))
                or (isinstance(row, ActivityFeedback) and (row in session.deleted or any(
                    inspect(row).attrs[name].history.has_changes() for name in ("mas_test", "mas_test_kmh"))))
                or (isinstance(row, AppSetting) and row.key == physio_settings.KEY)):
            session.info["invalidate_level"] = True
            break


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    if session.info.pop("invalidate_level", False):
        invalidate()


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop("invalidate_level", None)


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
            # Entries are private snapshots. Replacing or dropping one cannot mutate a reader's reference.
            return True, _values[key]
        return False, None


def cached(db: Session, key: tuple, compute: Callable[[], object]) -> object:
    """Value of `compute()` for `key`, recomputed if the data has changed since. Two
    simultaneous requests (preloading + display) compute only once: the second waits."""
    marker = (_generation, data_marker(db))
    found, value = _lookup(marker, key)
    if found:
        return fast_copy(value)
    with _lock:
        key_lock = _computing.setdefault(key, threading.Lock())
    with key_lock:
        marker = (_generation, data_marker(db))
        found, value = _lookup(marker, key)
        if found:
            return fast_copy(value)
        value = compute()
        snapshot = fast_copy(value)
        with _lock:
            if marker == _marker:
                _values[key] = snapshot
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


def _estimated_reference(db: Session, today: date) -> dict:
    """Level estimated without the MAS tests, cached: that of the last runs (app.fitness.recent_runs_level, details in `runs`); without
    enough runs with a heart rate, that of the reference race (app.fitness.aerobic_fitness, `runs` None). Heat correction
    calibrated on the runner's easy-run sensitivity (app.fitness.footing_heat, cached weather only)."""
    def compute() -> dict:
        level = recent_runs_level.recent_runs_level(db, today, heat_env(db, today))
        if level is None:
            return {**_race_reference(db, today), "runs": None}
        return {"vdot": round(vdot_from_mas(level["mas"]), 1), "method": f"last {level['runs_used']} runs",
                "confidence": level["confidence"], "n_runs_current": level["runs_used"], "runs": level}
    return cached(db, ("estimated_reference", today), compute)


def _mas(vdot: float | None) -> float | None:
    return mas_kmh(vdot) if vdot else None


def estimated_mas(db: Session, day: date) -> float | None:
    """MAS estimated on `day` without the MAS tests nor the calibration."""
    mas = _mas(_estimated_reference(db, day).get("vdot"))
    return round(mas, 1) if mas else None


def fitness_reference(db: Session, today: date) -> dict:
    """Level of the runner, cached: the estimate (_estimated_reference), corrected by the latest MAS test while it counts
    (app.fitness.mas_test, details in `mas_test`)."""
    def compute() -> dict:
        found = _estimated_reference(db, today)
        test = mas_test.current(db, today)
        if test is None:
            return found
        estimate, before = _mas(found.get("vdot")), _mas(_estimated_series(db, today, (test.day,))[0])
        mas = mas_test.corrected(test, today, estimate, before)
        runs = found.get("runs")
        if runs:  # same correction for the range; the test answers the question a fast effort raises
            ratio = mas / estimate
            runs = {**runs, **{k: round(runs[k] * ratio, 2) for k in ("mas", "mas_low", "mas_high")}, "faster_effort": None}
        return {**found, "vdot": round(vdot_from_mas(mas), 1), "runs": runs, "method": found["method"] if estimate else "MAS test",
                "confidence": found.get("confidence") or "medium",
                "mas_test": {"key": test.key, "label": mas_test.PROTOCOLS[test.key].label, "date": test.day.isoformat(),
                             "mas": test.mas, "activity_id": test.activity_id, "estimated_mas": round(estimate, 1) if estimate else None,
                             "weight_pct": round(100 * test.weight(today))}}
    return cached(db, ("fitness_reference", today), compute)


def detected_races(db: Session, today: date) -> list[dict]:
    """Races that can set the level without enough runs with a heart rate."""
    return _race_reference(db, today).get("detected", [])


_series_lock = threading.Lock()


def _series_runs(db: Session, today: date, since: date, until: date, heat: dict, marker: tuple) -> list:
    """Reuse per-run estimates across overlapping windows. Keep just one interval, without the streams."""
    key = ("series_runs",)
    _, previous = _lookup(marker, key)

    def read(start, end):
        return recent_runs_level.run_levels(db, start, end, heat, reference_day=today)

    if previous and previous[0] == today and since <= previous[2] and until >= previous[1]:
        _, start, end, runs = previous
        if since < start:
            runs = read(since, start - timedelta(days=1)) + runs
        if until > end:
            runs = runs + read(end + timedelta(days=1), until)
        since, until = min(start, since), max(end, until)
    else:
        runs = read(since, until)
    if (until - since).days <= 7 * (MAX_PERIOD_WEEKS + recent_runs_level.MAX_AGE_WEEKS):
        with _lock:
            if marker == _marker:
                _values[key] = (today, since, until, runs)
    return runs


def level_series(db: Session, today: date, ends: tuple[date, ...]) -> list[float | None]:
    """Uncalibrated VDOT by day, each corrected by the MAS test known that day."""
    tests = mas_test.history(db, ends[-1]) if ends else []
    used = {day: test for day in ends if (test := mas_test.active(tests, day))}
    if not used:
        return _estimated_series(db, today, ends)
    days = tuple(sorted({*ends, *(test.day for test in used.values())}))
    found = dict(zip(days, _estimated_series(db, today, days), strict=True))
    return [round(vdot_from_mas(mas_test.corrected(used[day], day, _mas(found[day]), _mas(found[used[day].day]))), 1)
            if day in used else found[day] for day in ends]


def _estimated_series(db: Session, today: date, ends: tuple[date, ...]) -> list[float | None]:
    """VDOT by day without the MAS tests. Slider ranges overlap, so keep each point once, including missing values.
    All points use the heat model and maximum HR as of `today`, independent of the order of requests."""
    if not ends:
        return []
    key = ("level_series", today)
    with _series_lock:
        marker = (_generation, data_marker(db))
        _, known = _lookup(marker, key)
        points = dict(known or {})
        missing = sorted(set(ends).difference(points))
        if missing:
            heat = heat_env(db, today)
            since = missing[0] - timedelta(weeks=recent_runs_level.MAX_AGE_WEEKS)
            levels = _series_runs(db, today, since, missing[-1], heat, marker)
            fallback = []
            for day in missing:
                level = recent_runs_level.level_on(levels, day)
                if level:
                    points[day] = round(vdot_from_mas(level["mas"]), 1)
                else:
                    fallback.append(day)
            if fallback:
                races = aerobic_fitness.level_series(db, fallback, heat, reference_day=today)
                points.update(zip(fallback, races, strict=True))
            kept = points if len(points) <= MAX_PERIOD_WEEKS else {d: points[d] for d in ends[-MAX_PERIOD_WEEKS:]}
            with _lock:
                if marker == _marker:
                    _values[key] = kept
        return [points[day] for day in ends]


def level_spread(db: Session, today: date, days: tuple[date, ...]) -> list[tuple[float, float] | None]:
    """(fast, cautious) MAS of each day (ascending), as a share of its estimate, from the runs known then; None when the
    level of that day comes from a race. Same runs and same reference as `level_series`."""
    with _series_lock:
        marker = (_generation, data_marker(db))
        since = days[0] - timedelta(weeks=recent_runs_level.MAX_AGE_WEEKS)
        runs = _series_runs(db, today, since, days[-1], heat_env(db, today), marker)
    levels = [recent_runs_level.level_on(runs, day) for day in days]
    return [(x["mas_high"] / x["mas"], x["mas_low"] / x["mas"]) if x else None for x in levels]


def training_history(db: Session, today: date) -> dict:
    """app.fitness.history.training_history, cached."""
    return cached(db, ("training_history", today), lambda: history.training_history(db, today))
