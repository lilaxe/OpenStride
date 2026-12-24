"""Invariants of generated trail plans over random parameters (2.0.0, V2-3.9; pure module: no argv, no printing).

Trail races XS-XXL within 170 km / 10,000 m, in nature terrain or with a random terrain profile (V2-4.8: means per
weekday, road hills refused or not, local climb, treadmill, weekend outings, mountain trips). Used by
`tests/plan/test_trail_crosscheck.py` and `cross.py --trail`. Each violation is a `(kind, message)` pair; tolerances
are documented where they are applied.
"""

from datetime import date, timedelta
from itertools import pairwise

from app.plan import load_channels as lc
from app.plan import terrain as pt
from app.plan.generator import build_plan
from app.plan.trail_goals import TRAIL_GOALS, category_of
from app.plan.trail_long import LONG_WEEK_SHARE
from app.terrain.profile import MEANS, clean
from invariants import session_km_problems  # same folder, on the path of its callers

TODAY = date(2026, 11, 30)
RUN_KINDS = {"E", "Q", "L", "T", "R"}
# (km, D+) per category, inside the planned range (170 km / 10,000 m)
RACES = {"XS": ((25, 600), (30, 900), (35, 500)), "S": ((42, 1500), (50, 1200), (40, 2000)),
         "M": ((55, 2800), (60, 2500), (70, 1500)), "L": ((70, 4700), (80, 4000), (100, 2200)),
         "XL": ((110, 6000), (120, 5000), (140, 3000)), "XXL": ((160, 9500), (170, 10000), (150, 7000))}
PACE_S_PER_KM = (150, 1000)  # power hike ~12 min/km, slow downhill stairs ~15 min/km
GAIN_RAMP = 1.15  # load-channel rule (app.plan.load_channels.RAMP)
LADDER_STEP = 1.2  # Koop step (app.plan.trail_long.LADDER)
STEP_TOLERANCE_H = 0.05  # rounding of the hours shown
EARLY_RACE_WEEKDAYS = (0, 1, 2)


def random_params(rng):
    category = rng.choice(list(RACES))
    km, gain = rng.choice(RACES[category])
    return {"category": category, "km": km, "gain": gain, "runs": rng.randint(3, 7),
            "weeks": rng.choice([8, 10, 12, 16, 20, 24, 30]), "start": rng.choice([20, 35, 50, 70, 90]),
            "level": rng.choice(["beginner", "intermediate", "advanced"]), "vdot": rng.choice([38, 44, 50, 56]),
            "lr": rng.choice([None, 12, 20, 28]), "prior": rng.choice([None, None, 40, 70]),
            "start_off": rng.choice([0, 0, 3]), "rd": rng.randint(0, 6), "terrain": random_terrain(rng)}


def random_terrain(rng):
    """None (nature every day) or a random terrain profile; trips as (weeks before the race, days, D+)."""
    if rng.random() < 0.3:
        return None
    days = {}
    for d in range(7):
        pool = ["nature", "road_hills"] if d >= 5 and rng.random() < 0.8 else list(MEANS)
        days[str(d)] = sorted(rng.sample(pool, rng.randint(1, min(3, len(pool)))))
    return {"days": days, "road_hills": rng.random() < 0.5,
            "longest_climb": rng.choice([None, {"duration_s": 60, "grade_pct": 12}, {"duration_s": 200, "grade_pct": 30},
                                         {"duration_s": 900, "grade_pct": 8}]),
            "stairs_height_m": rng.choice([None, 20, 36]),
            "treadmill": rng.choice([None, {"incline_max_pct": 15, "decline_max_pct": 0}]),
            "weekend_gain_m": rng.choice([None, [300, 600], [800, 1500]]),
            "trips": [[rng.randint(1, 16), rng.randint(1, 3), rng.choice([800, 2000, 4000])]
                      for _ in range(rng.choice([0, 0, 1, 2]))]}


def terrain_of(P, race_date):
    """Validated terrain profile of P (trips dated before the race), or None."""
    t = P.get("terrain")
    if not t:
        return None
    trips = [{"start": (race_date - timedelta(weeks=w, days=1)).isoformat(), "days": n, "gain_m": g, "place": "Trip"}
             for w, n, g in t["trips"]]
    profile, errors = clean({**t, "trips": trips})
    assert not errors, errors
    return profile


def build(P):
    """Plan and race for the parameters P."""
    st = TODAY + timedelta(days=P["start_off"])
    race = {"id": 1, "name": "Trail", "event_date": (st + timedelta(weeks=P["weeks"], days=P["rd"])).isoformat(),
            "distance_km": P["km"], "elevation_gain_m": P["gain"], "elevation_loss_m": P["gain"], "kind": "trail",
            "target": None}
    goal = f"trail-{category_of(P['km'], P['gain']).lower()}"
    profile = terrain_of(P, date.fromisoformat(race["event_date"]))
    plan = build_plan(today=st, race=race, goal=goal, level=P["level"], runs_per_week=P["runs"], start_km=P["start"],
                      vdot=P["vdot"], prior_km=P["prior"], capacity_km=P["prior"], longest_recent_run_km=P["lr"],
                      terrain_profile=profile)
    return plan, race


def _sessions(week):
    return [(d["date"], s) for d in week["days"] for s in d["sessions"]]


def _descent_problems(w, i, runs, race_date, cutoff_days):
    """Descent work too close to the race."""
    v = []
    left = (race_date - date.fromisoformat(w["monday"])).days
    if (w.get("vertical") or {}).get("big_descent") and left < cutoff_days:
        v.append(("descent_in_cutoff", f"w{i + 1} big descent {left} d before the race"))
    for dt, s in runs:
        if s.get("structure") == "downhill-reps" and (race_date - date.fromisoformat(dt)).days < cutoff_days:
            v.append(("descent_in_cutoff", f"{dt} downhill reps"))
    return v


def _week_problems(P, w, i, runs, race_date):
    """Number of runs, hours and D+ of a week before the race week."""
    v = []
    if w.get("race_week"):
        return v
    n_runs = len({dt for dt, _ in runs})
    # Tolerance: the second day of a back-to-back weekend may take a rest day (one run more that week)
    b2b = any(s.get("b2b") for _, s in runs)
    # Tolerance: a race on Monday-Wednesday shifts the dated taper sessions (known limitation)
    early_taper = w["phase"] == "taper" and race_date.weekday() in EARLY_RACE_WEEKDAYS
    # Tolerance: the days of a shock weekend (mountain trip) are runs added by design
    trip_days = sum(1 for _, s in runs if s.get("trip"))
    if n_runs > P["runs"] + int(b2b) + trip_days and not early_taper:
        v.append(("too_many_runs", f"w{i + 1} {n_runs}>{P['runs']}"))
    if w.get("planned_hours") is None:
        v.append(("no_hours", f"w{i + 1}"))
    if not w.get("vertical"):
        v.append(("no_vertical", f"w{i + 1}"))
    return v


def _long_effort_problems(trail, w, i, runs, load, best):
    """Longest effort: length, share of the week, step from the longest one so far; returns the problems and the new longest."""
    v = []
    b2b = any(s.get("b2b") for _, s in runs)
    hours = w.get("planned_hours") or 0
    for s in (s for _, s in runs if s["kind"] == "L" and not s.get("b2b") and s.get("trail_hours")):
        h = s["trail_hours"]
        if h > trail.longest_hours[1] + STEP_TOLERANCE_H:
            v.append(("long_effort_too_long", f"w{i + 1} {h} h > {trail.longest_hours[1]} h"))
        # Tolerance: weeks under 4 h are not checked (a short week holds little more than its long run)
        # Tolerance: a shock weekend (mountain trip) concentrates the week by design
        if hours >= 4 and not b2b and not s.get("trip") and w["phase"] != "taper" and h > LONG_WEEK_SHARE * hours + 0.25:
            v.append(("long_effort_share", f"w{i + 1} {h} h of {hours} h"))
        if load and best and h > best * LADDER_STEP + STEP_TOLERANCE_H:
            v.append(("long_effort_jump", f"w{i + 1} {best}->{h} h"))
        if load:
            best = max(best or 0, h)
    return v, best


def _plan_problems(trail, weeks, race):
    """Back-to-back weekends, taper and race day of the whole plan."""
    v = []
    b2b_weeks = [i for i, w in enumerate(weeks) if any(s.get("b2b") for _, s in _sessions(w) if s["kind"] in RUN_KINDS)]
    if len(b2b_weeks) > trail.back_to_back[1]:
        v.append(("b2b_count", f"{len(b2b_weeks)} > {trail.back_to_back[1]}"))
    v += [("b2b_outside_specific", f"w{i + 1} {weeks[i]['phase']}") for i in b2b_weeks if weeks[i]["phase"] != "specific"]
    tapers = [w["planned_hours"] for w in weeks if w["phase"] == "taper" and not w.get("race_week")
              and w.get("planned_hours")]
    # Tolerance: a race on Monday-Wednesday shifts the taper (known limitation, as in invariants.check)
    early = date.fromisoformat(race["event_date"]).weekday() in EARLY_RACE_WEEKDAYS
    if not early and any(b > a * 1.02 for a, b in pairwise(tapers)):
        v.append(("taper_not_decreasing", str(tapers)))
    if not any(dt == race["event_date"] and s["kind"] == "R" for w in weeks for dt, s in _sessions(w)):
        v.append(("no_race_on_date", race["event_date"]))
    return v


def check(P, plan, race):
    goal = plan["goal"]
    trail = TRAIL_GOALS[goal]
    rd = date.fromisoformat(race["event_date"])
    cutoff_days = lc.descent_cutoff_weeks(goal) * 7
    v = []
    prev_load = prev_gain = best_long = None
    for i, w in enumerate(plan["weeks"]):
        runs = [(dt, s) for dt, s in _sessions(w) if s["kind"] in RUN_KINDS]
        v += session_km_problems(runs, i, PACE_S_PER_KM, climbs=True)
        v += [("session_after_race", f"{dt} {s['kind']}") for dt, s in _sessions(w)
              if date.fromisoformat(dt) > rd and s["kind"] != "S"]
        v += _week_problems(P, w, i, runs, rd) + _descent_problems(w, i, runs, rd, cutoff_days)
        load = w["phase"] != "taper" and not w.get("recovery_week") and not w.get("race_week")
        tk, gain = w.get("target_km"), (w.get("vertical") or {}).get("gain_m")
        if load and tk:
            if prev_load and tk > prev_load * 1.2 and tk - prev_load > 5:
                v.append(("volume_jump", f"w{i + 1} {prev_load}->{tk}"))
            prev_load = tk
        if load and gain:
            if prev_gain and gain > prev_gain * GAIN_RAMP + 10:
                v.append(("gain_jump", f"w{i + 1} {prev_gain}->{gain}"))
            prev_gain = gain
        found, best_long = _long_effort_problems(trail, w, i, runs, load, best_long)
        v += found
    v += _plan_problems(trail, plan["weeks"], race)
    profile = terrain_of(P, rd)
    return v + check_terrain(plan, profile, rd) if profile else v


def _means_problems(profile, long_days, w, i, dt, s):
    """Means of a session against those of its day."""
    v = []
    means = pt.day_means(profile, dt)
    checked = [s, *(a for a in s.get("alternatives") or [] if a.get("kind") == "Q")] if s["kind"] == "Q" else []
    v += [("means_violation", f"w{i + 1} {dt} {x['id']} {sorted(means or [])}") for x in checked
          if not (pt.allows(x, means) and pt.fits_terrain(x, means, profile))]
    if not profile["road_hills"] and s.get("means") == "road_hills":
        v.append(("road_hills_used", f"w{i + 1} {dt} {s['id']}"))
    # Tolerance: the last weeks keep their dated long runs (D-14 / D-7) on their own day
    if (s["kind"] == "L" and not s.get("b2b") and not s.get("trip") and long_days and w["phase"] != "taper"
            and w["weeks_to_race"] > 2 and date.fromisoformat(dt).weekday() not in long_days):
        v.append(("long_off_terrain", f"w{i + 1} {dt}"))
    return v


def check_terrain(plan, profile, race_date):
    """Terrain invariants (V2-4.8): the means of each day allow its workouts and their alternatives; local climbs
    are respected; refused road hills are never a session's means; shock weekends stay out of the last 21 days; the
    long run sits on a trail day when the week template could place it there."""
    v = []
    long_days = [d for d in range(7) if any(m in profile["days"][str(d)] for m in pt.LONG_MEANS)]
    for i, w in enumerate(plan["weeks"]):
        for dt, s in _sessions(w):
            v += _means_problems(profile, long_days, w, i, dt, s)
        v += [("shock_too_close", f"w{i + 1} {t['start']}") for t in w.get("trips", [])
              if t["shock"] and (race_date - date.fromisoformat(t["start"])).days <= pt.SHOCK_LAST_DAYS]
    return v
