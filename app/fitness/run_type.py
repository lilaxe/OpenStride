"""Type of a completed run: easy run, long run, intervals, threshold, race or unknown.

Read from the summary data already in the database (no stream to download), in order of reliability:
1. race: "race" event (Garmin) or workout_type 1 (Strava);
2. structured workout: INTERVAL_ACTIVE steps (Garmin workout followed on the watch), short and
   numerous manual laps, or workout_type 3 (Strava "workout");
3. Garmin training effect (VO2max, anaerobic, speed: intervals; lactate threshold: threshold);
4. time in zones 4-5 (Garmin): at least QUALITY_Z45_SHARE of the time = quality workout;
5. distance / duration: long run beyond LONG_KM or LONG_MIN (workout_type 2 on Strava);
6. otherwise easy run; without heart rate nor structure: unknown (duration alone says nothing about
   the intensity of a short run).

The Garmin "TEMPO" effect is not used alone: the watch gives it to many slightly brisk
easy runs (155 runs out of 574 in the development database); time in Z4-Z5 is also required.
"""

import json

from app.db.models import Activity

LONG_KM = 16.0  # long run: at least this distance...
LONG_MIN = 85  # ... or this moving time (minutes)
QUALITY_Z45_SHARE = 0.2  # share of time in zones 4-5 that makes a quality workout
INTERVAL_MIN_REPS = 2  # active steps of a structured workout
MANUAL_LAP_MAX_S = 150  # short manual lap (rep): 2 min 30 at most
GARMIN_SPEED_LABELS = {"VO2MAX", "ANAEROBIC_CAPACITY", "SPEED"}
GARMIN_THRESHOLD_LABELS = {"LACTATE_THRESHOLD"}
STRAVA_RACE, STRAVA_LONG, STRAVA_WORKOUT = 1, 2, 3

# key -> (label, closest plan workout type: E easy run, L long run, Q quality, R race)
RUN_SESSION_TYPES = {
    "easy": ("easy run", "E"),
    "long": ("long run", "L"),
    "interval": ("intervals", "Q"),
    "threshold": ("threshold", "Q"),
    "race": ("race", "R"),
    "unknown": ("unknown type", None),
}


def _raw(activity: Activity) -> dict:
    try:
        return json.loads(activity.raw_json or "{}") or {}
    except ValueError:
        return {}


def _structured(raw: dict, distance_km: float) -> bool:
    """Workout split into reps: Garmin workout steps, or short manual laps more
    numerous than the automatic per-kilometre laps."""
    active = sum(s.get("noOfSplits") or 0 for s in raw.get("splitSummaries") or [] if s.get("splitType") == "INTERVAL_ACTIVE")
    if active >= INTERVAL_MIN_REPS:
        return True
    laps, shortest = raw.get("lapCount") or 0, raw.get("minActivityLapDuration")
    return bool(shortest and shortest <= MANUAL_LAP_MAX_S and laps >= max(6, 1.5 * distance_km))


def _z45_share(raw: dict) -> float | None:
    zones = [raw.get(f"hrTimeInZone_{z}") for z in range(1, 6)]
    total = sum(z or 0 for z in zones)
    return ((zones[3] or 0) + (zones[4] or 0)) / total if total else None


def classify_run(activity: Activity) -> str:
    """RUN_SESSION_TYPES key of a run."""
    raw = _raw(activity)
    distance_km = (activity.distance_m or 0) / 1000
    minutes = (activity.moving_time_s or 0) / 60
    workout_type = activity.workout_type
    if workout_type == STRAVA_RACE or (raw.get("eventType") or {}).get("typeKey") == "race":
        return "race"
    label = raw.get("trainingEffectLabel")
    structured = _structured(raw, distance_km) or workout_type == STRAVA_WORKOUT
    if label in GARMIN_THRESHOLD_LABELS:
        return "threshold"
    if label in GARMIN_SPEED_LABELS or structured:
        return "interval"
    z45 = _z45_share(raw)
    if z45 is not None and z45 >= QUALITY_Z45_SHARE:
        return "threshold"
    if workout_type == STRAVA_LONG or distance_km >= LONG_KM or minutes >= LONG_MIN:
        return "long"
    if z45 is not None or label or activity.average_heartrate:
        return "easy"
    return "unknown"


def run_type_info(activity: Activity) -> dict:
    """{"key", "label", "kind"}: type of the run, displayed label, plan workout type."""
    key = classify_run(activity)
    label, kind = RUN_SESSION_TYPES[key]
    return {"key": key, "label": label, "kind": kind}
