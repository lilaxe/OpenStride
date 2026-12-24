"""Schedule changes of a saved plan made by the runner: days, extra workouts, deletions, double threshold, template layout,
and their undo. Stored apart from the generated weeks (app.plan.overrides)."""

import json
from datetime import date

from sqlalchemy.orm import Session

from app.db.models import SavedPlan
from app.plan import double_threshold, overrides as ov, versions
from app.plan.saved_view import displayed, frozen_tuning, overrides_of, undo_steps


# --- Schedule edits ----------------------------------------------------------------
UNDO_MAX = 20  # edits that can be undone


def undo(db: Session, plan_id: int) -> bool | None:
    """Schedule changes as they were before the last edit; False when there is nothing to undo, None without a plan."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return None
    head = versions.head(db, row)
    steps = undo_steps(row, head)
    if not steps:
        return False
    row.overrides_json = head.overrides_json = steps.pop()
    row.undo_json = json.dumps({"day": date.today().isoformat(), "version": head.id, "steps": steps})
    db.commit()
    return True


def _save_overrides(db: Session, row: SavedPlan, data: dict) -> None:
    """Schedule changes stored in the plan and in its current version; those before are kept for `undo`."""
    text = None if ov.is_empty(data) else json.dumps(data)
    head = versions.head(db, row)
    if text != row.overrides_json:
        steps = [*undo_steps(row, head), row.overrides_json][-UNDO_MAX:]
        row.undo_json = json.dumps({"day": date.today().isoformat(), "version": head.id, "steps": steps})
    row.overrides_json = head.overrides_json = text
    db.commit()


def _plan_dates(stored: dict) -> set[str]:
    return {d["date"] for w in stored["plan"]["weeks"] for d in w["days"]}


def set_overrides(db: Session, plan_id: int, changes: dict[str, dict | None], today: date | None = None,
                  extra: dict[str, list[dict]] | None = None, removed: dict[str, list[str]] | None = None,
                  restore: list[str] | tuple = ()) -> str | None:
    """Store day changes (date -> value, None = back to the plan), extra
    workouts (date -> list, empty = removed), deleted plan workouts (date ->
    types, empty = restored) and days given back to the plan (`restore`, see overrides.merged); return the reason
    for a refusal, None if done. Non-existent plan: KeyError."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        raise KeyError(plan_id)
    today = today or date.today()
    stored = json.loads(row.payload_json)
    ctx = ov.context(stored, today)
    plan_dates = _plan_dates(stored)
    moved_in = ov.moved_in_dates(overrides_of(row), today)
    for day, value in [*changes.items(), *((d, None) for d in restore)]:
        problem = "another sport is added to a day, it does not replace its workout" if value and value["kind"] == "O" else (
            ov.edit_problem(day, value, plan_dates, ctx["race_date"], today, moved_in, ctx["races"])) or ov.break_problem(day, value, ctx["break"])
        if problem:
            return f"{day} : {problem}"
    for day, values in (extra or {}).items():
        problem = ov.extra_problem(day, values, plan_dates, ctx["race_date"], today, moved_in, ctx["races"]) or next(
            (p for v in values if (p := ov.break_problem(day, v, ctx["break"]))), None)
        if problem:
            return f"{day} : {problem}"
    for day, kinds in (removed or {}).items():
        problem = ov.removed_problem(day, kinds, plan_dates, ctx["race_date"], today, ctx["races"])
        if problem:
            return f"{day} : {problem}"
    with frozen_tuning(stored):
        merged = ov.merged(overrides_of(row), changes, stored["plan"], ctx, extra, removed, restore)
    _save_overrides(db, row, merged)
    return None


def set_double_threshold(db: Session, plan_id: int, day: str, on: bool, today: date | None = None) -> tuple[str | None, list[str]]:
    """Add (on) or remove a double threshold day (app.plan.double_threshold); return the reason for a
    refusal (None if done) and the notes on what was adapted. Non-existent plan: KeyError."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        raise KeyError(plan_id)
    today = today or date.today()
    data = overrides_of(row)
    if not on:
        set_days, extra = double_threshold.removal(data, day)
        if not set_days and not extra:
            return "no double threshold on that day", []
        if day < today.isoformat():
            return "past day: not editable", []
        return set_overrides(db, plan_id, set_days, today, extra=extra), []
    stored = json.loads(row.payload_json)
    shown, _ = displayed(stored, data, today, db)
    problem = double_threshold.problem(shown["plan"], data, day, today, ov.context(stored)["race_date"],
                                       double_threshold.is_enabled(db))
    if problem:
        return problem, []
    set_days, extra, notes = double_threshold.changes(shown["plan"], data, day, today)
    return set_overrides(db, plan_id, set_days, today, extra=extra), notes


def set_pattern(db: Session, plan_id: int, pattern: dict | None, today: date | None = None) -> str | None:
    """Template layout (weekday -> type) of the weeks from `pattern["from"]`;
    it replaces the day changes of these weeks. None: removes the template layout.
    Return the reason for a refusal, None if done. Non-existent plan: KeyError."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        raise KeyError(plan_id)
    today = today or date.today()
    data = overrides_of(row)
    if pattern is not None:
        problem = ov.pattern_problem(pattern, _plan_dates(json.loads(row.payload_json)), today)
        if problem:
            return problem
        pattern = {"from": pattern["from"], "days": {str(k): v for k, v in pattern["days"].items()}}
        # changes of these weeks removed, as well as those of upcoming earlier days that take
        # their workout from them (half of a swap with these weeks: otherwise the workout of the earlier
        # day would be lost); past days kept (history)
        data["days"] = {d: v for d, v in data["days"].items() if d < pattern["from"] and (
            d < today.isoformat() or (v.get("from") or "") < pattern["from"])}
    data["pattern"] = pattern
    _save_overrides(db, row, data)
    return None


def reset_overrides(db: Session, plan_id: int, today: date | None = None) -> bool:
    """Remove the upcoming schedule changes and the template layout (past days
    remain: history); False if the plan does not exist."""
    row = db.get(SavedPlan, plan_id)
    if not row:
        return False
    first = (today or date.today()).isoformat()
    data = overrides_of(row)
    _save_overrides(db, row, {"days": {d: v for d, v in data["days"].items() if d < first}, "pattern": None,
                              "extra": {d: v for d, v in data["extra"].items() if d < first},
                              "removed": {d: v for d, v in data["removed"].items() if d < first}})
    return True
