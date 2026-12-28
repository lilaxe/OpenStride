"""D+ of a trail week in three parts: runs and climbing sessions, strength (energy equivalent), what is missing.

Planned: the D+ the terrain allows (`placed_m`, app.plan.terrain) and the strength workouts of the week. Done: the runs,
the D+ entered on other activities (stairs, treadmill), and the strength logged, in the part entered (`done_pct`).
The coverage of the plan (80 % rule) still reads the runs alone: strength costs the same energy, it is not D+.
"""

from app.strength import vertical as sv
from app.strength.library import SESSIONS

LIBRARY_EQUIV_M = {s["id"]: sum(sv.dose_equiv_m(ex, dose) for ex, dose in s["items"]) for s in SESSIONS}


def session_equiv(s: dict) -> int:
    """D+ equivalent of a planned strength workout, in metres: its own dose, else the one of the library."""
    return s.get("equiv_m") or LIBRARY_EQUIV_M.get(s.get("id"), 0)


def _strength(sessions: list[dict]) -> list[dict]:
    return [s for s in sessions if s.get("kind") == "S"]


def _logged_equiv(entry: dict, day: list[dict], week: list[dict]) -> float:
    """D+ equivalent of a workout of the strength log. The planned workout of the same id gives its dose; an activity
    tagged as strength without saying which one counts as the workout of its day."""
    sid = entry.get("session_id")
    if sid:
        planned = next((s for s in [*day, *week] if s["id"] == sid), None)
    else:
        planned = max(day, key=session_equiv, default=None) if entry.get("activity_id") else None
    if entry.get("done_equiv_m") is not None:
        return entry["done_equiv_m"]
    if entry.get("done_sets"):  # earlier logs saved the sets but rounded up small percentages
        return sv.sets_equiv_m(entry["done_sets"])
    full = session_equiv(planned) if planned else LIBRARY_EQUIV_M.get(sid, 0)
    return full * (100 if entry.get("done_pct") is None else entry["done_pct"]) / 100


def _logged_climb(entry: dict, day: list[dict], week: list[dict]) -> float:
    """D+ climbed on the stairs that stand in for the strength, ticked by hand (an activity brings its own D+)."""
    planned = next((s for s in [*day, *week] if s["id"] == entry.get("session_id") and s.get("climb")), None)
    if not planned or entry.get("activity_id") is not None:
        return 0
    return planned["gain_m"] * (100 if entry.get("done_pct") is None else entry["done_pct"]) / 100


def _day_entries(day: dict):
    """Manual and named logs have first claim on a workout. Never infer a second completion from a tag."""
    planned = _strength(day["sessions"])
    entries = day.get("strength_done") or []
    manual = {e["session_id"] for e in entries if e.get("session_id") and e.get("activity_id") is None}
    claimed = {e["session_id"] for e in entries if e.get("session_id")}
    default = max(planned, key=session_equiv, default=None)
    for entry in entries:
        sid = entry.get("session_id")
        if entry.get("activity_id") is not None:
            if sid in manual:
                continue
            if not sid and default:
                if default["id"] in claimed:
                    continue
                claimed.add(default["id"])
        yield entry, planned


def _parts(asked: float, runs: float, strength: float) -> dict:
    runs, strength = round(runs), round(strength)
    return {"runs_m": runs, "strength_m": strength, "missing_m": max(round(asked) - runs - strength, 0)}


def week_parts(week: dict, climbed_m: float | None, today: str) -> dict | None:
    """{"asked_m", "planned": parts | None, "done": parts | None} of a week with a D+ target. `planned`: None when the
    D+ the terrain allows is unknown; `done`: from the first run or strength workout of the week, or once it is over.
    `climbed_m`: D+ done outside strength."""
    v = week.get("vertical") or {}
    asked = v.get("gain_m")
    if not asked:
        return None
    sessions = _strength([s for d in week["days"] for s in d["sessions"]])
    planned = (_parts(asked, v["placed_m"], sum(session_equiv(s) for s in sessions)) if v.get("placed_m") is not None else None)
    logged = [pair for d in week["days"] for pair in _day_entries(d)]
    strength = sum(_logged_equiv(e, day, sessions) for e, day in logged)
    climbed_m = (climbed_m or 0) + sum(_logged_climb(e, day, sessions) for e, day in logged)
    started = climbed_m or logged or week["days"][-1]["date"] < today
    return {"asked_m": round(asked), "planned": planned, "done": _parts(asked, climbed_m, strength) if started else None}
