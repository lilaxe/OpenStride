"""Settings of a saved plan changed from the Plan tab: intensity slider, runs per week from a week on, week of its own,
"unwell" mode, realignment after missed workouts. Each one recomputes the upcoming weeks (app.plan.saved.apply_update)."""

import json
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import SavedPlan
from app.plan.saved_options import with_runs
from app.plan.saved_progress import kept_weeks
from app.plan.saved import set_param_adjust, set_param_runs_changes, apply_update


def set_adjust(db: Session, plan_id: int, level: int, today: date | None = None) -> dict | None:
    """Intensity slider of the plan (-2..+2, see app.plan.feedback): stored in its settings,
    upcoming weeks are recomputed (new version if the plan changes). None if the plan
    does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    previous = int(json.loads(row.params_json).get("adjust") or 0)
    set_param_adjust(row, max(-2, min(2, int(level))))
    db.commit()
    result = apply_update(db, plan_id, today=today, keep=())
    if result is not None and not result.get("possible", True):
        set_param_adjust(row, previous)  # plan not recomputable: the slider stays that of the displayed plan
        db.commit()
    return result


def set_runs_from(db: Session, plan_id: int, monday: str, runs: int, today: date | None = None) -> str | dict | None:
    """Number of workouts per week from the week of Monday `monday` (ISO): replaces the
    changes of this week and the following ones, then recomputes the plan (new version if it
    changes). Return the update result, a message if the request is refused, None if
    the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    plan = json.loads(row.payload_json)["plan"]
    mondays = [w["monday"] for w in plan["weeks"]]
    if monday not in mondays:
        return "Week outside the plan."
    if monday < current_monday:
        return "Past week: its number of workouts no longer changes."
    params = json.loads(row.params_json)
    previous = list(params.get("runs_changes") or [])
    set_param_runs_changes(row, with_runs(previous, params, plan, monday, runs))
    db.commit()
    result = apply_update(db, plan_id, today=today, keep={m for m in kept_weeks(plan) if m < monday})
    if result is not None and not result.get("possible", True):
        set_param_runs_changes(row, previous)  # plan not recomputable: previous setting
        db.commit()
    return result


def _still_kept(row: SavedPlan, before: dict, after: dict) -> set[str]:
    """Weeks left out of the updates that stay so after a change of the settings: a setting asked for a week, or for the
    whole plan, applies to it."""
    if any(before.get(k) != after.get(k) for k in ("quality_delta", "shift_weeks")):
        return set()
    old, new = ({(k, m, v) for k in ("week_adjust", "recovery_weeks") for m, v in (p.get(k) or {}).items()} for p in (before, after))
    return kept_weeks(json.loads(row.payload_json)["plan"]) - {monday for _, monday, _ in old ^ new}


def _update_params(db: Session, plan_id: int, mutate, today: date | None = None) -> dict | None:
    """Change the plan settings (`mutate(params)` in place), then recompute the upcoming weeks
    (new version if the plan changes); previous settings restored if the plan is no longer computable.
    None if the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    previous = row.params_json
    params = json.loads(previous)
    mutate(params)
    row.params_json = json.dumps(params)
    db.commit()
    result = apply_update(db, plan_id, today=today, keep=_still_kept(row, json.loads(previous), params))
    if result is not None and not result.get("possible", True):
        row.params_json = previous
        db.commit()
    return result


def _upcoming_monday(db: Session, plan_id: int, monday: str, today: date | None) -> str | None:
    """Message if `monday` is not a current or upcoming week of the plan, otherwise None."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    today = today or date.today()
    current_monday = (today - timedelta(days=today.weekday())).isoformat()
    if monday not in {w["monday"] for w in json.loads(row.payload_json)["plan"]["weeks"]}:
        return "Week outside the plan."
    if monday < current_monday:
        return "Past week: it no longer changes."
    return None


def set_week_settings(db: Session, plan_id: int, monday: str, adjust: int | None = None,
                      recovery: bool | None = None, *, clear_adjust: bool = False,
                      clear_recovery: bool = False, today: date | None = None) -> str | dict | None:
    """Settings of a current or upcoming week: own intensity slider (-2..+2, instead
    of the plan's) and recovery week imposed (True) or removed (False), even against the
    structure. `clear_*`: the week goes back to the plan setting. Return the update
    result, a message if the request is refused, None if the plan does not exist."""
    if db.get(SavedPlan, plan_id) is None:
        return None
    problem = _upcoming_monday(db, plan_id, monday, today)
    if problem:
        return problem

    def mutate(params: dict) -> None:
        for key, value, clear in (("week_adjust", adjust, clear_adjust), ("recovery_weeks", recovery, clear_recovery)):
            values = dict(params.get(key) or {})
            if clear:
                values.pop(monday, None)
            elif value is not None:
                values[monday] = max(-2, min(2, int(value))) if key == "week_adjust" else bool(value)
            if values:
                params[key] = values
            else:
                params.pop(key, None)

    return _update_params(db, plan_id, mutate, today)


def set_unwell(db: Session, plan_id: int, level: int, days: int, today: date | None = None) -> dict | None:
    """"Unwell" mode (Runna): slider `level` (-1 / -2) on the weeks covering the next
    `days` days, then automatic return to the plan slider (the following weeks are not
    touched). `level` 0: mode removed, weeks returned to the plan slider."""
    today = today or date.today()

    def mutate(params: dict) -> None:
        week_adjust = dict(params.get("week_adjust") or {})
        for monday in (params.get("unwell") or {}).get("weeks", []):  # previous mode removed
            week_adjust.pop(monday, None)
        params.pop("unwell", None)
        if level:
            until = today + timedelta(days=max(1, days) - 1)
            monday = today - timedelta(days=today.weekday())
            weeks = []
            while monday <= until:
                week_adjust[monday.isoformat()] = max(-2, min(-1, int(level)))
                weeks.append(monday.isoformat())
                monday += timedelta(weeks=1)
            params["unwell"] = {"level": int(level), "from": today.isoformat(), "until": until.isoformat(), "weeks": weeks}
        if week_adjust:
            params["week_adjust"] = week_adjust
        else:
            params.pop("week_adjust", None)

    return _update_params(db, plan_id, mutate, today)


def realign(db: Session, plan_id: int, action: str, today: date | None = None) -> dict | None:
    """Return after missed workouts (Runna), for the current week:
    - "skip": missed workouts left aside, plan unchanged;
    - "shift": the week takes over the content of the previous one, and so on until the
      next recovery week (see build_plan, `shift_weeks`);
    - "soft": plan unchanged, current week at -1.
    In all cases, the offer is no longer made for this week."""
    today = today or date.today()
    monday = (today - timedelta(days=today.weekday())).isoformat()

    def mutate(params: dict) -> None:
        params["realign_dismissed"] = monday
        if action == "shift":
            params["shift_weeks"] = sorted(set(params.get("shift_weeks") or []) | {monday})
        elif action == "soft":
            params["week_adjust"] = {**(params.get("week_adjust") or {}), monday: -1}

    return _update_params(db, plan_id, mutate, today)


def set_quality_delta(db: Session, plan_id: int, delta: int, today: date | None = None) -> dict | None:
    """Number of quality workouts of the upcoming weeks: -2 none, -1 one, 0 two (normal),
    +1 three; past weeks stay frozen."""
    def mutate(params: dict) -> None:
        if delta:
            params["quality_delta"] = max(-2, min(1, int(delta)))
        else:
            params.pop("quality_delta", None)

    return _update_params(db, plan_id, mutate, today)
