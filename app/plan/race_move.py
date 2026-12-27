"""What moving a race does to the saved plans that prepare it, said in Calendar: before the date is saved (forecast) and
until the plan is updated (pending)."""

import json
from datetime import date

from sqlalchemy.orm import Session

from app.db.models import RaceEvent, SavedPlan
from app.plan import saved
from app.plan.saved_changes import late_delay, race_change, weeks_moved


def _plans(db: Session, event_id: int | None = None) -> list[tuple[SavedPlan, dict, dict]]:
    """(row, settings, stored plan) of the plans that prepare a race of Calendar, `event_id` or any."""
    out = []
    for row in db.query(SavedPlan).order_by(SavedPlan.id):
        params = json.loads(row.params_json)
        if params.get("event_id") and event_id in (None, params["event_id"]):
            stored = json.loads(row.payload_json)
            if stored.get("race"):
                out.append((row, params, stored))
    return out


def _moved(n: int) -> str:
    if not n:
        return "race moved within its week"
    return f"race {abs(n)} week{'s' if abs(n) > 1 else ''} {'later' if n > 0 else 'sooner'}"


def _forecast_text(n: int) -> str:
    if not n:
        return "Only the days around the race change."
    if n > 0:
        return "Past weeks stay. The next update adds weeks and lays the upcoming phases out again."
    return "Past weeks stay. The next update removes upcoming weeks, lays the phases out again and keeps a taper."


def forecast(db: Session, event_id: int, day: date, today: date) -> list[dict]:
    """Effect of a new race date on each plan of the race, before it is saved: {plan_id, title, text, warning}."""
    out = []
    for row, _, stored in _plans(db, event_id):
        old, new = stored["race"]["event_date"], day.isoformat()
        if old == new:
            continue
        n = weeks_moved(old, new)
        over = day <= today
        out.append({"plan_id": row.id, "title": f"Plan {row.name}: {_moved(n)}",
                    "text": "This date leaves no time to prepare: the plan stays as it is." if over else _forecast_text(n),
                    "warning": None if over else late_delay(old, new, today)})
    return out


def pending(db: Session, today: date) -> dict[int, list[dict]]:
    """Plans not yet in step with the race they prepare, by race: same fields, with the weeks an update would add to or
    take from each phase."""
    out: dict[int, list[dict]] = {}
    for row, params, stored in _plans(db):
        change = race_change(db, stored, params, today)
        if not change:
            continue
        event = db.get(RaceEvent, params["event_id"])
        new = event.event_date.isoformat()
        old = stored["race"]["event_date"]
        if change.get("problem") or new <= today.isoformat():
            text = change.get("problem") or "The race is over: no update possible."
        else:
            phases = saved.upcoming_phases(db, row.id, today)
            text = (f"Upcoming weeks: {phases}. " if phases else "Same phases. ") + "Past weeks stay."
        who = "Plan" if row.name == event.name else f"Plan {row.name}"  # shown under the name of the race
        what = _moved(weeks_moved(old, new)) if old != new else "race changed"
        out.setdefault(params["event_id"], []).append(
            {"plan_id": row.id, "title": f"{who} to update: {what}", "text": text, "warning": change.get("warning")})
    return out
