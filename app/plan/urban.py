"""Urban trail runner: easy runs turned into climbing sessions when the week lacks D+, and the three gauges.

A D+ trains three things, each with its own substitute (research note: strength and missing vertical, § 5):
- climbing time: stairs, stair machine or inclined treadmill, counted in the D+ of the week, metre for metre;
- leg endurance: climbing circuit (app.plan.placement), its D+ equivalent shown in its own part (app.plan.dplus);
- braking: descents, stairs walked down, step-downs of the circuit.

The plan adds them by itself when a week lacks D+: nothing to switch on. A climbing means is used only on the weekdays
where the terrain profile (Tuning > Terrain) has it. Each place has one role, so that one added never takes from another:
stairs and treadmill stand in for an easy run, as long as it, the stair machine (a gym) for the leg strength of the week. A plan
without strength puts the machine in place of an easy run too. A day with stairs and a treadmill: the stairs, for their
descent. Terrain not filled in: the lack is read from the D+ of the recent runs, and only the strength is added.
"""

import math
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from app.db.models import Activity
from app.fitness.activity_types import RUN_TYPES
from app.plan import effort as ef
from app.plan import sessions as ss
from app.plan import terrain as pt
from app.plan.dplus import session_equiv
from app.plan.meta import race_weeks
from app.plan.placement import CIRCUIT_PHASES, TRAIL_ENDURANCE_ID, add_climbing_circuits, refresh_circuits
from app.strength.vertical import CIRCUIT_ID
from app.terrain.profile import LONG_PLACES, place_outing
from app.workouts.library import b
from app.workouts.render import fmt_duration, render_workout

CLIMB_MEANS = ("stair_machine", "treadmill", "stairs")
STRENGTH_MEANS = "stair_machine"  # in place of the leg strength
MINUTE_ROOM_M = 15  # kept under the weekly cap: the climbs are rounded to whole minutes
MACHINE_EASY_MIN = 5  # easy steps before and after the climbs that replace the strength
SOURCES = ("nature", "road_hills", "stairs", "stair_machine", "treadmill", "trip")  # where the D+ of a week is climbed
LABELS = {"stairs": "stairs", "stair_machine": "stair machine", "treadmill": "inclined treadmill"}
# choices of the application [assumption]
BIG_GAP = 0.5  # below this share of the D+: up to two climbing sessions a week
WARMUP_MIN, COOLDOWN_MIN = 10, 5
CLIMB_MIN = (15, 40)  # climbing block, shortest and longest
UP_M_H = 720  # easy climb on stairs or a stair machine (60 steps of 20 cm a minute)
HIKE_KMH = 5.0


def _profile(profile: dict | None) -> dict | None:
    return None if not profile or pt.is_default(profile) else profile


def means_of_day(profile: dict | None, day: str) -> list[str]:
    """Climbing means the terrain profile gives on that weekday (none with the default profile)."""
    profile = _profile(profile)
    if not profile:
        return []
    has = profile["days"].get(str(date.fromisoformat(day).weekday()), [])
    incline = pt.treadmill_incline(profile)
    return [m for m in CLIMB_MEANS if m in has and (m != "treadmill" or incline >= pt.MIN_INCLINE)]


def climb_means(profile: dict | None) -> list[dict]:
    """Stairs, stair machine and treadmill with their D+ per hour, whether the terrain profile has them on a weekday
    and, for the treadmill, the slope used (D+ converter of the Strength tab)."""
    has = {m for i in range(7) for m in means_of_day(profile, date(2024, 1, 1 + i).isoformat())}  # 1 Jan 2024: a Monday
    incline = min(pt.treadmill_incline(profile), pt.TREADMILL_INCLINE_PCT)
    return [{"means": m, "label": LABELS[m], "rate_m_h": round(climb_rate(m, profile)), "available": m in has,
             "incline_pct": incline if m == "treadmill" else None} for m in CLIMB_MEANS]


def climb_rate(means: str, profile: dict | None) -> float:
    """D+ per hour of climbing block. Stairs: the way down takes its share of the time."""
    if means == "stairs":
        return 1 / (1 / UP_M_H + 1 / pt.DOWN_STAIRS_RATE_M_H)
    if means == "treadmill":
        incline = pt.treadmill_incline(profile)
        return pt.treadmill_vertical_m_h(HIKE_KMH, min(incline, pt.TREADMILL_INCLINE_PCT) / 100)
    return UP_M_H


def climb_minutes(easy_s: float) -> int:
    """Climbing block of a session as long as the easy run it replaces, in whole minutes."""
    block = int(easy_s / 60 - WARMUP_MIN - COOLDOWN_MIN)
    return int(min(max(block, CLIMB_MIN[0]), CLIMB_MIN[1]))


def climb_gain(means: str, minutes: int, profile: dict | None) -> int:
    """D+ of a block, whole flights when the height of the stairs is known."""
    gain = minutes / 60 * climb_rate(means, profile)
    height = (profile or {}).get("stairs_height_m")
    if means == "stairs" and height:
        gain = max(1, round(gain / height)) * height
    return int(round(gain, -1))


def session(means: str, easy_s: float, vdot: float, profile: dict | None, after_strength: bool = False) -> dict:
    """Climbing session replacing an easy run of `easy_s` seconds."""
    minutes = climb_minutes(easy_s)
    gain = climb_gain(means, minutes, profile)
    warmup_s = max(WARMUP_MIN * 60, int(easy_s) - (minutes + COOLDOWN_MIN) * 60)
    height = (profile or {}).get("stairs_height_m")
    if means == "stairs":
        how = "Climb at an easy effort, walk down"
        how += f": about {max(1, round(gain / height))} climbs of your {height:g} m stairs." if height else " and start again."
    elif means == "treadmill":
        incline = pt.treadmill_incline(profile)
        how = f"Walk fast at {min(incline, pt.TREADMILL_INCLINE_PCT):g} %, about {HIKE_KMH:g} km/h, without holding the rails."
    else:
        how = "About 60 steps a minute, without leaning on the rails."
    text = f"{how} Effort where you can still talk. About {gain} m D+, counted in the week."
    if after_strength:
        text = "After the leg strength of the day. " + text
    w = render_workout({"id": f"climb-{means}", "name": f"Climbing: {LABELS[means]}", "category": "Endurance",
                        "description": text,
                        "blocks": [b("easy", s=warmup_s, rpe="1-2", label="Warm-up"),
                                   b("power_hike", s=minutes * 60, label=LABELS[means].capitalize()),
                                   b("easy", s=COOLDOWN_MIN * 60, rpe="1-2", label="Cool-down")]}, vdot)
    view = ss.session_view("E", w, vdot)
    if means != "treadmill":  # no distance on stairs: the km are those of the warm-up and cool-down
        for item in view["flow"]:
            if item["type"] == "work":
                view["total_km"] = round(view["total_km"] - item["km"], 1)
                item["km"] = 0
        view["work_km"] = 0.0
        view["total_text"] = f"≈ {fmt_duration(round(view['total_s'] / 60) * 60)}"
    view.update(means=means, gain_m=gain, descent_m=gain if means == "stairs" else 0, climb=means,
                climb_m_h=int(round(climb_rate(means, profile), -1)))
    return view


# --- Weeks ------------------------------------------------------------------------------------

def _eligible(w: dict) -> bool:
    """Build or specific week where the legs can take it (same weeks as the climbing circuit)."""
    v = w.get("vertical") or {}
    sessions = [s for d in w["days"] for s in d["sessions"]]
    return (w["phase"] in CIRCUIT_PHASES and "coverage" in v and not w.get("recovery_week") and not w.get("race_week")
            and not w.get("test") and not any(s.get("trip") or s.get("b2b") or s["kind"] in ("T", "R") for s in sessions))


def _run_means(w: dict, d: dict, profile: dict) -> list[str]:
    """Means that can take an easy run of that day: the stair machine only when no leg strength of the week can move to it."""
    kept_for_strength = any(STRENGTH_MEANS in means_of_day(profile, w["days"][i]["date"]) for i in _strength_days(w))
    return [m for m in means_of_day(profile, d["date"]) if m != STRENGTH_MEANS or not kept_for_strength]


def _climb_days(w: dict, before: dict | None, profile: dict, today: date) -> list[tuple[int, dict, dict]]:
    """Easy runs of the week that can climb: upcoming, long enough, on a day with a means, not next to a long run; away
    from leg strength first, then the longest."""
    sessions = [(i, d, s) for i, d in enumerate(w["days"]) for s in d["sessions"]]
    longs = {i for i, _, s in sessions if s["kind"] == "L"}
    if before and any(s["kind"] in ("L", "R") for s in before["days"][-1]["sessions"]):
        longs.add(-1)  # Monday after a long Sunday: recovery run kept
    shortest = (WARMUP_MIN + COOLDOWN_MIN + CLIMB_MIN[0]) * 60
    free = [(i, d, s) for i, d, s in sessions
            if s["kind"] == "E" and s.get("total_s", 0) >= shortest and d["date"] >= today.isoformat()
            and not longs & {i - 1, i + 1} and _run_means(w, d, profile)]
    strength = _strength_days(w)
    return sorted(free, key=lambda x: (x[0] in strength, -x[2]["total_s"], x[0]))


def _strength_days(w: dict) -> set[int]:
    """Weekdays with leg-endurance strength, or the climbs in its place."""
    return {i for i, d in enumerate(w["days"]) for s in d["sessions"]
            if s["kind"] == "S" and (s["id"] == TRAIL_ENDURANCE_ID or s.get("climb"))}


def strength_climb(missing_m: float) -> dict:
    """Climbs on a stair machine in place of the leg strength, for a week that lacks `missing_m` of D+. Kind of a strength
    workout: neither a run nor km."""
    minutes = int(min(max(math.ceil(missing_m / UP_M_H * 60), CLIMB_MIN[0]), CLIMB_MIN[1]))
    gain, total = climb_gain(STRENGTH_MEANS, minutes, None), minutes + 2 * MACHINE_EASY_MIN
    easy = {"text": f"{MACHINE_EASY_MIN} min", "note": None}
    return {"kind": "S", "id": f"climb-{STRENGTH_MEANS}", "name": f"Climbing: {LABELS[STRENGTH_MEANS]}", "total_text": f"≈ {fmt_duration(total * 60)}", "total_s": total * 60,
            "description": f"In place of the leg strength. About 60 steps a minute, without leaning on the rails. Effort where you can still talk. About {gain} m D+, counted in the week.",
            "steps": [{"label": "Easy start", **easy}, {"label": LABELS[STRENGTH_MEANS].capitalize(), "text": f"{minutes} min", "note": f"≈ {gain} m"},
                      {"label": "Easy end", **easy}],
            "climb": STRENGTH_MEANS, "means": STRENGTH_MEANS, "gain_m": gain, "descent_m": 0, "climb_m_h": UP_M_H}


def climb_for_strength(weeks: list[dict], profile: dict | None, today: date, max_week_km: float | None = None,
                       off: tuple[date, date] | None = None) -> None:
    """In the build and specific weeks under 80 % of their D+, the leg strength of a day with a stair machine becomes climbs
    there, within the weekly cap. `off`: days of an interruption that does not allow it. Changes the weeks in place."""
    if not (profile := _profile(profile)):
        return
    for w in weeks:
        if not _eligible(w) or w["vertical"]["coverage"] >= pt.COVERAGE_ALERT:
            continue
        for d in w["days"]:
            s = next((s for s in d["sessions"] if s.get("id") == TRAIL_ENDURANCE_ID), None)
            if off and off[0].isoformat() <= d["date"] <= off[1].isoformat():
                continue
            if s and STRENGTH_MEANS in means_of_day(profile, d["date"]) and d["date"] >= today.isoformat():
                room = (max_week_km - ef.total_effort(x for day in w["days"] for x in day["sessions"])) * 100 if max_week_km else math.inf
                view = strength_climb(min(w["vertical"]["gain_m"] - w["vertical"]["placed_m"], room - MINUTE_ROOM_M))
                if view["gain_m"] > room:  # no room for the shortest one: the circuit stays
                    continue
                s.clear()
                s.update(view)
                refresh_totals([w])


def _climb_view(w: dict, s: dict, means: str, vdot: float, profile: dict, with_strength: bool,
                max_week_km: float | None) -> dict | None:
    """Climbing session in place of the easy run `s`, shortened to fit the weekly cap; None if it cannot."""
    view = session(means, s["total_s"], vdot, profile, with_strength)
    if not max_week_km:
        return view
    # Count the replacement, including its ascent, before committing to it.
    room = max_week_km - ef.total_effort(x for d in w["days"] for x in d["sessions"] if x is not s) + 1e-6
    minutes = climb_minutes(s["total_s"])
    while minutes > CLIMB_MIN[0] and ef.total_effort([view]) > room:
        minutes -= 1
        view = session(means, (WARMUP_MIN + minutes + COOLDOWN_MIN) * 60, vdot, profile, with_strength)
    return view if ef.total_effort([view]) <= room else None


def add_climbing(weeks: list[dict], profile: dict | None, vdot: float, today: date,
                 max_week_km: float | None = None, lack: list[float | None] | None = None) -> int:
    """Turn easy runs into climbing sessions: one in a week under 80 % of its D+, up to two under 50 %. `lack`: coverage of each week
    before the climbs in place of the strength, so that those never take away a session (None: the present one).
    Prefer a separate day from leg strength. Upcoming days with a means only, never next to a long run. Changes the weeks in place and
    returns the number of sessions."""
    profile, count = _profile(profile), 0
    if not profile:
        return 0
    for k, (before, w) in enumerate(zip([None, *weeks], weeks, strict=False)):
        cov = (lack[k] if lack else w["vertical"]["coverage"]) if _eligible(w) else pt.COVERAGE_ALERT
        wanted = 0 if cov >= pt.COVERAGE_ALERT else 2 if cov < BIG_GAP else 1
        if not wanted:
            continue
        used: list[str] = []  # means of the sessions added
        remaining = w["vertical"]["gain_m"] - w["vertical"]["placed_m"]
        strength = _strength_days(w)
        for i, d, s in _climb_days(w, before, profile, today):
            if remaining <= 0 or len(used) >= wanted:
                break
            now = pt.session_gain(s, i, profile)  # hilly routes: the run climbs already
            views = [v for m in _run_means(w, d, profile) if (v := _climb_view(w, s, m, vdot, profile, i in strength, max_week_km))]
            # stairs first: they train the descent too; else the means that climbs the most
            view = max((v for v in views if v["gain_m"] > now), key=lambda v: (v["means"] == "stairs", v["gain_m"]), default=None)
            if view is None:
                continue
            used.append(view["means"])
            remaining -= view["gain_m"] - now
            s.clear()
            s.update(view)
        if used:
            count += len(used)
            refresh_totals([w])
    return count


def _descent_placed(w: dict, profile: dict) -> float:
    total = 0.0
    for d in w["days"]:
        for s in d["sessions"]:
            if s.get("descent_m") is not None:
                total += s["descent_m"]
            elif s["kind"] == "E":
                total += pt.session_gain(s, date.fromisoformat(d["date"]).weekday(), profile)
    return total


def _descent_coverage(weeks, profile):
    """Planned downhill exposure. An incline-only treadmill contributes zero descent."""
    for week in weeks:
        v = week.get("vertical")
        if not v:
            continue
        v.pop("descent_coverage", None)
        if _profile(profile) and v.get("descent_m"):
            v["descent_coverage"] = round(_descent_placed(week, profile) / v["descent_m"], 3)


def _load_weeks(weeks: list[dict]) -> list[dict]:
    """Build and specific weeks, recovery and race weeks left out."""
    return [w for w in weeks if w["phase"] in CIRCUIT_PHASES and not w.get("recovery_week") and not w.get("race_week")
            and "placed_m" in (w.get("vertical") or {})]


def _average_weeks(weeks: list[dict]) -> list[dict]:
    """Weeks the averages are read on: those of the specific phase, where the race asks for the most D+; else of the build."""
    kept = _load_weeks(weeks)
    return [w for w in kept if w["phase"] == "specific"] or kept


def source(s: dict, weekday: int, profile: dict) -> str:
    """Place where a session climbs: the one it was drawn for, else that of the long runs of its day; an easy run climbs on
    hilly routes only. "trip": a mountain trip, away from the places of the week."""
    if s.get("trip"):
        return "trip"
    return s.get("climb") or s.get("means") or (s["kind"] != "E" and pt.long_place(profile, weekday)) or "nature"


PART_KINDS = ("long", "workout", "easy", "strength")  # sessions of a week that can climb


def placed_parts(weeks: list[dict], profile: dict) -> dict | None:
    """Sessions that climb the D+ placed in an average week: {"parts": [{"kind", "gain_m", "places": {place: m}}], "limited",
    "weeks"}, `kind`: long run, workout, easy run (on hilly routes, stairs or a treadmill), climbs in place of the strength. Their sum is the
    `placed_m_week` of the gauges. `limited`: weeks whose long run reaches the most D+ of one run in its place."""
    kept = _average_weeks(weeks)
    if not kept:
        return None
    gains, limited = defaultdict(lambda: defaultdict(float)), 0
    for w in kept:
        at_limit = False
        for d in w["days"]:
            weekday = date.fromisoformat(d["date"]).weekday()
            for s in d["sessions"]:
                gain = pt.session_gain(s, weekday, profile)
                if not gain:
                    continue
                kind = {"L": "long", "E": "easy", "S": "strength"}.get(s["kind"], "workout")
                place = source(s, weekday, profile)
                gains[kind][place] += gain
                limit = place_outing(profile, place) if kind == "long" and place in LONG_PLACES else None
                at_limit |= limit is not None and gain >= limit - 10
        limited += at_limit
    placed = int(round(sum(w["vertical"]["placed_m"] for w in kept) / len(kept), -1))
    parts = [{"kind": k, "gain_m": int(round(sum(gains[k].values()) / len(kept), -1)),
              "places": {p: int(round(gains[k][p] / len(kept), -1)) for p in SOURCES if p in gains[k]}} for k in PART_KINDS if k in gains]
    if parts:  # rounding of the parts, on the largest
        max(parts, key=lambda p: p["gain_m"])["gain_m"] += placed - sum(p["gain_m"] for p in parts)
    return {"parts": [p for p in parts if p["gain_m"]], "weeks": len(kept), "limited": limited}


WEEK_FIELDS = ("kind", "name", "category", "role", "total_text")


def typical_week(weeks: list[dict], profile: dict) -> list[list[dict]]:
    """Sessions of each weekday of the week whose D+ is the closest to the average one (_average_weeks): what a
    tile of Plan shows (WEEK_FIELDS), with the "gain_m" placed there and its "source"."""
    kept = _average_weeks(weeks)
    if not kept:
        return []
    mean = sum(w["vertical"]["placed_m"] for w in kept) / len(kept)
    week = min(kept, key=lambda w: (any(s.get("b2b") or s.get("trip") for d in w["days"] for s in d["sessions"]),
                                    abs(w["vertical"]["placed_m"] - mean)))
    out = []
    for d in week["days"]:
        weekday, items = date.fromisoformat(d["date"]).weekday(), []
        for s in d["sessions"]:
            gain = int(round(pt.session_gain(s, weekday, profile), -1))
            items.append({**{k: s[k] for k in WEEK_FIELDS if k in s}, "gain_m": gain, "source": source(s, weekday, profile) if gain else None})
        out.append(items)
    return out


def gauges(weeks: list[dict], profile: dict | None, gain_per_km: float | None = None) -> dict | None:
    """The three loads: share of the D+ placed, build and specific weeks with a leg-endurance workout, share of the D- placed, and
    the D+ asked, aimed at (COVERAGE_ALERT of it), placed and equivalent in strength in an average week of `phase` (_average_weeks)."""
    profile = _profile(profile)
    kept = _average_weeks(weeks)
    if not kept:
        return None
    def strength(some):
        return [[s for d in w["days"] for s in d["sessions"] if s["kind"] == "S"] for w in some]
    load = _load_weeks(weeks)
    strong = sum(1 for items in strength(load) if any(s["id"] in (CIRCUIT_ID, TRAIL_ENDURANCE_ID) or s.get("climb") for s in items))
    gain = sum(w["vertical"]["gain_m"] for w in kept)
    descent = sum(w["vertical"].get("descent_m") or 0 for w in kept)
    down = sum(_descent_placed(w, profile) if profile else w["planned_km"] * (gain_per_km or 0) for w in kept)
    placed = sum(w["vertical"]["placed_m"] for w in kept)
    equiv = sum(session_equiv(s) for items in strength(kept) for s in items)
    return {"climb": _share(placed, gain), "phase": kept[0]["phase"],
            "asked_m_week": (asked := int(round(gain / len(kept), -1))), "target_m_week": int(round(asked * pt.COVERAGE_ALERT, -1)),
            "placed_m_week": int(round(placed / len(kept), -1)),
            "strength": {"weeks": strong, "of": len(load)}, "equiv_m_week": int(round(equiv / len(kept), -1)),
            "descent": _share(down, descent)}


def _share(part: float, whole: float) -> float | None:
    return math.floor(part / whole * 100 + 1e-9) / 100 if whole else None  # never rounded up to a target


def summary(weeks: list[dict], profile: dict | None, gain_per_km: float | None) -> dict | None:
    """What the plan shows: the gauges, and the number of circuits and climbing sessions it added (`strength_climbs`: those in place
    of the strength)."""
    g = gauges(weeks, profile, gain_per_km)
    if not g:
        return None
    sessions = [s for w in weeks for d in w["days"] for s in d["sessions"]]
    return {"gauges": g, "circuits": sum(1 for s in sessions if s.get("id") == CIRCUIT_ID),
            "climbs": sum(1 for s in sessions if s.get("climb")),
            "strength_climbs": sum(1 for s in sessions if s.get("climb") and s["kind"] == "S"), "estimated": _profile(profile) is None}


def compose(weeks: list[dict], profile: dict | None, race_date: date | None, vdot: float, today: date,
            gain_per_km: float | None = None, max_week_km: float | None = None, off: tuple[date, date] | None = None) -> tuple[dict, dict] | None:
    """Everything a trail plan adds for the D+ its weeks lack: climbs in place of the strength, then of easy runs, then circuits. Returns the coverage
    (climbing sessions included) and the summary; None when the lack cannot be known."""
    if not pt.coverage(weeks, profile, race_date, gain_per_km):
        return None
    lack = [(w.get("vertical") or {}).get("coverage") for w in weeks]
    climb_for_strength(weeks, profile, today, max_week_km, off)
    pt.coverage(weeks, profile, race_date, gain_per_km)
    add_climbing(weeks, profile, vdot, today, max_week_km, lack)
    # Size strength against the remaining gap. Circuits themselves never add elevation.
    coverage = pt.coverage(weeks, profile, race_date, gain_per_km)
    _descent_coverage(weeks, profile)
    add_climbing_circuits(weeks, pt.COVERAGE_ALERT)
    refresh_totals(weeks)
    return coverage, summary(weeks, profile, gain_per_km)


def refresh_totals(weeks):
    for w in weeks:
        sessions = [s for d in w["days"] for s in d["sessions"]]
        if not any(s.get("climb") or s.get("id") in (CIRCUIT_ID, TRAIL_ENDURANCE_ID) for s in sessions):
            continue
        ef.retotal(w)
        if "planned_hours" in w:
            w["planned_hours"] = round(sum(s.get("total_s", 0) for s in sessions) / 3600, 1)


def refresh(plan: dict, race_date: str | None, today: date | None = None, completed: set[str] | None = None) -> None:
    """Coverage and gauges read again from the workouts displayed, after schedule changes."""
    if not plan.get("urban"):
        return
    meta = plan.get("meta") or {}
    profile, ratio = pt.plan_terrain(plan), meta.get("recent_gain_per_km")
    cov = pt.coverage(plan["weeks"], profile, date.fromisoformat(race_date) if race_date else None, ratio)
    if cov and plan.get("vertical_coverage") and not plan.get("season_plan"):
        plan["vertical_coverage"] = cov
    if cov and today:
        _descent_coverage(plan["weeks"], profile)
        refresh_circuits(plan["weeks"], today.isoformat(), pt.COVERAGE_ALERT, completed, keep_numbers=True)
        refresh_totals(plan["weeks"])
    plan["urban"] = summary(race_weeks(plan), profile, ratio)


# --- Athlete ----------------------------------------------------------------------------------

RECENT_WEEKS = 12
RECENT_MIN_KM = 60  # fewer km in the period: D+ per km unknown


def recent_gain_per_km(db, today: date) -> float | None:
    """D+ per km (m) of the runs of the last 12 weeks, None without enough of them: tells whether a trail plan lacks
    D+ when Tuning > Terrain is not filled in."""
    since = datetime.combine(today - timedelta(weeks=RECENT_WEEKS), time())
    rows = (db.query(Activity.distance_m, Activity.total_elevation_gain)
            .filter(Activity.type.in_(RUN_TYPES), Activity.start_date_local >= since).all())
    km = sum((d or 0) for d, _ in rows) / 1000
    return round(sum((g or 0) for _, g in rows) / km, 1) if km >= RECENT_MIN_KM else None
