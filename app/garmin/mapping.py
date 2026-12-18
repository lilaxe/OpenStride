"""Conversion of Garmin data to the common model (Strava vocabulary).

Computations (fitness, records, plan) filter on Strava types ("Run", "Ride"...) and
workout_type (1 = race): translated here rather than duplicating these rules per source.
"""

import json
from datetime import date, datetime

from app.fitness.activity_types import WORKOUT_TYPE_RACE

# Garmin typeKey -> Strava (type, sport_type). Absent = "Workout" (like Strava for
# activities without a dedicated type), sport_type = original typeKey to keep the information.
TYPE_MAP = {
    "running": ("Run", "Run"),
    "street_running": ("Run", "Run"),
    "track_running": ("Run", "Run"),
    "treadmill_running": ("Workout", "Treadmill"),  # indoor: category "other" (D+ entered by hand; a run again by choice)
    "indoor_running": ("Run", "Run"),
    "virtual_run": ("Run", "VirtualRun"),
    "trail_running": ("Run", "TrailRun"),
    "ultra_run": ("Run", "TrailRun"),
    "cycling": ("Ride", "Ride"),
    "road_biking": ("Ride", "Ride"),
    "gravel_cycling": ("Ride", "GravelRide"),
    "mountain_biking": ("Ride", "MountainBikeRide"),
    "cyclocross": ("Ride", "GravelRide"),
    "indoor_cycling": ("VirtualRide", "VirtualRide"),
    "virtual_ride": ("VirtualRide", "VirtualRide"),
    "e_bike_fitness": ("EBikeRide", "EBikeRide"),
    "e_bike_mountain": ("EBikeRide", "EMountainBikeRide"),
    "hiking": ("Hike", "Hike"),
    "walking": ("Walk", "Walk"),
    "casual_walking": ("Walk", "Walk"),
    "speed_walking": ("Walk", "Walk"),
    "lap_swimming": ("Swim", "Swim"),
    "open_water_swimming": ("Swim", "Swim"),
    "strength_training": ("WeightTraining", "WeightTraining"),
    "hiit": ("Workout", "HighIntensityIntervalTraining"),
    "yoga": ("Yoga", "Yoga"),
    "pilates": ("Pilates", "Pilates"),
    "indoor_cardio": ("Workout", "Workout"),
    "pool_swimming": ("Swim", "Swim"),
    "kayaking_v2": ("Kayaking", "Kayaking"),
    "kayaking": ("Kayaking", "Kayaking"),
    "rock_climbing": ("RockClimbing", "RockClimbing"),
    "bouldering": ("RockClimbing", "RockClimbing"),
    "indoor_climbing": ("RockClimbing", "RockClimbing"),
    "soccer": ("Soccer", "Soccer"),
    "tennis": ("Workout", "Tennis"),
    "tennis_v2": ("Workout", "Tennis"),
    "padel": ("Workout", "Padel"),
    "paddelball": ("Workout", "Padel"),
    "volleyball": ("Workout", "Volleyball"),
}


def _parse_dt(value: str | None) -> datetime | None:
    """Garmin date "yyyy-MM-dd HH:mm:ss" (sometimes ".0" or "T") -> naive datetime."""
    if not value:
        return None
    return datetime.fromisoformat(value.replace("T", " ").split(".")[0])


def activity_fields(raw: dict) -> dict:
    """Activity columns from a Garmin summary (SummarizedActivityDTO)."""
    type_key = (raw.get("activityType") or {}).get("typeKey") or ""
    type_, sport_type = TYPE_MAP.get(type_key, ("Workout", type_key or "Workout"))
    event_key = (raw.get("eventType") or {}).get("typeKey")
    cadence = raw.get("averageRunningCadenceInStepsPerMinute")
    return {
        "id": raw["activityId"],
        "source": "garmin",
        "name": raw.get("activityName"),
        "type": type_,
        "sport_type": sport_type,
        "start_date": _parse_dt(raw.get("startTimeGMT")),
        "start_date_local": _parse_dt(raw.get("startTimeLocal")),
        "timezone": None,
        "distance_m": raw.get("distance"),
        "moving_time_s": round(raw.get("movingDuration") or raw.get("duration") or 0),
        "elapsed_time_s": round(raw.get("elapsedDuration") or raw.get("duration") or 0),
        "total_elevation_gain": raw.get("elevationGain"),
        "average_speed": raw.get("averageSpeed"),
        "max_speed": raw.get("maxSpeed"),
        "average_heartrate": raw.get("averageHR"),
        "max_heartrate": raw.get("maxHR"),
        # Strava counts running cadence per leg (~85), Garmin in steps/min (~170)
        "average_cadence": cadence / 2 if cadence else raw.get("averageBikingCadenceInRevPerMinute"),
        "suffer_score": None,
        "workout_type": WORKOUT_TYPE_RACE if event_key == "race" else None,
        "start_lat": raw.get("startLatitude"),
        "start_lng": raw.get("startLongitude"),
        "gear_id": None,
        "raw_json": json.dumps(raw),
    }


def hr_zones(payload: list[dict]) -> list[dict] | None:
    """Garmin zones (zone1..zone5 floors per sport) -> Strava format
    [{"min": 0, "max": z2}, ..., {"min": z5, "max": -1}]. Running zones first."""
    if not payload:
        return None
    by_sport = {(z.get("sport") or "DEFAULT").upper(): z for z in payload}
    cfg = by_sport.get("RUNNING") or by_sport.get("DEFAULT") or payload[0]
    floors = [cfg.get(f"zone{i}Floor") for i in range(1, 6)]
    if any(f is None for f in floors):
        return None
    return [{"min": lo, "max": hi} for lo, hi in zip([0, *floors[1:]], [*floors[1:], -1], strict=True)]


def wellness_rows(summaries: list[dict], sleeps: list[dict], hrvs: list[dict]) -> list[dict]:
    """Merge Garmin daily summaries, nights and HRV into one entry per date (DailyWellness
    format). Garmin `calendarDate` = wake-up day for sleep and HRV."""
    rows: dict[str, dict] = {}

    def row(day: str) -> dict:
        return rows.setdefault(day, {"date": date.fromisoformat(day), "source": "garmin"})

    for s in summaries:
        r = row(s["calendarDate"])
        r["resting_hr"] = (s.get("heartRate") or {}).get("restingValue")
        bb = s.get("bodyBattery") or {}
        r["body_battery_max"] = bb.get("maxValue")
        r["body_battery_min"] = bb.get("minValue")
        stress = (s.get("stress") or {}).get("avgLevel")
        r["stress_avg"] = stress if stress is not None and stress >= 0 else None  # -1 = not measured
        movement = s.get("movement") or {}
        steps = movement.get("steps") or {}
        r["steps"] = steps.get("value")
        r["steps_goal"] = steps.get("goal")
        r["floors_ascended"] = (movement.get("floorsAscended") or {}).get("value")
        r["active_kcal"] = (s.get("calories") or {}).get("burnedActive")
        intensity = s.get("intensityMinutes") or {}
        r["intensity_moderate_min"] = intensity.get("moderate")
        r["intensity_vigorous_min"] = intensity.get("vigorous")
    for s in sleeps:
        if not s.get("sleepTimeSeconds"):
            continue
        r = row(s["calendarDate"])
        r["sleep_s"] = s.get("sleepTimeSeconds")
        r["deep_sleep_s"] = s.get("deepSleepSeconds")
        r["rem_sleep_s"] = s.get("remSleepSeconds")
        r["light_sleep_s"] = s.get("lightSleepSeconds")
        r["awake_sleep_s"] = s.get("awakeSleepSeconds")
        r["sleep_respiration"] = s.get("averageRespirationValue")
        r["sleep_score"] = ((s.get("sleepScores") or {}).get("overall") or {}).get("value")
    for h in hrvs:
        r = row(h["calendarDate"])
        baseline = h.get("baseline") or {}
        r["hrv_last_night"] = h.get("lastNightAvg")
        r["hrv_weekly_avg"] = h.get("weeklyAvg")
        r["hrv_balanced_low"] = baseline.get("balancedLow")
        r["hrv_balanced_upper"] = baseline.get("balancedUpper")
        r["hrv_status"] = h.get("status")
    return list(rows.values())
