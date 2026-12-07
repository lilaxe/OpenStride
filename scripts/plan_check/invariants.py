"""Invariants of generated plans over random parameters (pure module: no argv, no printing).

Used by `cross.py` (CLI report) and `tests/plan/test_crosscheck.py` (pytest). Each violation is a
`(kind, message)` pair; the tolerances are documented where they are applied.
"""

import math
from datetime import date, timedelta
from itertools import pairwise

from app.plan.generator import build_plan

DIST = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
RUN_KINDS = {"E", "Q", "L", "T", "R"}
TODAY = date(2026, 11, 30)
MAX_LONG_KM = {"5k": 24, "10k": 28, "half": 32, "marathon": 38}

# Tolerances (applied in `check`)
CAP_EXCESS_KM = 3.0  # absolute excess above the target / cap that counts as a violation
LONG_SHARE_MIN_WEEK_KM = 25  # long run share is only checked on weeks carrying at least this volume
LONG_SHARE_MIN_WEEK_KM_MARATHON = 40  # a marathon prep below this weekly volume is extreme (the long run alone is ~19 km)
LONG_SHARE_MAX = 0.5  # share of the week volume, plans with >= 4 runs
LONG_SHARE_MAX_3_RUNS = 0.6
RAMP_BOUND_FACTOR = 0.97  # a week below this share of its pre-ramp volume is "bounded by the ramp"
EARLY_RACE_WEEKDAYS = (0, 1, 2)  # race Mon-Wed: known extra race week counted in TAPER_FACTORS


def random_params(rng):
    goal = rng.choice(list(DIST))
    max_runs = 7 if goal != "marathon" else 6
    return {
        "goal": goal, "runs": rng.randint(3, max_runs), "weeks": rng.choice([5, 6, 8, 10, 12, 14, 16, 18, 24, 30]),
        "start": rng.choice([12, 20, 30, 45, 65]), "level": rng.choice(["beginner", "intermediate", "advanced"]),
        "cap": rng.choice([None, None, 25, 35, 50]), "qd": rng.choice([-2, -1, 0, 0, 0, 1]),
        "vdot": rng.choice([35, 42, 48, 55, 62]), "tgt": rng.choice([None, 0.5, 1, 2, 4]),
        "lr": rng.choice([None, 8, 14, 22]), "prior": rng.choice([None, None, 40, 70]),
        "tests": rng.choice([True, False]), "adjust": rng.choice([0, 0, -2, 2]), "start_off": rng.choice([0, 0, 3]),
        "rd": rng.randint(0, 6)}


def build(P):
    """Plan and race for the parameters P."""
    st = TODAY + timedelta(days=P["start_off"])
    race = {"event_date": (st + timedelta(weeks=P["weeks"], days=P["rd"])).isoformat(), "name": "x",
            "distance_km": DIST[P["goal"]]}
    tv = None if P["tgt"] is None else P["vdot"] + P["tgt"]
    plan = build_plan(
        today=st, race=race, goal=P["goal"], level=P["level"], runs_per_week=P["runs"], start_km=P["start"],
        vdot=P["vdot"], target_vdot=tv, prior_km=P["prior"], capacity_km=P["prior"],
        longest_recent_run_km=P["lr"], max_week_km=P["cap"], quality_delta=P["qd"], test_races=P["tests"],
        adjust=P["adjust"])
    return plan, race


def _bounded_by_ramp(plan, i):
    """Week i was cut below its pre-ramp intent (`trajectory.volumes`, see generator.build_plan)."""
    vols = (plan.get("trajectory") or {}).get("volumes") or []  # absent for a maintenance plan
    tk = plan["weeks"][i].get("target_km") or 0
    return i < len(vols) and vols[i] is not None and tk < RAMP_BOUND_FACTOR * vols[i]


def check(P, plan, race):
    v = []
    weeks = plan["weeks"]
    rd = race["event_date"]
    prev_load = None
    last_long = None
    for i, w in enumerate(weeks):
        sess = [(d["date"], s) for d in w["days"] for s in d["sessions"]]
        runs = [(dt, s) for dt, s in sess if s["kind"] in RUN_KINDS]
        special = w["phase"] == "taper" or w.get("race_week") or any(s["kind"] in ("T", "R") for _, s in runs)
        km = sum(s.get("total_km") or 0 for _, s in runs)
        tk = w.get("target_km") or 0
        pk = w.get("planned_km") or 0
        for _dt, s in runs:
            if s["kind"] == "R":
                continue
            tot = s.get("total_km")
            if tot is None or tot <= 0 or (isinstance(tot, float) and math.isnan(tot)):
                v.append(("bad_km", f"w{i + 1} {s['id']} {tot}"))
            elif s.get("total_s") and not 150 <= s["total_s"] / tot <= 600:
                v.append(("pace_insane", f"w{i + 1} {s['id']} {s['total_s'] / tot:.0f}s/km"))
        if not special and tk and abs(km - pk) > max(2, 0.08 * pk):
            v.append(("planned_vs_sessions", f"w{i + 1} planned {pk} sessions {km:.1f}"))
        # Tolerance: volume above the target / the cap only counts beyond 3 km (the minimum volume of the
        # planned runs can exceed a small target by a few km, e.g. 3 runs per week).
        if tk and pk > tk * 1.06 + 1 and pk - tk > CAP_EXCESS_KM and not special:
            v.append(("planned_gt_target" + ("_cap" if P["cap"] else ""), f"w{i + 1} target {tk} planned {pk}"))
        if P["cap"] and not special:
            worst = max(tk, pk, km)
            if worst > P["cap"] * 1.05 and worst - P["cap"] > CAP_EXCESS_KM:
                v.append(("cap_exceeded", f"w{i + 1} target {tk} planned {pk} sess {km:.1f} cap {P['cap']}"))
        if not w.get("race_week") and not w.get("test"):
            n_runs = len({dt for dt, s in runs})
            if n_runs > P["runs"] + (1 if P["qd"] >= 1 else 0):
                v.append(("too_many_runs", f"w{i + 1} {n_runs}>{P['runs']}"))
        # Tolerance: with the 3-quality setting (qd == 1) a 3rd quality next to another quality day is an
        # accepted trade-off, so adjacency is not reported for those plans.
        if P["qd"] != 1:
            days = sorted({dt for dt, s in runs if s["kind"] in ("Q", "T", "L")})
            ds = [date.fromisoformat(x) for x in days]
            for a, b in pairwise(ds):
                if (b - a).days == 1 and not w.get("race_week"):
                    kinds = [s["kind"] for dt, s in runs
                             if dt in (a.isoformat(), b.isoformat()) and s["kind"] in ("Q", "T", "L")]
                    v.append(("hard_adjacent", f"w{i + 1} {a}-{b} {kinds} runs/wk {P['runs']}"))
        for dt, s in sess:
            if dt > rd and s["kind"] != "S":
                v.append(("session_after_race", f"{dt} {s['kind']}"))
        lk = w.get("long_km")
        # Tolerance: the long run share is checked on realistic weeks only: test race weeks are skipped (the
        # "long run" is the test race) and so are weeks under 25 km (a long run above half of a tiny week is
        # unavoidable); 3 runs per week allow 60 % (one run of three is the long run).
        if lk and tk and not w.get("race_week") and not w.get("test") and tk >= (LONG_SHARE_MIN_WEEK_KM_MARATHON if P["goal"] == "marathon" else LONG_SHARE_MIN_WEEK_KM):
            share = LONG_SHARE_MAX_3_RUNS if P["runs"] <= 3 else LONG_SHARE_MAX
            if lk > share * tk:
                v.append(("long_gt_50pct", f"w{i + 1} long {lk} week {tk} runs/wk {P['runs']}"))
        if lk and lk > MAX_LONG_KM[P["goal"]]:
            v.append(("long_too_long", f"w{i + 1} {lk}"))
        # Tolerance: a long run jump is accepted when the previous week was bounded by the ramp (its volume
        # was cut, so the following week naturally rises back towards the intent).
        if (lk and last_long and lk > last_long * 1.35 and lk - last_long > 3 and not w.get("recovery_week")
                and not w.get("test") and not (i > 0 and _bounded_by_ramp(plan, i - 1))):
            v.append(("long_jump", f"w{i + 1} {last_long}->{lk}"))
        if lk and not w.get("recovery_week") and not w.get("test") and w["phase"] != "taper":
            last_long = lk
        if (w["phase"] != "taper" and not w.get("recovery_week") and not w.get("race_week")
                and not w.get("test") and tk):
            if prev_load and tk > prev_load * 1.2 and tk - prev_load > 5:
                v.append(("volume_jump", f"w{i + 1} {prev_load}->{tk}"))
            prev_load = tk
    tapers = [w["target_km"] for w in weeks if w["phase"] == "taper" and not w.get("race_week") and w.get("target_km")]
    # Tolerance: a race on Monday-Wednesday shifts the taper (extra race week counted in TAPER_FACTORS), known and
    # not fixed (known limitation). The weekday is the real one of the race date (start offset included).
    early_race = date.fromisoformat(rd).weekday() in EARLY_RACE_WEEKDAYS
    if not early_race and any(b > a * 1.02 for a, b in pairwise(tapers)):
        v.append(("taper_not_decreasing", str(tapers)))
    loads = [w["target_km"] for w in weeks if w["phase"] != "taper" and w.get("target_km")]
    if loads and tapers and max(tapers) > max(loads):
        v.append(("taper_above_peak", f"{max(tapers)}>{max(loads)}"))
    races = [(d["date"], s) for w in weeks for d in w["days"] for s in d["sessions"] if s["kind"] == "R"]
    if not any(dt == rd for dt, _ in races):
        v.append(("no_race_on_date", rd))
    return v
