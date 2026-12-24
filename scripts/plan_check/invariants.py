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


SEASON_DISTANCES = (5.0, 10.0, 10.0, 21.0975, 42.195)


def random_season(rng, P):
    """B / C races drawn before the A race of P (seasons of 1-4 races, V2-2.8): 0-3 road races, between the
    first week and the race week, distance and priority drawn; stored in P["season"] (Goals race dicts)."""
    st = TODAY + timedelta(days=P["start_off"])
    days = (P["weeks"] * 7 + P["rd"])
    season = []
    for i in range(rng.choice([0, 1, 1, 2, 2, 3])):
        day = st + timedelta(days=rng.randint(3, max(days - 1, 4)))
        season.append({"id": i + 1, "name": f"Race {i + 1}", "event_date": day.isoformat(), "kind": "road",
                       "priority": rng.choice(["B", "B", "C"]), "distance_km": rng.choice(SEASON_DISTANCES)})
    P["season"] = season
    return P


def build(P):
    """Plan and race for the parameters P (P["season"]: B / C races, see random_season)."""
    st = TODAY + timedelta(days=P["start_off"])
    race = {"event_date": (st + timedelta(weeks=P["weeks"], days=P["rd"])).isoformat(), "name": "x",
            "distance_km": DIST[P["goal"]]}
    tv = None if P["tgt"] is None else P["vdot"] + P["tgt"]
    plan = build_plan(
        today=st, race=race, goal=P["goal"], level=P["level"], runs_per_week=P["runs"], start_km=P["start"],
        vdot=P["vdot"], target_vdot=tv, prior_km=P["prior"], capacity_km=P["prior"],
        longest_recent_run_km=P["lr"], max_week_km=P["cap"], quality_delta=P["qd"], test_races=P["tests"],
        adjust=P["adjust"], season_races=P.get("season"))
    return plan, race


def _bounded_by_ramp(plan, i):
    """Week i was cut below its pre-ramp intent (`trajectory.volumes`, see generator.build_plan)."""
    vols = (plan.get("trajectory") or {}).get("volumes") or []  # absent for a maintenance plan
    tk = plan["weeks"][i].get("target_km") or 0
    return i < len(vols) and vols[i] is not None and tk < RAMP_BOUND_FACTOR * vols[i]


def session_km_problems(runs, i, pace_range=(150, 600), climbs=False):
    """Distance missing or absurd, pace out of `pace_range` (s/km; `climbs`: not checked on a climb)."""
    v = []
    for s in (s for _, s in runs if s["kind"] != "R"):
        tot = s.get("total_km")
        if tot is None or tot <= 0 or (isinstance(tot, float) and math.isnan(tot)):
            v.append(("bad_km", f"w{i + 1} {s.get('id')} {tot}"))
        elif s.get("total_s") and not (climbs and s.get("climb")) and not pace_range[0] <= s["total_s"] / tot <= pace_range[1]:
            v.append(("pace_insane", f"w{i + 1} {s.get('id')} {s['total_s'] / tot:.0f}s/km"))
    return v


def _volume_problems(P, w, i, runs):
    """Planned volume against the sessions, the target and the cap (weeks outside taper, races and tests)."""
    v = []
    km = sum(s.get("total_km") or 0 for _, s in runs)
    tk, pk, cap = w.get("target_km") or 0, w.get("planned_km") or 0, P["cap"]
    if w["phase"] == "taper" or w.get("race_week") or any(s["kind"] in ("T", "R") for _, s in runs):
        return v
    if tk and abs(km - pk) > max(2, 0.08 * pk):
        v.append(("planned_vs_sessions", f"w{i + 1} planned {pk} sessions {km:.1f}"))
    # Tolerance: volume above the target / the cap only counts beyond 3 km (the minimum volume of the
    # planned runs can exceed a small target by a few km, e.g. 3 runs per week).
    if tk and pk > tk * 1.06 + 1 and pk - tk > CAP_EXCESS_KM:
        v.append(("planned_gt_target" + ("_cap" if cap else ""), f"w{i + 1} target {tk} planned {pk}"))
    if cap and (worst := max(tk, pk, km)) > cap * 1.05 and worst - cap > CAP_EXCESS_KM:
        v.append(("cap_exceeded", f"w{i + 1} target {tk} planned {pk} sess {km:.1f} cap {cap}"))
    return v


def _layout_problems(P, w, i, runs):
    """Too many runs, hard workouts on two days in a row."""
    v = []
    if w.get("race_week"):
        return v
    n_runs = len({dt for dt, s in runs})
    if not w.get("test") and n_runs > P["runs"] + (1 if P["qd"] >= 1 else 0):
        v.append(("too_many_runs", f"w{i + 1} {n_runs}>{P['runs']}"))
    # Tolerance: with the 3-quality setting (qd == 1) a 3rd quality next to another quality day is an
    # accepted trade-off, so adjacency is not reported for those plans.
    if P["qd"] == 1:
        return v
    hard = [(dt, s) for dt, s in runs if s["kind"] in ("Q", "T", "L")]
    for a, b in pairwise(sorted({dt for dt, _ in hard})):
        if (date.fromisoformat(b) - date.fromisoformat(a)).days != 1:
            continue
        kinds = [s["kind"] for dt, s in hard if dt in (a, b)]
        # Tolerance: a C race followed by the long run the next day (race Saturday, long run Sunday)
        if any(s.get("season_race") == "C" for dt, s in runs if dt == a) and kinds[-1] == "L":
            continue
        v.append(("hard_adjacent", f"w{i + 1} {a}-{b} {kinds} runs/wk {P['runs']}"))
    return v


def _long_problems(P, plan, w, i, last_long):
    """Share, length and progression of the long run; returns the problems and the long run to compare the next one with."""
    v, lk, tk = [], w.get("long_km"), w.get("target_km") or 0
    race_wk = bool(w.get("season_races"))  # B / C race week: its "long run" is the race (as a test race week)
    if not lk or race_wk:
        return v, last_long
    # Tolerance: the long run share is checked on realistic weeks only: test race weeks are skipped (the
    # "long run" is the test race) and so are weeks under 25 km (a long run above half of a tiny week is
    # unavoidable); 3 runs per week allow 60 % (one run of three is the long run).
    shortest = LONG_SHARE_MIN_WEEK_KM_MARATHON if P["goal"] == "marathon" else LONG_SHARE_MIN_WEEK_KM
    share = LONG_SHARE_MAX_3_RUNS if P["runs"] <= 3 else LONG_SHARE_MAX
    if tk and not w.get("race_week") and not w.get("test") and tk >= shortest and lk > share * tk:
        v.append(("long_gt_50pct", f"w{i + 1} long {lk} week {tk} runs/wk {P['runs']}"))
    if lk > MAX_LONG_KM[P["goal"]]:
        v.append(("long_too_long", f"w{i + 1} {lk}"))
    if w.get("recovery_week") or w.get("test"):
        return v, last_long
    # Tolerance: a long run jump is accepted when the previous week was bounded by the ramp (its volume
    # was cut, so the following week naturally rises back towards the intent).
    if last_long and lk > last_long * 1.35 and lk - last_long > 3 and not (i > 0 and _bounded_by_ramp(plan, i - 1)):
        v.append(("long_jump", f"w{i + 1} {last_long}->{lk}"))
    return v, last_long if w["phase"] == "taper" else lk


def volume_jump(w, i, prev_load):
    """Load week far above the previous one; returns the problems and the volume to compare the next one with."""
    tk = w.get("target_km")
    if not tk or w["phase"] == "taper" or w.get("recovery_week") or w.get("race_week") or w.get("test"):
        return [], prev_load
    jump = prev_load and tk > prev_load * 1.2 and tk - prev_load > 5
    return [("volume_jump", f"w{i + 1} {prev_load}->{tk}")] if jump else [], tk


def _taper_problems(weeks, race_date):
    """Taper decreasing and under the peak."""
    v = []
    tapers = [w["target_km"] for w in weeks if w["phase"] == "taper" and not w.get("race_week") and w.get("target_km")]
    # Tolerance: a race on Monday-Wednesday shifts the taper (extra race week counted in TAPER_FACTORS), known and
    # not fixed (known limitation). The weekday is the real one of the race date (start offset included).
    early_race = date.fromisoformat(race_date).weekday() in EARLY_RACE_WEEKDAYS
    if not early_race and any(b > a * 1.02 for a, b in pairwise(tapers)):
        v.append(("taper_not_decreasing", str(tapers)))
    loads = [w["target_km"] for w in weeks if w["phase"] != "taper" and w.get("target_km")]
    if loads and tapers and max(tapers) > max(loads):
        v.append(("taper_above_peak", f"{max(tapers)}>{max(loads)}"))
    return v


def check(P, plan, race):
    v = []
    weeks = plan["weeks"]
    rd = race["event_date"]
    prev_load = last_long = None
    for i, w in enumerate(weeks):
        sess = [(d["date"], s) for d in w["days"] for s in d["sessions"]]
        runs = [(dt, s) for dt, s in sess if s["kind"] in RUN_KINDS]
        v += session_km_problems(runs, i) + _volume_problems(P, w, i, runs) + _layout_problems(P, w, i, runs)
        v += [("session_after_race", f"{dt} {s['kind']}") for dt, s in sess if dt > rd and s["kind"] != "S"]
        found, last_long = _long_problems(P, plan, w, i, last_long)
        jump, prev_load = volume_jump(w, i, prev_load)
        v += found + jump
    v += _taper_problems(weeks, rd)
    if not any(d["date"] == rd and s["kind"] == "R" for w in weeks for d in w["days"] for s in d["sessions"]):
        v.append(("no_race_on_date", rd))
    if P.get("season"):
        v += check_season(P, plan, race)
    return v


B_QUIET, C_QUIET, A_QUIET = 2, 1, 2  # days before a race without a hard workout (app.plan.season_races)
MINI_TAPER_MAX = 0.8  # a B race week stays below this share of the last load week (0.7 of the load level)
C_WEEK_MIN = 0.85  # a C race week (load week) keeps at least this share of the last load week


def _placeable(P, weeks, by_date, race_date):
    """(race, week index) of the B / C races the plan can hold: one per week, outside the taper, race week and past."""
    seen = set()
    for e in sorted(P["season"], key=lambda e: e["event_date"]):
        i = by_date.get(e["event_date"], (None,))[0]
        if i is None or e["event_date"] >= race_date:
            continue
        w = weeks[i]
        if w["phase"] == "taper" or w.get("race_week") or w["monday"] in seen:
            continue
        seen.add(w["monday"])
        yield e, i


def _load_around(weeks, i):
    """Volume of the load weeks before and after week `i`."""
    def load(w):
        return not w.get("recovery_week") and w.get("target_km")

    return (next((w["target_km"] for w in reversed(weeks[:i]) if load(w)), None),
            next((w["target_km"] for w in weeks[i + 1:] if load(w) and w["phase"] != "taper"), None))


def _side_race_week(e, weeks, i):
    """Mini-taper before a B race, no taper before a C race."""
    w, (prev, nxt) = weeks[i], _load_around(weeks, i)
    tk = w.get("target_km") or 0
    level = max(prev or 0, nxt or 0)  # load level around the race week
    # Tolerance: a B race in the first week of the plan has no achieved load before it to taper from
    if e["priority"] == "B" and level and tk > MINI_TAPER_MAX * level + 1 and i > 0:
        return [("no_mini_taper", f"w{i + 1} {tk} between {prev} and {nxt}")]
    if (e["priority"] == "C" and prev and not w.get("recovery_week") and len(w.get("season_races") or []) == 1
            and tk < C_WEEK_MIN * prev - 1):
        return [("taper_before_c", f"w{i + 1} {tk} after {prev}")]
    return []


def _quiet_problems(quiet, by_date):
    """Hard sessions in the quiet days before a race."""
    v = []
    for dt, n in quiet:
        for k in range(1, n + 1):
            before = (date.fromisoformat(dt) - timedelta(days=k)).isoformat()
            hard = [s["kind"] for s in by_date.get(before, (None, []))[1] if s["kind"] in ("Q", "L")]
            if hard:
                v.append(("hard_before_race", f"{before} {hard} D-{k} of {dt}"))
    return v


def check_season(P, plan, race):
    """Season invariants (proposal § 6): a race session on the date of every placeable B / C race (outside the
    taper, race week and past), nothing hard in the quiet days before any race, a mini-taper before every B
    race, no taper before C races, the spacing check runs (conflicts reported, never applied)."""
    from app.season import spacing
    from app.season.model import Season

    v = []
    weeks = plan["weeks"]
    by_date = {d["date"]: (i, d["sessions"]) for i, w in enumerate(weeks) for d in w["days"]}
    quiet = [(race["event_date"], A_QUIET)]
    for e, i in _placeable(P, weeks, by_date, race["event_date"]):
        dt = e["event_date"]
        if not any(s.get("season_race") for s in by_date[dt][1]):
            v.append(("season_race_missing", f"{dt} {e['priority']}"))
            continue
        quiet.append((dt, B_QUIET if e["priority"] == "B" else C_QUIET))
        v += _side_race_week(e, weeks, i)
    v += _quiet_problems(quiet, by_date)
    season = Season.from_events([{**e, "priority": e["priority"]} for e in P["season"]]
                                + [{"id": 0, "name": "A", "event_date": race["event_date"], "priority": "A",
                                    "kind": "road", "distance_km": race["distance_km"]}], date.fromisoformat(weeks[0]["monday"]))
    spacing.check(season)  # reported to the athlete (Goals), never applied: it must run on every season
    return v + check_double_peak(plan)


def check_double_peak(plan):
    """Double peak (V2-5.2): the week of an earlier A race and the week after it stay below the highest load week
    before it and below the highest load week of the plan (the volume between the peaks stays below each peak)."""
    v = []
    weeks = plan["weeks"]
    load = [w.get("target_km") or 0 for w in weeks if not w.get("recovery_week") and w["phase"] != "taper"]
    for i, w in enumerate(weeks):
        if not any(r.endswith("(A)") for r in w.get("season_races") or []) or not load:
            continue
        before = [x.get("target_km") or 0 for x in weeks[:i] if not x.get("recovery_week")]
        for k in (i, i + 1):
            tk = weeks[k].get("target_km") or 0 if k < len(weeks) else 0
            if (before and tk >= max(before)) or tk >= max(load):
                v.append(("valley_above_peak", f"w{k + 1} {tk} vs peaks {max(before, default=0)} / {max(load)}"))
    return v
