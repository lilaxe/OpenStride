"""Planned vs done tracking, workout by workout.

Each planned running workout (easy run, quality, long run, test race) of a past day or of today is
paired with the run actually done, then given a status: done, partial, missed (or pending for today).
A run of the adjacent day counts for a workout whose own day has none (a workout done a day early or
late). From the statuses: adherence per week and over the plan (workouts done, km done within the
plan). Strength and cycling are not tracked.

Display layer only, recomputed at each display: nothing is stored in the plan.
"""

from datetime import date

RUNNING_KINDS = ("E", "Q", "L", "T")
DONE_RATIO = 0.75  # at least this share of the planned km: done
PARTIAL_RATIO = 0.25  # between PARTIAL_RATIO and DONE_RATIO: partial; below: the workout is missed
DAY_TOLERANCE = 1  # a run of the day before or after can stand in for a workout
MATCH_RATIO = (0.5, 2.0)  # size (done km / planned km) acceptable for a run of an adjacent day
RECENT_WEEKS = 4  # weeks of the "recent" adherence of the plan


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


def attach_tracking(plan: dict, today: date) -> None:
    """Adds `tracking` to each planned running workout up to today, `adherence` to each week and to the plan (needs attach_done first)."""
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
                    runs.append({"date": day, "km": r["distance_km"], "item": r, "used": False})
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
        if run is None:
            if p["date"] == today:
                s["tracking"] = {"status": "pending", "planned_km": s["total_km"]}
            else:
                s["tracking"] = {"status": "missed", "planned_km": s["total_km"]}
            continue
        ratio = run["km"] / p["km"]
        item = run["item"]
        tracking = {
            "status": _status(ratio),
            "planned_km": s["total_km"],
            "done_km": run["km"],
            "delta_pct": round((ratio - 1) * 100),
            "run_id": item["id"],
            "moved_days": (run["date"] - p["date"]).days,
        }
        if s.get("total_s") and item.get("moving_time_s"):
            tracking["pace_delta_s"] = round(item["moving_time_s"] / run["km"] - s["total_s"] / s["total_km"])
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
    (per workout, at most the planned km: a longer run does not make up for a missed one)."""
    scored = [p for p in items if p["session"]["tracking"]["status"] != "pending"]
    done = sum(p["session"]["tracking"]["status"] == "done" for p in scored)
    partial = sum(p["session"]["tracking"]["status"] == "partial" for p in scored)
    planned_km = sum(p["km"] for p in scored)
    done_km = sum(min(p["run"]["km"], p["km"]) for p in scored if p["run"])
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

