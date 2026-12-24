"""Generate a synthetic demo database (fictional runner) for screenshots and tests.

No personal data: every value is drawn from a seeded random generator. Dates are relative
to today, so the demo always looks current (last activity yesterday, a race ahead).

    python scripts/make_demo_db.py                  # -> private/demo/trainingapp.db
    python scripts/make_demo_db.py --out some/dir --weeks 80 --seed 7

Run the app on it (the folder also holds the caches written by the app):

    OPENSTRIDE_DATA_DIR=private/demo python run.py          # bash
    $env:OPENSTRIDE_DATA_DIR = "private/demo"; python run.py   # PowerShell
"""

import argparse
import itertools
import json
import math
import os
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# The data folder must be set before importing the app (app.config reads it at import)
_parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
_parser.add_argument("--out", type=Path, default=ROOT / "private" / "demo", help="data folder (default private/demo)")
_parser.add_argument("--weeks", type=int, default=72, help="weeks of history (default 72)")
_parser.add_argument("--seed", type=int, default=42)
ARGS = _parser.parse_args()
ARGS.out.mkdir(parents=True, exist_ok=True)
os.environ["OPENSTRIDE_DATA_DIR"] = str(ARGS.out)

from app.db import models  # noqa: E402
from app.db.database import SessionLocal, engine, init_db  # noqa: E402

# Fictional runner
MAS_KMH = 17.0  # MAS
REST_HR, MAX_HR = 48, 188
ROUTES_FILE = Path(__file__).with_name("demo_routes.json")
TRAIL_FILE = Path(__file__).with_name("demo_trail.json")  # loop around Mont Blanc (fetch_demo_routes.py --trail)
ID_BASE = 9_000_000_000
LONG_STREAM_KM = 12  # streams (HR drift, decoupling) kept for runs of at least this distance


def encode_polyline(points: list[tuple[float, float]]) -> str:
    """Google encoded polyline (precision 5), the format of `summary_polyline`."""
    out, prev = [], (0, 0)
    for lat, lng in points:
        cur = (round(lat * 1e5), round(lng * 1e5))
        for d in (cur[0] - prev[0], cur[1] - prev[1]):
            v = ~(d << 1) if d < 0 else d << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev = cur
    return "".join(out)


# Ten usual runs inside Paris: (name, closed loop?, waypoints lat/lon). Waypoints follow quays,
# parks and canals roughly; they only need to draw believable paths on the map.
def _dist_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((b[0] - a[0]) * 111.0, (b[1] - a[1]) * 111.0 * math.cos(math.radians(a[0])))


def _densify(pts: list[tuple[float, float]], step_km: float = 0.03) -> list[tuple[float, float]]:
    out = []
    for a, b in itertools.pairwise(pts):
        n = max(1, round(_dist_km(a, b) / step_km))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n)]
    return out + [pts[-1]]


def make_routes(rng: random.Random) -> list[dict]:
    """The runner's usual routes in Paris (street-snapped, scripts/demo_routes.json), reused by
    the runs: the heat map then shows frequently used paths. `len` is the loop / one-way km."""
    routes = []
    for r in json.loads(ROUTES_FILE.read_text(encoding="utf-8")):
        path = _densify([tuple(p) for p in r["path"]])
        routes.append({"name": r["name"], "closed": r["closed"], "path": path, "len": 0.03 * (len(path) - 1)})
    return routes


def route_track(rng: random.Random, km: float, route: dict) -> list[tuple[float, float]]:
    """Follow the route for `km` kilometres: part of a loop (a few usual start points, either
    direction) or out and back on an open path, with a small GPS-like noise."""
    path, closed = route["path"], route["closed"]
    steps = max(2, round(km / 0.03))
    if closed:
        n = len(path) - 1
        start = n * rng.choice([0, 1, 2]) // 3
        step = rng.choice([1, 1, -1])
        seq = [path[(start + step * i) % n] for i in range(steps + 1)]
    else:
        cycle = path + path[-2:0:-1]
        seq = [cycle[i % len(cycle)] for i in range(steps + 1)]
    stride = max(1, len(seq) // 150)
    return [(la + rng.gauss(0, 0.00003), lo + rng.gauss(0, 0.00003)) for la, lo in seq[::stride]]


def pick_route(rng: random.Random, routes: list[dict], km: float) -> dict:
    """Usual routes (the first four) most of the time; runs avoid routes much shorter than
    their distance (no ten laps of a small park)."""
    pool = [r for r in routes if r["len"] >= 0.6 * km] or routes
    favourites = [r for r in routes[:4] if r in pool]
    return rng.choice(favourites) if favourites and rng.random() < 0.6 else rng.choice(pool)


def weekly_plan(week: int, total: int, rng: random.Random) -> list[dict]:
    """Sessions of a training week (index from the oldest week): easy runs, one quality
    session, a long run. Volume builds over the history, with a recovery week every 4th."""
    progress = week / max(total - 1, 1)
    base = 32 + 26 * progress  # km / week
    if week % 4 == 3:
        base *= 0.8
    if week in (total // 3, total // 3 + 1):  # a small break (cold)
        base *= 0.35
    base *= rng.uniform(0.94, 1.06)
    long_km = min(0.30 * base, 24)
    quality_km = 0.2 * base
    easy_km = max((base - long_km - quality_km) / 2, 4)
    kind = ["interval", "threshold", "tempo"][week % 3]
    return [
        {"dow": 1, "kind": "easy", "km": easy_km * rng.uniform(0.9, 1.1)},
        {"dow": 3, "kind": kind, "km": quality_km * rng.uniform(0.95, 1.05)},
        {"dow": 5, "kind": "easy", "km": easy_km * rng.uniform(0.9, 1.1)},
        {"dow": 6, "kind": "long", "km": long_km * rng.uniform(0.95, 1.05)},
    ]


# (share of MAS, name) per session kind
PACE_SHARE = {"easy": 0.62, "long": 0.66, "tempo": 0.78, "threshold": 0.84, "interval": 0.72, "race": 0.90}
NAMES = {"easy": "Easy run", "long": "Long run", "tempo": "Tempo run", "threshold": "Threshold",
         "interval": "Intervals", "race": "Half marathon"}
HR_SHARE = {"easy": 0.58, "long": 0.62, "tempo": 0.76, "threshold": 0.80, "interval": 0.70, "race": 0.90}


def make_run(rng: random.Random, run_id: int, day: date, spec: dict, fitness: float, route: dict) -> tuple[models.Activity, dict]:
    kind, km = spec["kind"], spec["km"]
    speed = MAS_KMH * fitness * PACE_SHARE[kind] * rng.uniform(0.97, 1.03) / 3.6  # m/s
    if kind in ("interval", "threshold"):  # warm-up / cool-down at easy pace dilute the average
        speed *= 0.9
    dist = km * 1000
    moving = dist / speed
    start = datetime.combine(day, time(rng.choice([7, 7, 12, 18]), rng.randint(0, 59)))
    hr = REST_HR + (MAX_HR - REST_HR) * HR_SHARE[kind] * rng.uniform(0.97, 1.03)
    gain = dist / 1000 * rng.uniform(4, 14)
    zones = {"easy": (0.15, 0.7, 0.13, 0.02, 0.0), "long": (0.1, 0.62, 0.22, 0.06, 0.0),
             "tempo": (0.1, 0.3, 0.45, 0.15, 0.0), "threshold": (0.08, 0.25, 0.3, 0.37, 0.0),
             "interval": (0.1, 0.3, 0.2, 0.25, 0.15), "race": (0.0, 0.05, 0.25, 0.6, 0.1)}[kind]
    raw = {"activityType": {"typeKey": "running"}, "eventType": {"typeKey": "race" if kind == "race" else "training"},
           "elevationLoss": gain * rng.uniform(0.9, 1.1), "avgGradeAdjustedSpeed": speed * 1.01,
           **{f"hrTimeInZone_{i + 1}": round(moving * z, 1) for i, z in enumerate(zones)}}
    if kind in ("interval", "threshold"):
        reps = rng.choice([6, 8, 10]) if kind == "interval" else rng.choice([3, 4, 5])
        raw["splitSummaries"] = [{"splitType": "INTERVAL_ACTIVE", "noOfSplits": reps}]
        raw["lapCount"], raw["minActivityLapDuration"] = reps * 2 + 2, 45 if kind == "interval" else 300
    points = route_track(rng, km, route)
    month_temp = 11 + 9 * math.sin((day.timetuple().tm_yday - 100) / 365 * 2 * math.pi)
    act = models.Activity(
        id=run_id, source="garmin", name=NAMES[kind], type="Run", sport_type="Run",
        start_date=start - timedelta(hours=1), start_date_local=start, timezone="Europe/Paris",
        distance_m=round(dist), moving_time_s=round(moving), elapsed_time_s=round(moving * 1.02),
        total_elevation_gain=round(gain), average_speed=speed, max_speed=speed * 1.25,
        average_heartrate=round(hr), max_heartrate=round(min(MAX_HR, hr * 1.12)),
        average_cadence=round(rng.uniform(84, 90), 1), workout_type=1 if kind == "race" else None,
        start_lat=points[0][0], start_lng=points[0][1], summary_polyline=encode_polyline(points),
        raw_json=json.dumps(raw), synced_at=datetime.now(timezone.utc),
        weather_temp_c=round(month_temp + rng.uniform(-3, 3), 1), weather_precip_mm=round(max(rng.gauss(0, 0.4), 0), 1),
        weather_wind_kmh=round(rng.uniform(3, 20), 1), weather_code=rng.choice([0, 1, 2, 3, 61]),
        weather_fetched_at=datetime.now(),
    )
    return act, {"speed": speed, "hr": hr, "moving": moving, "dist": dist, "kind": kind}


def make_trail_race(act_id: int, day: date) -> models.Activity | None:
    """Mountain race of the runner (UTMB loop, 3D map screenshot): one long trail run, early in the
    history so that the current load figures are not affected. Own fixed values, no draw from the
    shared generator (the rest of the demo stays the same)."""
    if not TRAIL_FILE.exists():
        return None
    trail = json.loads(TRAIL_FILE.read_text(encoding="utf-8"))
    points = [tuple(p) for p in trail["path"]]
    moving = 36 * 3600 + 25 * 60
    start = datetime.combine(day, time(18, 0))
    raw = {"activityType": {"typeKey": "trail_running"}, "eventType": {"typeKey": "race"}, "elevationLoss": 9950}
    return models.Activity(
        id=act_id, source="garmin", name=trail["name"], type="Run", sport_type="TrailRun",
        start_date=start - timedelta(hours=2), start_date_local=start, timezone="Europe/Paris",
        distance_m=round(trail["km"] * 1000), moving_time_s=moving, elapsed_time_s=round(moving * 1.08),
        total_elevation_gain=9950, average_speed=trail["km"] * 1000 / moving, max_speed=4.2,
        average_heartrate=128, max_heartrate=171, average_cadence=78.0, workout_type=1,
        start_lat=points[0][0], start_lng=points[0][1], summary_polyline=encode_polyline(points),
        raw_json=json.dumps(raw), synced_at=datetime.now(timezone.utc), weather_temp_c=14.0, weather_precip_mm=0.0,
        weather_wind_kmh=9.0, weather_code=1, weather_fetched_at=datetime.now(),
    )


def _lap(start: float, seconds: float, metres: float, hr: float, intensity: str, trigger: str) -> dict:
    return {"start_s": round(start), "duration_s": round(seconds, 1), "distance_m": round(metres, 1),
            "speed_ms": round(metres / seconds, 3), "avg_hr": round(hr), "max_hr": round(hr * 1.04),
            "intensity": intensity, "trigger": trigger}


def laps_from_blocks(rng: random.Random, blocks: list[dict]) -> list[dict]:
    """Watch laps of a planned workout run by the demo runner: warm-up / cool-down at easy pace, each rep
    near the middle of its target range (slightly faster at first, fading on the last ones), jogged
    recoveries. Same lap format as the Garmin file reader (app/fitness/laps.py)."""
    laps, t = [], 0.0

    def add(seconds, metres, hr, intensity, trigger):
        nonlocal t
        laps.append(_lap(t, seconds, metres, hr, intensity, trigger))
        t += seconds

    for b in blocks:
        mid = (b["pace_fast_s"] + b["pace_slow_s"]) / 2 if b.get("pace_fast_s") else 330
        if b.get("label") in ("Warm-up", "Cool-down") or b.get("intensity") in ("easy", "easy_low", "aerobic"):
            s = b.get("duration_s") or (b.get("distance_m", 2000) / 1000 * mid)
            add(s, s / (mid * rng.uniform(1.0, 1.04)) * 1000, 128 + rng.uniform(-3, 3),
                "warmup" if b.get("label") == "Warm-up" else "cooldown" if b.get("label") == "Cool-down" else "active", "time")
            continue
        sets, reps = b.get("sets") or 1, b.get("reps") or 1
        for k in range(sets):
            for r in range(reps):
                fade = (r / max(reps - 1, 1) - 0.4) * 0.025  # first reps a bit fast, last ones fading
                pace = mid * (1 + fade + rng.gauss(0, 0.008))
                if b.get("distance_m"):
                    add(b["distance_m"] / 1000 * pace, b["distance_m"], 160 + 6 * r / reps + rng.uniform(-2, 2), "active", "distance")
                else:
                    add(b["duration_s"], b["duration_s"] / pace * 1000, 160 + 6 * r / reps + rng.uniform(-2, 2), "active", "time")
                if r < reps - 1 and (b.get("recovery_s") or b.get("recovery_m")):
                    s = b.get("recovery_s") or b["recovery_m"] / 1000 * 400
                    add(s, s / 400 * 1000 if b.get("recovery_s") else b["recovery_m"], 138 + rng.uniform(-3, 3), "rest", "time")
            if k < sets - 1 and b.get("set_recovery_s"):
                add(b["set_recovery_s"], b["set_recovery_s"] / 410 * 1000, 132, "rest", "time")
    return laps


def quality_raw(laps: list[dict], moving: float) -> dict:
    """Garmin summary of a workout with reps: interval splits and time in zones, as the watch writes
    them (the detected workout type then reads "intervals", not "easy run")."""
    active = [x for x in laps if x["intensity"] == "active"]
    hard = sum(x["duration_s"] for x in active)
    zones = (0.12 * moving, (moving - hard) * 0.7, (moving - hard) * 0.18, hard * 0.45, hard * 0.55)
    return {"activityType": {"typeKey": "running"}, "eventType": {"typeKey": "training"}, "lapCount": len(laps),
            "minActivityLapDuration": min(x["duration_s"] for x in laps),
            "splitSummaries": [{"splitType": "INTERVAL_ACTIVE", "noOfSplits": len(active)}],
            **{f"hrTimeInZone_{i + 1}": round(z, 1) for i, z in enumerate(zones)}}


def add_done_quality(db, rng: random.Random, plan_row, today: date) -> int:
    """Past quality workouts of the demo plan run with watch laps (Plan review: planned vs done chart).
    The demo runs of those days are replaced by the workout as planned."""
    payload = json.loads(plan_row.payload_json)
    done = 0
    for week in payload["plan"]["weeks"]:
        for day in week["days"]:
            d = date.fromisoformat(day["date"])
            q = next((s for s in day.get("sessions") or [] if s.get("kind") == "Q" and s.get("fit")), None)
            if d >= today or q is None:
                continue
            for a in db.query(models.Activity).filter(models.Activity.type == "Run"):
                if a.start_date_local.date() == d:
                    db.delete(a)
            laps = laps_from_blocks(rng, q["fit"])
            dist, moving = sum(x["distance_m"] for x in laps), sum(x["duration_s"] for x in laps)
            hr = sum(x["avg_hr"] * x["duration_s"] for x in laps) / moving
            act_id = ID_BASE + 900_000 + done
            start = datetime.combine(d, time(18, 30))
            db.add(models.Activity(
                id=act_id, source="garmin", name="Intervals", type="Run", sport_type="Run",
                start_date=start - timedelta(hours=1), start_date_local=start, timezone="Europe/Paris",
                distance_m=round(dist), moving_time_s=round(moving), elapsed_time_s=round(moving * 1.01),
                total_elevation_gain=round(dist / 1000 * 5), average_speed=dist / moving, max_speed=dist / moving * 1.4,
                average_heartrate=round(hr), max_heartrate=round(max(x["max_hr"] for x in laps)), average_cadence=88.0,
                raw_json=json.dumps(quality_raw(laps, moving)), synced_at=datetime.now(timezone.utc)))
            db.add(models.ActivityLaps(activity_id=act_id, laps_json=json.dumps(laps), fetched_at=datetime.now()))
            done += 1
    return done


# Paris-like terrain profile of the runner: weekdays on flat ground, stairs and a treadmill, weekends on nature trails
TERRAIN = {"days": {**{str(d): ["flat", "stairs", "treadmill"] for d in range(5)}, "5": ["nature"], "6": ["nature"]},
           "stairs_height_m": 36, "treadmill": {"incline_max_pct": 15, "decline_max_pct": 0}, "road_hills": False,
           "weekend_gain_m": [400, 700]}


def trailify_long_runs(db, rng: random.Random, weeks: int = 14) -> int:
    """Every other long run of the last weeks becomes a trail run with D+ / D- (weekend outings on nature
    trails: done workouts with vertical for the trail plan). Distances and times are kept, so the load figures
    stay as they were; own random generator, the rest of the demo is unchanged."""
    since = datetime.combine(date.today() - timedelta(weeks=weeks), time(0, 0))
    runs = (db.query(models.Activity).filter(models.Activity.name == "Long run", models.Activity.start_date_local >= since)
            .order_by(models.Activity.start_date_local).all())
    for act in runs[::2]:
        gain = round(act.distance_m / 1000 * rng.uniform(28, 42))
        raw = json.loads(act.raw_json)
        raw["activityType"] = {"typeKey": "trail_running"}
        raw["elevationLoss"] = round(gain * rng.uniform(0.95, 1.05))
        act.name, act.sport_type, act.total_elevation_gain, act.raw_json = "Trail long run", "TrailRun", gain, json.dumps(raw)
    return len(runs[::2])


def make_stream(rng: random.Random, run_id: int, info: dict) -> models.ActivityStream:
    """Second-by-second-like stream (every 10 s) with a slow cardiac drift."""
    step = 10
    n = int(info["moving"] // step)
    times, hrs, dists = [], [], []
    for i in range(n + 1):
        frac = i / max(n, 1)
        warm = min(1.0, 0.85 + 0.15 * min(i * step / 600, 1))
        hrs.append(round(info["hr"] * warm * (1 + 0.05 * frac) + rng.gauss(0, 1.2)))
        times.append(i * step)
        dists.append(round(info["speed"] * i * step * (1 + 0.1 * math.sin(i / 25) * 0.05), 1))
    return models.ActivityStream(activity_id=run_id, time_json=json.dumps(times), heartrate_json=json.dumps(hrs),
                                 distance_json=json.dumps(dists), fetched_at=datetime.now())


def make_cross(rng: random.Random, act_id: int, day: date, kind: str) -> models.Activity:
    """Cross-training session outside running: bike ride, hike or strength-like workout."""
    kinds = {  # kind -> (type, name, speed m/s, minutes range, elevation range, Garmin type key, HR range)
        "bike": ("Ride", "Endurance ride", 7.5, (60, 150), (150, 700), "cycling", (118, 138)),
        "hike": ("Hike", "Mountain hike", 1.5, (90, 200), (350, 900), "hiking", (108, 128)),
        "core": ("Workout", "Core workout", 0.0, (30, 50), (0, 0), "indoor_cardio", (100, 120)),
    }
    type_, name, speed, (lo, hi), (e_lo, e_hi), type_key, (h_lo, h_hi) = kinds[kind]
    sport = type_
    minutes = rng.randint(lo, hi)
    start = datetime.combine(day, time(9 if kind == "hike" else 18, rng.randint(0, 59)))
    raw = {"activityType": {"typeKey": type_key}}
    return models.Activity(
        id=act_id, source="garmin", name=name, type=type_, sport_type=sport,
        start_date=start - timedelta(hours=1), start_date_local=start, timezone="Europe/Paris",
        distance_m=round(speed * minutes * 60), moving_time_s=minutes * 60, elapsed_time_s=minutes * 60,
        total_elevation_gain=round(rng.uniform(e_lo, e_hi)) if e_hi else 0, average_speed=speed, max_speed=speed * 1.4,
        average_heartrate=round(rng.uniform(h_lo, h_hi)), max_heartrate=round(rng.uniform(h_hi + 15, h_hi + 35)),
        raw_json=json.dumps(raw), synced_at=datetime.now(timezone.utc),
    )


def make_wellness(rng: random.Random, day: date, load_km: float, fatigue: float) -> models.DailyWellness:
    """Health values of one day; `fatigue` (0-1) lowers HRV and sleep, raises resting HR."""
    hrv = round(rng.gauss(68 - 14 * fatigue, 5))
    sleep_h = max(5.0, rng.gauss(7.4 - 0.9 * fatigue, 0.5))
    sleep_s = round(sleep_h * 3600)
    deep, rem = round(sleep_s * rng.uniform(0.14, 0.2)), round(sleep_s * rng.uniform(0.2, 0.26))
    awake = round(sleep_s * rng.uniform(0.03, 0.07))
    status = "BALANCED" if fatigue < 0.55 else "UNBALANCED"
    return models.DailyWellness(
        date=day, source="garmin", resting_hr=round(rng.gauss(REST_HR + 4 * fatigue, 1.2)),
        hrv_last_night=hrv, hrv_weekly_avg=round(68 - 12 * fatigue), hrv_balanced_low=58, hrv_balanced_upper=78, hrv_status=status,
        sleep_s=sleep_s, deep_sleep_s=deep, rem_sleep_s=rem, light_sleep_s=sleep_s - deep - rem - awake, awake_sleep_s=awake,
        sleep_score=round(min(98, max(40, rng.gauss(82 - 18 * fatigue, 5)))), sleep_respiration=round(rng.uniform(13, 16), 1),
        body_battery_max=round(min(100, max(35, rng.gauss(85 - 30 * fatigue, 6)))),
        body_battery_min=round(rng.uniform(8, 25)), stress_avg=round(rng.gauss(28 + 14 * fatigue, 4)),
        steps=round(rng.gauss(9000 + 90 * load_km, 1500)), steps_goal=10000, floors_ascended=round(rng.uniform(5, 25)),
        active_kcal=round(rng.gauss(500 + 14 * load_km, 80)), intensity_moderate_min=round(rng.uniform(10, 50)),
        intensity_vigorous_min=round(rng.uniform(0, 40)), fetched_at=datetime.now(),
    )


def main() -> None:
    db_path = ARGS.out / "trainingapp.db"
    if db_path.exists():
        engine.dispose()
        db_path.unlink()
    init_db()
    rng = random.Random(ARGS.seed)
    routes = make_routes(rng)
    today = date.today()
    last_monday = today - timedelta(days=today.weekday())
    first_monday = last_monday - timedelta(weeks=ARGS.weeks - 1)
    race_week = ARGS.weeks - 14  # past half marathon, about 3 months ago
    n_runs = 0
    with SessionLocal() as db:
        for week in range(ARGS.weeks):
            monday = first_monday + timedelta(weeks=week)
            fitness = 0.9 + 0.12 * week / ARGS.weeks  # level improving over the history
            sessions = weekly_plan(week, ARGS.weeks, rng)
            if week == race_week:
                sessions = [*sessions[:2], {"dow": 6, "kind": "race", "km": 21.0975}]
            elif week == race_week - 1:
                sessions = [{"dow": 1, "kind": "easy", "km": 8}, {"dow": 3, "kind": "interval", "km": 9}]
            week_km = 0.0
            for spec in sessions:
                day = monday + timedelta(days=spec["dow"])
                if day >= today:
                    continue
                n_runs += 1
                run_id = ID_BASE + n_runs
                act, info = make_run(rng, run_id, day, spec, fitness, pick_route(rng, routes, spec["km"]))
                db.add(act)
                week_km += spec["km"]
                if spec["km"] >= LONG_STREAM_KM:
                    db.add(make_stream(rng, run_id, info))
            # cross-training: a ride (Wednesday) two weeks out of three, a hike (Friday) every third week, core work (Monday) every fifth
            for dow, kind, due in ((2, "bike", week % 3 != 0), (4, "hike", week % 3 == 2), (0, "core", week % 5 == 0)):
                if due and monday + timedelta(days=dow) < today:
                    n_runs += 1
                    db.add(make_cross(rng, ID_BASE + n_runs, monday + timedelta(days=dow), kind))
            for d in range(7):
                day = monday + timedelta(days=d)
                if day < today:
                    fatigue = min(1.0, max(0.0, (week_km - 30) / 45 + rng.uniform(-0.15, 0.15)))
                    db.add(make_wellness(rng, day, week_km / 7, fatigue))
        trail = make_trail_race(ID_BASE + n_runs + 1, first_monday + timedelta(weeks=4, days=4))
        if trail is not None:
            n_runs += 1
            db.add(trail)
        db.add(models.AthleteZones(id=1, source="garmin", fetched_at=datetime.now(), heart_rate_zones_json=json.dumps(
            [{"min": 0, "max": 124}, {"min": 124, "max": 143}, {"min": 143, "max": 156}, {"min": 156, "max": 170},
             {"min": 170, "max": -1}])))
        # Season: half marathon (A, saved plan), road 10 km (B) and, further on, the trail A race (category M)
        db.add(models.RaceEvent(name="Demo Half Marathon", event_date=today + timedelta(weeks=14), distance_km=21.0975,
                                target="sub 1h30", kind="road", priority="A", target_kind="time", target_s=5400, status="planned"))
        db.add(models.RaceEvent(name="Demo 10 km", event_date=today + timedelta(weeks=27), distance_km=10.0, target="sub 40",
                                kind="road", priority="B", target_kind="time", target_s=2400, status="planned"))
        db.add(models.RaceEvent(name="Demo Trail 55K", event_date=today + timedelta(weeks=32), distance_km=55.0, target=None,
                                kind="trail", priority="A", elevation_gain_m=2800, elevation_loss_m=2800, target_kind="finish",
                                cutoff_h=11.0, status="planned"))
        db.commit()
        print(f"{trailify_long_runs(db, random.Random(ARGS.seed + 2))} long runs on trails with D+")
        db.commit()
        # a saved plan towards the half marathon: the Plan tab then opens on a plan, not on the creation form
        from app.plan import saved
        from app.terrain import store as terrain_store
        half = db.query(models.RaceEvent).filter(models.RaceEvent.name == "Demo Half Marathon").one()
        # started three weeks ago: its past quality workouts are done (laps), for the planned vs done review
        plan_start = last_monday - timedelta(weeks=3)
        if not saved.create_plan(db, "Demo Half Marathon", {"event_id": half.id, "runs_per_week": 4,
                                                            "start_date": plan_start.isoformat()}):
            print("warning: no saved plan created (reference level unavailable)")
        else:
            row = db.query(models.SavedPlan).filter(models.SavedPlan.name == "Demo Half Marathon").one()
            print(f"{add_done_quality(db, random.Random(ARGS.seed + 1), row, today)} quality workouts done with laps")
            db.commit()
        # terrain profile (Paris-like) and a second saved plan, towards the trail race (vertical, coverage, safety, estimate)
        terrain_store.save(db, {**TERRAIN, "trips": [{"start": (today + timedelta(weeks=20, days=5 - today.weekday())).isoformat(),
                                                      "days": 2, "place": "Alps", "gain_m": 3000}]})
        trail = db.query(models.RaceEvent).filter(models.RaceEvent.name == "Demo Trail 55K").one()
        if not saved.create_plan(db, "Demo Trail 55K", {"event_id": trail.id, "runs_per_week": 5}):
            print("warning: no saved trail plan created")
        # "Already tried" rows (no HR stream) for the other activities: the app then never goes to
        # the source API to download streams, which made the Coach / Load tabs slow offline.
        have = {r[0] for r in db.query(models.ActivityStream.activity_id)}
        db.add_all(models.ActivityStream(activity_id=a.id, fetched_at=datetime.now())
                   for a in db.query(models.Activity) if a.id not in have)
        db.commit()
    print(f"Demo database written: {db_path}")
    print(f"Run the app on it: OPENSTRIDE_DATA_DIR={ARGS.out} ATHLETE_NAME=\"Demo Runner\" python run.py")


if __name__ == "__main__":
    main()
