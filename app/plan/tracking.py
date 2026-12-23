"""Planned vs done tracking, workout by workout.

Each planned running workout (easy run, quality, long run, test race) of a past day or of today is
paired with the run actually done, then given a status: done, partial, missed (or pending for today).
A run of the adjacent day counts for a workout whose own day has none (a workout done a day early or
late). A quality workout is measured on its km at pace (its reps, read from the watch laps):
warm-up, recoveries and cool-down vary from one day to the next and do not count; without laps,
on its total km. From the statuses: adherence per week and over the plan (workouts done, km done
within the plan). Strength and cycling are not tracked.
Trail (V2-3.8): a session with a D+ (or D-) target compares it with the run's D+ (recorded, else entered by
hand) and D-; VERTICAL_SHORT or more below the target is reported. Trail weeks sum the D+ / D- of their runs.
Road weeks (goal of the week's preparation not a trail one): a run with more than EFFORT_GAIN_MIN_M of D+ counts in km-effort, its distance plus
1 km per EFFORT_M_PER_KM of D+ (effort_km, set by app.plan.service.attach_done), for the workout status, the km
done in the week and the credited long run; paces stay on the distance.

Display layer only, recomputed at each display: nothing is stored in the plan.
"""

from collections.abc import Callable
from datetime import date

from app.fitness.laps import pace_km, planned_efforts, planned_pace_km

RUNNING_KINDS = ("E", "Q", "L", "T")
PACE_KINDS = ("Q",)  # workouts measured on their km at pace when the laps are available
DONE_RATIO = 0.75  # at least this share of the planned km: done
PARTIAL_RATIO = 0.25  # between PARTIAL_RATIO and DONE_RATIO: partial; below: the workout is missed
DAY_TOLERANCE = 1  # a run of the day before or after can stand in for a workout
MATCH_RATIO = (0.5, 2.0)  # size (done km / planned km) acceptable for a run of an adjacent day
RECENT_WEEKS = 4  # weeks of the "recent" adherence of the plan
VERTICAL_SHORT = 0.2  # D+ / D- at least 20 % below the target: reported
EFFORT_GAIN_MIN_M = 200  # road week: up to this D+, rolling terrain counted as flat [assumption]
EFFORT_M_PER_KM = 100  # beyond it, the whole D+ adds 1 km per 100 m (km-effort) [assumption]


def effort_km(run: dict) -> float:
    """Km-effort of a run of a road week: its distance, plus 1 km per EFFORT_M_PER_KM of D+ when its D+ is above
    EFFORT_GAIN_MIN_M (a trail run in the mountains counts more than its distance, a rolling run does not)."""
    gain = run.get("gain_m") or 0
    return round(run["distance_km"] + (gain / EFFORT_M_PER_KM if gain > EFFORT_GAIN_MIN_M else 0), 1)


def run_km(run: dict) -> float:
    """Km a done run counts for: its km-effort in a road week (attach_done), its distance otherwise."""
    return run.get("effort_km", run["distance_km"])


def _vertical_gap(planned: float | None, done: float | None) -> dict | None:
    """{"planned_m", "done_m", "delta_pct", "short"} of a D+ / D- target, None without both values."""
    if not planned or done is None:
        return None
    ratio = done / planned
    return {"planned_m": round(planned), "done_m": round(done), "delta_pct": round((ratio - 1) * 100),
            "short": ratio <= 1 - VERTICAL_SHORT}


def session_vertical(session: dict, run: dict) -> dict | None:
    """D+ / D- of a run against the targets of its session: {"gain": gap, "descent": gap}, None without target.
    Treadmill or stair machine: a recorded 0 m means "not recorded" (only a D+ entered in the feedback counts)."""
    if session.get("means") in ("treadmill", "stair_machine") and not run.get("gain_m"):
        return None
    out = {k: gap for k, gap in (("gain", _vertical_gap(session.get("gain_m"), run.get("gain_m"))),
                                 ("descent", _vertical_gap(session.get("descent_m"), run.get("descent_m")))) if gap}
    return out or None


def week_vertical(runs: list[dict], target: dict) -> dict:
    """D+ / D- done by the runs of a trail week, with their gap to the week targets (gaps only when known)."""
    gains = [r["gain_m"] for r in runs if r.get("gain_m") is not None]
    descents = [r["descent_m"] for r in runs if r.get("descent_m") is not None]
    out = {"gain_m": round(sum(gains)) if gains else None, "descent_m": round(sum(descents)) if descents else None}
    for key, field in (("gain", "gain_m"), ("descent", "descent_m")):
        if (gap := _vertical_gap(target.get(field), out[field])) is not None:
            out[key] = gap
    return out


def _pairs(planned: list[dict], runs: list[dict], max_gap: int, ratio_range: tuple[float, float]) -> None:
    """Pair planned workouts and unmatched runs, the closest in km first (greedy)."""
    candidates = []
    for i, p in enumerate(planned):
        if p["run"] is not None:
            continue
        for j, r in enumerate(runs):
            if r["used"] or abs((r["date"] - p["date"]).days) > max_gap:
                continue
            ratio = r["km"] / p["km"] if p["km"] else 0.0
            if not ratio_range[0] <= ratio <= ratio_range[1]:
                continue
            candidates.append((abs(1 - ratio), abs((r["date"] - p["date"]).days), i, j))
    for _, _, i, j in sorted(candidates):
        if planned[i]["run"] is None and not runs[j]["used"]:
            planned[i]["run"] = runs[j]
            runs[j]["used"] = True


def _status(ratio: float) -> str:
    return "done" if ratio >= DONE_RATIO else "partial" if ratio >= PARTIAL_RATIO else "missed"


def _measure(p: dict, laps_for: Callable[[int], list[dict] | None] | None) -> None:
    """Km planned and done that count for a paired or missed workout (`p["planned_km"]`,
    `p["done_km"]`): km at pace for a quality workout whose laps are readable, total km otherwise."""
    s, run = p["session"], p["run"]
    p["planned_km"], p["done_km"], p["pace"] = p["km"], run["km"] if run else 0.0, None
    if s["kind"] not in PACE_KINDS:
        return
    planned = planned_efforts(s.get("fit") or [])
    target_km = planned_pace_km(planned)
    p["by_effort"] = bool(planned) and not target_km  # hill repeats: no pace to compare with
    if not target_km or laps_for is None:
        return
    if run is None:
        p["planned_km"] = target_km
        return
    laps = laps_for(run["item"]["id"])
    if not laps:
        return
    p["pace"] = pace_km(laps, planned)
    p["planned_km"], p["done_km"] = target_km, p["pace"]["done_km"]


def attach_tracking(plan: dict, today: date, laps_for: Callable[[int], list[dict] | None] | None = None) -> None:
    """Adds `tracking` to each planned running workout up to today, `adherence` to each week and to
    the plan (needs attach_done first). `laps_for(activity_id)`: watch laps of a run, None if
    unavailable; without it, every workout is measured on its total km."""
    planned, runs = [], []
    for w in plan["weeks"]:
        for d in w["days"]:
            day = date.fromisoformat(d["date"])
            if day > today:
                continue
            for s in d["sessions"]:
                if s["kind"] in RUNNING_KINDS and s.get("total_km"):
                    planned.append({"date": day, "km": s["total_km"], "session": s, "week": w, "run": None})
            for r in d.get("done", []):
                if r["sport"] == "run" and r["distance_km"]:
                    runs.append({"date": day, "km": run_km(r), "item": r, "used": False})
    if not planned:
        return

    _pairs(planned, runs, 0, (0.0, float("inf")))  # same day first
    _pairs(planned, runs, DAY_TOLERANCE, MATCH_RATIO)  # then the neighbouring days
    for p in planned:  # a run far too short does not count for the workout
        run = p["run"]
        if run and run["km"] / p["km"] < PARTIAL_RATIO:
            run["used"] = False
            p["run"] = None

    for p in planned:
        s, run = p["session"], p["run"]
        _measure(p, laps_for)
        if run is None:
            if p["date"] == today:
                s["tracking"] = {"status": "pending", "planned_km": s["total_km"]}
            else:
                s["tracking"] = {"status": "missed", "planned_km": s["total_km"]}
            continue
        ratio = p["done_km"] / p["planned_km"]
        item = run["item"]
        status = _status(ratio)
        if status == "missed":  # run long enough, but too few km at pace: not a missed workout
            status = "partial"
        tracking = {
            "status": status,
            "planned_km": s["total_km"],
            "done_km": run["km"],
            "delta_pct": round((ratio - 1) * 100),
            "run_id": item["id"],
            "moved_days": (run["date"] - p["date"]).days,
        }
        if "effort_km" in item:  # road week, run with D+: counted in km-effort
            tracking["effort"] = {"distance_km": item["distance_km"], "gain_m": item["gain_m"]}
        if p["pace"] is not None:  # quality workout measured on its reps
            tracking["at_pace"] = {"planned_km": round(p["planned_km"], 1), "done_km": round(p["done_km"], 1)}
            if p["pace"]["pace_delta_s"] is not None:
                tracking["pace_delta_s"] = p["pace"]["pace_delta_s"]
        elif s.get("total_s") and item.get("moving_time_s") and not s.get("climb") and not p.get("by_effort"):  # no pace on a climb
            tracking["pace_delta_s"] = round(item["moving_time_s"] / item["distance_km"] - s["total_s"] / s["total_km"])
        if (vertical := session_vertical(s, item)) is not None:
            tracking["vertical"] = vertical
        s["tracking"] = tracking

    weeks: dict[str, list[dict]] = {}
    for p in planned:
        weeks.setdefault(p["week"]["monday"], []).append(p)
    for w in plan["weeks"]:
        w["adherence"] = _adherence(weeks.get(w["monday"], []))
    scored = [w for w in plan["weeks"] if w["adherence"]["count"]]
    recent = scored[-RECENT_WEEKS:]
    plan["adherence"] = {
        **_adherence([p for w in scored for p in weeks[w["monday"]]]),
        "recent": _adherence([p for w in recent for p in weeks[w["monday"]]]),
        "recent_weeks": len(recent),
    }


def _adherence(items: list[dict]) -> dict:
    """Workouts done / partial / missed (today's pending ones excluded) and km done within the plan
    (per workout, at most the planned km: a longer run does not make up for a missed one; km at
    pace for a quality workout measured on its reps)."""
    scored = [p for p in items if p["session"]["tracking"]["status"] != "pending"]
    done = sum(p["session"]["tracking"]["status"] == "done" for p in scored)
    partial = sum(p["session"]["tracking"]["status"] == "partial" for p in scored)
    planned_km = sum(p["planned_km"] for p in scored)
    done_km = sum(min(p["done_km"], p["planned_km"]) for p in scored)
    return {
        "count": len(scored), "done": done, "partial": partial, "missed": len(scored) - done - partial,
        "planned_km": round(planned_km, 1), "done_km": round(done_km, 1),
        "km_pct": round(100 * done_km / planned_km) if planned_km else None,
    }


def clear(plan: dict) -> None:
    """Removes the tracking fields (before a plan is stored)."""
    plan.pop("adherence", None)
    for w in plan["weeks"]:
        w.pop("adherence", None)
        for d in w["days"]:
            for s in d["sessions"]:
                s.pop("tracking", None)

