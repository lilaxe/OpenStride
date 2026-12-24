"""A stored plan as it is displayed: its schedule changes laid over the generated weeks (app.plan.overrides), the
climbing circuits sized by the D+ still missing, and the edits that can be undone."""

import json
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import SavedPlan, SavedPlanVersion
from app.fitness.copying import fast_copy
from app.fitness.laps import EASY_INTENSITIES
from app.plan import overrides as ov, sessions as ss, tuning, urban
from app.plan.intensity import plan_intensity
from app.plan.meta import plan_meta
from app.strength import journal
from app.strength.vertical import CIRCUIT_ID


# --- Update on request and versions ------------------------------------------------------------
def overrides_of(row: SavedPlan) -> dict:
    return ov.normalized(json.loads(row.overrides_json or "null"))


def frozen_tuning(stored: dict):
    """Tuning the stored plan was computed with: its display-time re-rendering (schedule changes, easy-run
    adaptation) follows it, whatever the current tuning is."""
    return tuning.using(((stored.get("plan") or {}).get("tuning") or {}).get("overrides"))


def _fit_work_km(fit: list[dict]) -> float:
    """Km of work of a workout from its export blocks (views stored before `work_km`): reps x sets of
    the blocks other than warm-up, cool-down and easy / recovery parts; a timed block at the middle
    of its pace range."""
    metres = 0.0
    for b in fit:
        if b.get("label") in ("Warm-up", "Cool-down") or b.get("intensity") in EASY_INTENSITIES:
            continue
        mid = (b["pace_fast_s"] + b["pace_slow_s"]) / 2 if b.get("pace_fast_s") and b.get("pace_slow_s") else None
        one = b.get("distance_m") or (b["duration_s"] / mid * 1000 if b.get("duration_s") and mid else 0)
        metres += (b.get("reps") or 1) * (b.get("sets") or 1) * one
    return round(metres / 1000, 1)


def _complete_selections(plan: dict, q_share: float, road=None) -> None:
    """Quality workouts stored without their work target (weeks frozen before it was recorded,
    workouts chosen by hand): the target of the week's quality slot is added, so that every quality
    workout shows the same selection bubble. Size: that of a quality of the same week when one
    has it, otherwise the week's target volume x quality share (5 km / 10 km / half: the goal's share for
    the week's number of runs, as in the generator's week_profile)."""
    for week in plan.get("weeks", []):
        qs = [s for d in week["days"] for s in d["sessions"] if s.get("kind") == "Q"]
        sized = next((s["selection"]["size_km"] for s in qs if (s.get("selection") or {}).get("size_km")), None)
        runs = sum(1 for d in week["days"] for s in d["sessions"] if s.get("kind") in ("E", "Q", "L", "T"))
        share = road.quality_share(runs, q_share) if road else q_share
        size = sized or (round(week["target_km"] * share, 1) if week.get("target_km") else None)
        for s in qs:
            sel = s.get("selection")
            if size is None or (sel and (sel.get("size_km") or sel.get("metric") != "Work km")):
                continue
            work = s.get("work_km") or _fit_work_km(s.get("fit") or [])
            if not work:
                continue
            s["selection"] = {**(sel or {"metric": "Work km", "rules": []}), "value": work,
                              "target": round(ss.work_target(size, s), 1), "size_km": size,
                              "share": ss.work_share(s), "category": s.get("category")}


def displayed(stored: dict, overrides: dict, today: date, db: Session | None = None) -> tuple[dict, list[str]]:
    """Copy of the stored plan with the schedule changes applied (+ notes)."""
    shown = fast_copy(stored)
    with frozen_tuning(stored):
        notes = ov.apply(shown["plan"], overrides, ov.context(shown, today), today)
        _complete_selections(shown["plan"], tuning.get("quality_share", shown["plan"].get("goal")),
                             ov.context(shown)["road"])
    completed = set()
    if db is not None and shown["plan"].get("urban"):
        entries = journal.by_dates(db, today - timedelta(days=today.weekday()), today)
        completed = completed_circuits(entries)
    urban.refresh(shown["plan"], (shown.get("race") or {}).get("event_date"), today, completed)
    if not ov.is_empty(overrides):
        shown["plan"]["meta"] = plan_meta(shown["plan"])
    elif "meta" in shown["plan"] and "intensity" not in shown["plan"]["meta"]:  # stored before the distribution
        shown["plan"]["meta"]["intensity"] = plan_intensity(shown["plan"])
    return shown, notes


def completed_circuits(entries: dict) -> set[str]:
    # A tag can still have no workout id when its sets were entered through the plan.
    return {day for day, logs in entries.items()
            if any((x["session_id"] == CIRCUIT_ID or x.get("done_sets")) and x["done_pct"] != 0 for x in logs)}


def undo_steps(row: SavedPlan, head: SavedPlanVersion) -> list[str | None]:
    """Schedule changes before each edit of today, oldest first. Nothing after an update, a restored version (the
    changes belong to another plan) or on another day (its workouts may have been run since)."""
    kept = json.loads(row.undo_json or "{}")
    return kept["steps"] if kept.get("version") == head.id and kept.get("day") == date.today().isoformat() else []
