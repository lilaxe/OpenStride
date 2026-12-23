"""Urban trail runner: easy runs turned into climbing sessions when the week lacks D+, and the three gauges.

A D+ trains three things, each with its own substitute (research note: strength and missing vertical, § 5):
- climbing time: stairs, stair machine or inclined treadmill, counted in the D+ of the week, metre for metre;
- leg endurance: climbing circuit, counted in workouts (app.plan.placement), never in metres;
- braking: descents, stairs walked down, step-downs of the circuit.

The plan adds them by itself when a week lacks D+: nothing to switch on. A climbing means is used only on the weekdays
where the terrain profile (Tuning > Terrain) has it; the session lasts as long as the easy run it replaces. Terrain
not filled in: the lack is read from the D+ of the recent runs, and only the strength is added.
"""

from datetime import date, datetime, time, timedelta

from app.db.models import Activity
from app.fitness.activity_types import RUN_TYPES
from app.plan import sessions as ss
from app.plan import terrain as pt
from app.plan.placement import CIRCUIT_PHASES, TRAIL_ENDURANCE_ID, add_climbing_circuits
from app.strength.vertical import CIRCUIT_ID
from app.workouts.library import b
from app.workouts.render import render_workout

CLIMB_MEANS = ("stair_machine", "treadmill", "stairs")
LABELS = {"stairs": "stairs", "stair_machine": "stair machine", "treadmill": "inclined treadmill"}
# choices of the application [assumption]
BIG_GAP = 0.5  # below this share of the D+: two climbing sessions a week, one after the circuit
WARMUP_MIN, COOLDOWN_MIN = 10, 5
CLIMB_MIN = (15, 40)  # climbing block, shortest and longest
UP_M_H = 720  # easy climb on stairs or a stair machine (60 steps of 20 cm a minute)
HIKE_KMH = 5.0
MIN_INCLINE = 8.0  # treadmill below this slope: not a climbing session


def _profile(profile: dict | None) -> dict | None:
    return None if not profile or pt.is_default(profile) else profile


def means_of_day(profile: dict | None, day: str) -> list[str]:
    """Climbing means the terrain profile gives on that weekday (none with the default profile)."""
    profile = _profile(profile)
    if not profile:
        return []
    has = profile["days"].get(str(date.fromisoformat(day).weekday()), [])
    incline = (profile.get("treadmill") or {}).get("incline_max_pct") or pt.TREADMILL_INCLINE_PCT
    return [m for m in CLIMB_MEANS if m in has and (m != "treadmill" or incline >= MIN_INCLINE)]


def climb_means(profile: dict | None) -> list[dict]:
    """Climbing means of the profile, any weekday, with their D+ per hour (D+ converter of the Strength tab)."""
    has = {m for i in range(7) for m in means_of_day(profile, date(2024, 1, 1 + i).isoformat())}  # 1 Jan 2024: a Monday
    return [{"means": m, "label": LABELS[m], "rate_m_h": round(climb_rate(m, profile))} for m in CLIMB_MEANS if m in has]


def climb_rate(means: str, profile: dict | None) -> float:
    """D+ per hour of climbing block. Stairs: the way down takes its share of the time."""
    if means == "stairs":
        return 1 / (1 / UP_M_H + 1 / pt.DOWN_STAIRS_RATE_M_H)
    if means == "treadmill":
        incline = ((profile or {}).get("treadmill") or {}).get("incline_max_pct") or pt.TREADMILL_INCLINE_PCT
        return pt.treadmill_vertical_m_h(HIKE_KMH, min(incline, pt.TREADMILL_INCLINE_PCT) / 100)
    return UP_M_H


def climb_minutes(easy_s: float) -> int:
    """Climbing block of a session as long as the easy run it replaces, in whole 5 min."""
    block = 5 * round((easy_s / 60 - WARMUP_MIN - COOLDOWN_MIN) / 5)
    return int(min(max(block, CLIMB_MIN[0]), CLIMB_MIN[1]))


def climb_gain(means: str, minutes: int, profile: dict | None) -> int:
    """D+ of a block, whole flights when the height of the stairs is known."""
    gain = minutes / 60 * climb_rate(means, profile)
    height = (profile or {}).get("stairs_height_m")
    if means == "stairs" and height:
        gain = max(1, round(gain / height)) * height
    return int(round(gain, -1))


def session(means: str, easy_s: float, vdot: float, profile: dict | None, after_circuit: bool = False) -> dict:
    """Climbing session replacing an easy run of `easy_s` seconds."""
    minutes = climb_minutes(easy_s)
    gain = climb_gain(means, minutes, profile)
    height = (profile or {}).get("stairs_height_m")
    if means == "stairs":
        how = "Climb at an easy effort, walk down"
        how += f": about {max(1, round(gain / height))} climbs of your {height:g} m stairs." if height else " and start again."
    elif means == "treadmill":
        incline = ((profile or {}).get("treadmill") or {}).get("incline_max_pct") or pt.TREADMILL_INCLINE_PCT
        how = f"Walk fast at {min(incline, pt.TREADMILL_INCLINE_PCT):g} %, about {HIKE_KMH:g} km/h, without holding the rails."
    else:
        how = "About 60 steps a minute, without leaning on the rails."
    text = f"{how} Effort where you can still talk. About {gain} m D+, counted in the week."
    if after_circuit:
        text = "After the climbing circuit of the day, on tired legs. " + text
    w = render_workout({"id": f"climb-{means}", "name": f"Climbing: {LABELS[means]}", "category": "Endurance",
                        "description": text,
                        "blocks": [b("easy", s=WARMUP_MIN * 60, rpe="1-2", label="Warm-up"),
                                   b("power_hike", s=minutes * 60, label=LABELS[means].capitalize()),
                                   b("easy", s=COOLDOWN_MIN * 60, rpe="1-2", label="Cool-down")]}, vdot)
    view = ss.session_view("E", w, vdot)
    if means != "treadmill":  # no distance on stairs: the km are those of the warm-up and cool-down
        for item in view["flow"]:
            if item["type"] == "work":
                view["total_km"] = round(view["total_km"] - item["km"], 1)
                item["km"] = 0
        view["work_km"] = 0.0
        view["total_text"] = f"≈ {round(view['total_s'] / 60)} min"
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


def add_climbing(weeks: list[dict], profile: dict | None, vdot: float, today: date) -> int:
    """Turn easy runs into climbing sessions: one in a week under 80 % of its D+, two under 50 % (one of them after the
    circuit of the week). Upcoming days with a means only, never next to a long run. Changes the weeks in place and
    returns the number of sessions."""
    profile, count = _profile(profile), 0
    if not profile:
        return 0
    for before, w in zip([None, *weeks], weeks, strict=False):
        if not _eligible(w):
            continue
        cov = w["vertical"]["coverage"]
        sessions = [(i, d, s) for i, d in enumerate(w["days"]) for s in d["sessions"]]
        wanted = 0 if cov >= pt.COVERAGE_ALERT else 2 if cov < BIG_GAP else 1
        longs = {i for i, _, s in sessions if s["kind"] == "L"}
        if before and any(s["kind"] in ("L", "R") for s in before["days"][-1]["sessions"]):
            longs.add(-1)  # Monday after a long Sunday: recovery run kept
        circuit = {i for i, _, s in sessions if s["kind"] == "S" and s["id"] == CIRCUIT_ID}
        free = [(i, d, s) for i, d, s in sessions
                if s["kind"] == "E" and s.get("total_s") and d["date"] >= today.isoformat()
                and i + 1 not in longs and i - 1 not in longs and means_of_day(profile, d["date"])]
        free.sort(key=lambda x: ((x[0] not in circuit) if cov < BIG_GAP else (x[0] in circuit), -x[2]["total_s"], x[0]))
        used: set[str] = set()
        for i, d, s in free[:wanted]:
            minutes = climb_minutes(s["total_s"])
            options = sorted(means_of_day(profile, d["date"]), key=lambda m: -climb_gain(m, minutes, profile))
            # second session of the week: stairs when the day has them, for their descent
            means = "stairs" if used and "stairs" not in used and "stairs" in options else options[0]
            used.add(means)
            view = session(means, s["total_s"], vdot, profile, i in circuit)
            s.clear()
            s.update(view)
            count += 1
        if used:
            w.update(ss.week_totals(d["sessions"] for d in w["days"]))
    return count


def _descent_placed(w: dict, profile: dict) -> float:
    total = 0.0
    for d in w["days"]:
        for s in d["sessions"]:
            if s.get("descent_m") is not None:
                total += s["descent_m"]
            elif s["kind"] == "E" and pt.has_long_means(profile, date.fromisoformat(d["date"]).weekday()):
                total += s.get("total_s", 0) / 3600 * pt.EASY_OUTING_M_H
    return total


def gauges(weeks: list[dict], profile: dict | None, gain_per_km: float | None = None) -> dict | None:
    """The three loads over the build and specific weeks (recovery weeks left out): share of the D+ placed, weeks
    with a leg-endurance workout, share of the D- placed, and the D+ asked and placed in an average week."""
    profile = _profile(profile)
    kept = [w for w in weeks if w["phase"] in CIRCUIT_PHASES and not w.get("recovery_week") and not w.get("race_week")
            and "placed_m" in (w.get("vertical") or {})]
    if not kept:
        return None
    gain = sum(w["vertical"]["gain_m"] for w in kept)
    descent = sum(w["vertical"].get("descent_m") or 0 for w in kept)
    strong = sum(1 for w in kept if any(s["kind"] == "S" and s["id"] in (CIRCUIT_ID, TRAIL_ENDURANCE_ID)
                                        for d in w["days"] for s in d["sessions"]))
    down = sum(_descent_placed(w, profile) if profile else w["planned_km"] * (gain_per_km or 0) for w in kept)
    placed = sum(w["vertical"]["placed_m"] for w in kept)
    return {"climb": round(placed / gain, 2) if gain else None,
            "asked_m_week": int(round(gain / len(kept), -1)), "placed_m_week": int(round(placed / len(kept), -1)),
            "strength": {"weeks": strong, "of": len(kept)},
            "descent": round(down / descent, 2) if descent else None}


def summary(weeks: list[dict], profile: dict | None, gain_per_km: float | None) -> dict | None:
    """What the plan shows: the gauges, and the number of circuits and climbing sessions it added."""
    g = gauges(weeks, profile, gain_per_km)
    if not g:
        return None
    sessions = [s for w in weeks for d in w["days"] for s in d["sessions"]]
    return {"gauges": g, "circuits": sum(1 for s in sessions if s.get("id") == CIRCUIT_ID),
            "climbs": sum(1 for s in sessions if s.get("climb")), "estimated": _profile(profile) is None}


def compose(weeks: list[dict], profile: dict | None, race_date: date | None, vdot: float, today: date,
            gain_per_km: float | None = None) -> tuple[dict, dict] | None:
    """Everything a trail plan adds for the D+ its weeks lack: circuits, then climbing sessions. Returns the coverage
    (climbing sessions included) and the summary; None when the lack cannot be known."""
    if not pt.coverage(weeks, profile, race_date, gain_per_km):
        return None
    add_climbing_circuits(weeks, pt.COVERAGE_ALERT)
    add_climbing(weeks, profile, vdot, today)
    return pt.coverage(weeks, profile, race_date, gain_per_km), summary(weeks, profile, gain_per_km)


def refresh(plan: dict, race_date: str | None) -> None:
    """Coverage and gauges read again from the workouts displayed, after schedule changes."""
    if not plan.get("urban"):
        return
    meta = plan.get("meta") or {}
    profile, ratio = meta.get("terrain"), meta.get("recent_gain_per_km")
    cov = pt.coverage(plan["weeks"], profile, date.fromisoformat(race_date) if race_date else None, ratio)
    if cov and plan.get("vertical_coverage") and not plan.get("season_plan"):
        plan["vertical_coverage"] = cov
    plan["urban"] = summary(plan["weeks"], profile, ratio)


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
