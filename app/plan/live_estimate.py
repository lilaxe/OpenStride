"""Success estimate of a draft or saved plan, computed on the selected race's preparation.

- Past weeks of the plan: volume and runs actually run; current week: the larger
  of planned and already run; upcoming weeks: the plan.
- Starting level: today's level (app.fitness.level, calibration included) and planned progression
  over the remaining weeks only: the path already covered is in today's level.
- Share of MAS sustainable today: that of the Analysis tab (app.fitness.race_prediction.share_today), unless set by hand.
- Recent volume and longest run of the history re-read live.
- Quality workouts and sliders (`week_profile`): remaining weeks only, as planned (current week included,
  missed workout of an earlier day too). Past weeks act through today's level: not counted twice.

Without stored inputs (plan saved before this version): estimate stored as is,
until the next workout update.
"""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.fitness.cache import training_history
from app.fitness.history import recent_running
from app.fitness.level import current_level
from app.fitness.race_prediction import share_today
from app.plan.estimate import success_estimate, week_profile
from app.plan.meta import CORE_WEEKS, race_weeks

TAPER_PHASE = "taper"


def _week_km(week: dict, today: date) -> tuple[float, bool]:
    """(km kept, week finished): done if the week is past, otherwise the plan."""
    monday = date.fromisoformat(week["monday"])
    done = week.get("done_km") or 0
    if monday + timedelta(days=7) <= today:
        return done, True
    if monday <= today:
        return max(done, week["target_km"]), False
    return week["target_km"], False


def _longest(weeks: list[dict], today: date) -> float:
    """Longest run of the plan: run (past days) or planned (today and after)."""
    iso = today.isoformat()
    done = [r["distance_km"] for w in weeks for d in w["days"] for r in d.get("done", []) if r["sport"] == "run"]
    planned = [s.get("total_km", 0) for w in weeks for d in w["days"] if d["date"] >= iso
               for s in d["sessions"] if s["kind"] in ("L", "T")]
    return round(max(done + planned, default=0.0), 1)


def plan_estimate(plan: dict, today: date, **inputs) -> dict:
    """Use the same remaining weeks, completed runs and volume in a preview and after saving."""
    weeks = race_weeks(plan)
    if not weeks and plan.get("season_plan"):
        return {"available": False, "reason": "Finish only. This race has no preparation of its own."}
    loading = [w for w in weeks if w["phase"] != TAPER_PHASE and not w.get("recovery_week")][-CORE_WEEKS:]
    core = [_week_km(w, today) for w in loading]
    monday = today - timedelta(days=today.weekday())
    profile = week_profile(plan, monday.isoformat())
    inputs.update(weeks=len(profile), profile=profile,
                  taper_weeks=sum(w["phase"] == TAPER_PHASE for w in weeks) or None,
                  planned_km=round(sum(km for km, _ in core) / len(core)) if core else None,
                  planned_done_weeks=sum(ended for _, ended in core),
                  planned_longest_km=_longest(weeks, today),
                  adjust=int(plan.get("adjust") or 0))
    return success_estimate(**inputs)


def live_estimate(db: Session, stored: dict, today: date) -> dict | None:
    """Estimate of the displayed plan (`stored`, completed runs already attached by attach_done)."""
    estimate = stored.get("estimate")
    inputs = (estimate or {}).get("inputs")
    if not inputs:
        return estimate
    current_vdot = inputs["current_vdot"]
    if (stored.get("level") or {}).get("source") not in ("entered MAS", "VMA saisie"):  # imposed MAS: it sets the level
        level = current_level(db, today)
        current_vdot = level["vdot"] if level else current_vdot
    longest_road = training_history(db, today).get("longest_road_run_km")

    fraction_now = inputs.get("fraction_now")
    if (stored.get("endurance") or {}).get("source") != "set":
        fraction_now = share_today(db, inputs["goal"], today, inputs.get("fraction_end"))["predicted"]

    live = {**inputs,
            "current_vdot": current_vdot,
            "fraction_now": fraction_now,
            "weekly_km": recent_running(db, today)["weekly_km"],
            "longest_road_run_km": longest_road if longest_road is not None else inputs["longest_road_run_km"]}
    out = plan_estimate(stored["plan"], today, **live)
    if "vdot_source" in estimate:
        out["vdot_source"] = estimate["vdot_source"]
    return out
