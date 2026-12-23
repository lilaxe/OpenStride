"""Records (best 5 km / 10 km / half marathon / marathon on road), records per sport and projection
of the other distances from the most recent record (Riegel formula)."""

import bisect
import json
from datetime import date, datetime, timedelta

from app.db.database import SessionLocal
from app.db.models import Activity, ActivityStream
from app.fitness.activity_types import HIKE_TYPES, RIDE_TYPES, is_trail
from app.fitness.cache import cached
from app.fitness.vdot import compute_vdot

# Reference distances of road records. A record only makes sense over the exact
# distance: a 9.9 km or 19.4 km run is therefore not kept as "10 km" / "half".
DISTANCE_TARGETS = [
    ("5 km", 5.0),
    ("10 km", 10.0),
    ("Half marathon (21.1 km)", 21.0975),
    ("Marathon (42.2 km)", 42.195),  # empty as long as no 42.2 km road run is detected
]

# Without a cached stream, a run is kept only if it is (almost) of the target
# distance: below 2 % less or beyond +15 %, the average pace no longer represents
# the effort over the target distance.
MIN_DISTANCE_RATIO = 0.98
MAX_DISTANCE_RATIO_ESTIMATED = 1.15
# Road only: a very hilly profile distorts the comparison with a flat race time.
MAX_ROAD_ELEVATION_M_PER_KM = 25
# Projection: relies only on recent fitness.
PREDICTION_MAX_AGE_DAYS = 365
RIEGEL_EXPONENT = 1.06
SEMI_KM = 21.0975


def get_records() -> dict:
    """Best road times, longest / highest / longest duration per sport, cached (app.fitness.cache)."""
    db = SessionLocal()
    try:
        return cached(db, ("records", date.today()), lambda: _compute_records(db))
    finally:
        db.close()


def _compute_records(db) -> dict:
    activities = (
        db.query(Activity)
        .filter(Activity.distance_m.isnot(None))
        .filter(Activity.moving_time_s.isnot(None))
        .filter(Activity.moving_time_s > 0)
        .all()
    )
    road = [a for a in activities if a.type == "Run" and not is_trail(a)]
    trail = [a for a in activities if is_trail(a)]
    rides = [a for a in activities if a.type in RIDE_TYPES]
    hikes = [a for a in activities if a.type in HIKE_TYPES]

    # streams read only once per run, in one query, shared between the distances
    windows = _best_windows(db, [a.id for a in road])
    bests = {label: _best_for_distance(road, km, windows) for label, km in DISTANCE_TARGETS}
    return {
        "bests": bests,
        "sports": {
            "run": _sport_block("Running (road)", road),
            "trail": _sport_block("Trail", trail),
            "ride": _sport_block("Cycling", rides),
            "hike": _sport_block("Hiking", hikes),
        },
        "prediction": _predict_race_time(bests),
    }


def best_vdot(bests: dict) -> tuple[float, dict] | None:
    """(VDOT, record) of the record with the highest VDOT, None without a record.

    The highest rather than a fixed priority 10 km > 5 km > half: a "best 5 km"
    is often just a normal run that fell within the distance range, not a true
    maximal effort -- it would give an underestimated VDOT (hence paces too slow) if it
    took precedence over a 10 km run as a race. The highest VDOT reflects the true fitness of
    the moment: it is physiologically impossible to "exceed" one's actual fitness.
    """
    candidates = [b for b in bests.values() if b]
    if not candidates:
        return None
    return max(((compute_vdot(b["distance_km"], b["moving_time_s"]), b) for b in candidates), key=lambda x: x[0])


def _sport_block(label: str, activities: list[Activity]) -> dict:
    """Total volume and most notable efforts of a sport (distance, elevation gain, duration)."""
    longest = max(activities, key=lambda a: a.distance_m or 0, default=None)
    climb = max(activities, key=lambda a: a.total_elevation_gain or 0, default=None)
    longest_time = max(activities, key=lambda a: a.moving_time_s or 0, default=None)
    return {
        "label": label,
        "count": len(activities),
        "total_km": round(sum(a.distance_m or 0 for a in activities) / 1000, 1),
        "longest_distance": _effort_summary(longest) if longest else None,
        "most_elevation": _effort_summary(climb) if climb and climb.total_elevation_gain else None,
        "longest_time": _effort_summary(longest_time) if longest_time else None,
    }


def _best_window_seconds(time_s: list, dist_m: list, target_m: float) -> float | None:
    """Shortest time to cover `target_m` anywhere in the run (sliding
    window over the stream) -- gives the true time of a 5 km within a 10 km."""
    if not time_s or not dist_m or len(time_s) != len(dist_m) or dist_m[-1] < target_m:
        return None
    best = None
    for j in range(1, len(dist_m)):
        if dist_m[j] < target_m:
            continue
        i = bisect.bisect_right(dist_m, dist_m[j] - target_m) - 1
        if i < 0:
            continue
        # interpolation on the start point to match the exact distance
        span = dist_m[i + 1] - dist_m[i] if i + 1 < len(dist_m) else 0
        frac = (dist_m[j] - target_m - dist_m[i]) / span if span > 0 else 0
        t_start = time_s[i] + frac * (time_s[i + 1] - time_s[i]) if i + 1 < len(time_s) else time_s[i]
        elapsed = time_s[j] - t_start
        if elapsed > 0 and (best is None or elapsed < best):
            best = elapsed
    return best


STREAM_BATCH = 500  # ids per IN (...) query, under the SQLite variable limit


# best windows of each run, kept while its stream is the same: a new activity or stream (which clears
# app.fitness.cache) only computes its own
_windows: dict[int, tuple[tuple, dict[float, float | None]]] = {}


def _best_windows(db, activity_ids: list[int]) -> dict[int, dict[float, float | None]]:
    """Fastest time (s) over each distance of DISTANCE_TARGETS per run, from the already cached streams only: records
    must never trigger API calls (quota). A run without a stored stream is absent."""
    found: dict[int, dict[float, float | None]] = {}
    for k in range(0, len(activity_ids), STREAM_BATCH):
        rows = (db.query(ActivityStream.activity_id, ActivityStream.time_json, ActivityStream.distance_json)
                .filter(ActivityStream.activity_id.in_(activity_ids[k:k + STREAM_BATCH])).all())
        for activity_id, time_json, distance_json in rows:
            if time_json and distance_json:
                stream = (hash(time_json), hash(distance_json))
                known = _windows.get(activity_id)
                if known is None or known[0] != stream:
                    time_s, dist_m = json.loads(time_json), json.loads(distance_json)
                    known = (stream, {km: _best_window_seconds(time_s, dist_m, km * 1000) for _, km in DISTANCE_TARGETS})
                    _windows[activity_id] = known
                found[activity_id] = known[1]
    return found


def _best_for_distance(road: list[Activity], target_km: float, windows: dict[int, dict]) -> dict | None:
    """Best time over `target_km`: fastest window of the stream when it is cached
    (exact time), otherwise average pace of a run of that distance (estimate)."""
    target_m = target_km * 1000
    best = None
    for a in road:
        km = a.distance_m / 1000
        if km < target_km * MIN_DISTANCE_RATIO:
            continue
        if (a.total_elevation_gain or 0) / km > MAX_ROAD_ELEVATION_M_PER_KM:
            continue

        time_s = windows.get(a.id, {}).get(target_km)
        exact = time_s is not None
        if time_s is None:
            if km > target_km * MAX_DISTANCE_RATIO_ESTIMATED:
                continue
            time_s = a.moving_time_s / a.distance_m * target_m  # average pace -> target distance

        if best is None or time_s < best["moving_time_s"]:
            best = {
                "activity_id": a.id,
                "name": a.name,
                "date": a.start_date_local.date().isoformat() if a.start_date_local else None,
                "distance_km": round(target_km, 2),
                "moving_time_s": round(time_s),
                "pace_min_km": round(time_s / 60 / target_km, 2),
                "exact": exact,
                "activity_distance_km": round(km, 2),
            }
    return best


def _effort_summary(activity: Activity) -> dict:
    """Displayable summary of a record activity."""
    km = activity.distance_m / 1000
    return {
        "activity_id": activity.id,
        "name": activity.name,
        "date": activity.start_date_local.date().isoformat() if activity.start_date_local else None,
        "distance_km": round(km, 2),
        "moving_time_s": activity.moving_time_s,
        "elevation_m": round(activity.total_elevation_gain or 0),
        "pace_min_km": round(activity.moving_time_s / 60 / km, 2) if km else None,
    }


def _riegel(source: dict, km: float) -> float:
    """Predicted time over `km` from `source` (Riegel: T2 = T1 x (D2/D1)^1.06)."""
    return source["moving_time_s"] * (km / source["distance_km"]) ** RIEGEL_EXPONENT


def _predict_race_time(bests: dict) -> dict | None:
    """Projection of the other distances from the most recent record less than a year old.

    `races`: one row per other distance of DISTANCE_TARGETS. `predicted_seconds` /
    `predicted_pace_min_km`: half marathon (the record itself if the source is a half), read by
    the analysis and the AI coach."""
    cutoff = (datetime.now() - timedelta(days=PREDICTION_MAX_AGE_DAYS)).date().isoformat()
    recent = [(label, b) for label, b in bests.items() if b and b["date"] and b["date"] >= cutoff]
    if not recent:
        return None
    # on the same date (5 km taken within a 10 km), the longest distance: the race itself
    source_label, source = max(recent, key=lambda lb: (lb[1]["date"], lb[1]["distance_km"]))

    races = []
    for label, km in DISTANCE_TARGETS:
        if label == source_label:
            continue
        seconds = _riegel(source, km)
        races.append({"label": label, "distance_km": km, "predicted_seconds": round(seconds),
                      "predicted_pace_min_km": round(seconds / 60 / km, 2)})
    semi = source["moving_time_s"] if abs(source["distance_km"] - SEMI_KM) < 0.01 else _riegel(source, SEMI_KM)
    return {
        "source_label": source_label,
        "source_distance_km": source["distance_km"],
        "source_time_s": source["moving_time_s"],
        "source_activity": source["name"],
        "source_date": source["date"],
        "races": races,
        "predicted_seconds": round(semi),
        "predicted_pace_min_km": round(semi / 60 / SEMI_KM, 2),
    }
