"""What changed around a saved plan since it was computed: race, B / C races, trips, interruption. Shown on the plan (an
update follows it), then said in the summary of the new version."""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import RaceEvent
from app.goals.service import event_to_dict
from app.plan import interruption, overrides as ov
from app.plan.service import race_goal, season_anchors, season_side_races
from app.plan.trail_goals import is_trail_goal, limit_problem
from app.plan.terrain import plan_terrain
from app.terrain import store as terrain_store
from app.terrain.profile import default_profile


def _season_set(plan: dict, today: date) -> set[tuple[str, str, str]]:
    """Upcoming B / C races of a plan: (date, name, priority)."""
    return {(r["date"], r["name"], r["priority"]) for r in ov.season_race_days(plan) if r["date"] >= today.isoformat()}


def _season_text(added: set, removed: set) -> str | None:
    parts = [f"+ {n} ({p}, {d})" for d, n, p in sorted(added)] + [f"− {n} ({p}, {d})" for d, n, p in sorted(removed)]
    return "season: " + ", ".join(parts) if parts else None


def season_note(before: dict, after: dict, today: date) -> str | None:
    """B / C races placed differently between two stored plans, as a summary ("season: + City 10 km (B, ...)")."""
    old, new = _season_set(before, today), _season_set(after, today)
    return _season_text(new - old, old - new)

# race fields a plan is built on, with their name in the summary of a change
RACE_FIELDS = (("event_date", "date"), ("distance_km", "distance"), ("elevation_gain_m", "D+"), ("elevation_loss_m", "D−"),
               ("kind", "kind"), ("priority", "priority"), ("cutoff_h", "cut-off"), ("name", "name"))
RACE_UNITS = {"distance_km": " km", "elevation_gain_m": " m", "elevation_loss_m": " m", "cutoff_h": " h"}


def _race_text(name: str, before: dict, now: dict, changed: list[tuple[str, str]]) -> str:
    """"City race moved from 04/05/2027 to 01/06/2027", "City race: distance changed from 21.1 to 10 km"."""
    parts = []
    for key, label in changed:
        old, new = before.get(key), now[key]
        if key == "event_date":
            old, new = (f"{date.fromisoformat(d):%d/%m/%Y}" for d in (old, new))
        parts.append((f"moved from {old} to {new}" if key == "event_date" else
                      f"{label} changed from {old or 'none'} to {new or 'none'}{RACE_UNITS.get(key, '') if new else ''}"))
    return f"{name}{' ' if changed[0][0] == 'event_date' else ': '}{', '.join(parts)}"


LATE_DAYS = 21  # race closer than this when it is moved: the specific block is mostly done
LONG_DELAY_WEEKS = 4  # postponement from which that block becomes long


def weeks_moved(old: str, new: str) -> int:
    """Plan weeks between two race dates (ISO), negative when the race comes sooner."""
    monday = [d - timedelta(days=d.weekday()) for d in (date.fromisoformat(old), date.fromisoformat(new))]
    return (monday[1] - monday[0]).days // 7


def late_delay(old: str, new: str, today: date) -> str | None:
    """Warning for a long postponement decided in the last weeks before the race; None otherwise."""
    if (date.fromisoformat(old) - today).days > LATE_DAYS or weeks_moved(old, new) < LONG_DELAY_WEEKS:
        return None
    return "Late change: the specific block may be too long. Compare with a new plan."


def race_change(db: Session, stored: dict, params: dict, today: date | None = None) -> dict | None:
    """The race of the plan was changed in Calendar since the stored plan was computed: {"summary"}, with "problem"
    when no plan can follow it (trail race beyond the planned range), "warning" for a long delay decided late; None in step, without a race, or once the race
    is deleted (the plan keeps its own date and distance)."""
    race, event = stored.get("race"), db.get(RaceEvent, params["event_id"]) if params.get("event_id") else None
    if not race or event is None:
        return None
    now = event_to_dict(event)
    changed = [(k, label) for k, label in RACE_FIELDS if (race.get(k) or None) != (now[k] or None)]
    if not changed:
        return None
    summary = _race_text(race["name"], race, now, changed)
    problem = limit_problem(now["distance_km"], now["elevation_gain_m"]) if is_trail_goal(race_goal(now)) else None
    warning = late_delay(race["event_date"], now["event_date"], today or date.today())
    return {"summary": summary, **({"problem": problem} if problem else {}), **({"warning": warning} if warning else {})}


def _prepared_races(stored: dict, anchors: list[dict], today: date) -> tuple[set, set]:
    """Upcoming races with a preparation of their own (app.plan.chain), as (date, name, priority): the season now, and
    those the stored plan prepares."""
    race, iso = stored["race"], today.isoformat()
    now = {(a["event_date"], a.get("name") or "Race", a.get("priority") or "A") for a in anchors if a["event_date"] >= iso}
    held = (stored["plan"].get("season_plan") or {}).get("races") or [
        {"date": race["event_date"], "name": race.get("name") or "Race", "priority": race.get("priority") or "A"}]
    return now, {(r["date"], r["name"], r["priority"]) for r in held if r["date"] >= iso}


def season_change(db: Session, stored: dict, today: date) -> dict | None:
    """B / C races of Goals the stored plan does not have yet (or no longer has): those an update would place in
    its upcoming weeks (outside the taper and race week). None when the plan is in step."""
    race, weeks = stored.get("race"), stored["plan"]["weeks"]
    if not race or stored.get("params", {}).get("other_races") is False:
        return None
    by_monday = {w["monday"]: w for w in weeks}

    def placeable(day: date) -> bool:
        w = by_monday.get((day - timedelta(days=day.weekday())).isoformat())
        return bool(w) and day >= today and w.get("phase") != "taper" and not w.get("race_week")

    anchors = season_anchors(db, race, date.fromisoformat(weeks[0]["monday"]) if weeks else today)
    now, was = _prepared_races(stored, anchors, today)
    if now != was:
        return {"added": sorted(now - was), "removed": sorted(was - now),
                "summary": "season: " + ", ".join([f"+ {n} ({p}, {d}) prepared" for d, n, p in sorted(now - was)]
                                                  + [f"− {n} ({p}, {d}) prepared" for d, n, p in sorted(was - now)])}
    own = {(a["event_date"], a.get("name") or "Race") for a in anchors}
    goals = {(e["event_date"], e["name"], e["priority"]) for a in anchors for e in season_side_races(db, a)
             if placeable(date.fromisoformat(e["event_date"])) and (e["event_date"], e["name"]) not in own}
    plan = {g for g in _season_set(stored["plan"], today) if (g[0], g[1]) not in own}
    if goals == plan:
        return None
    return {"added": sorted(goals - plan), "removed": sorted(plan - goals), "summary": _season_text(goals - plan, plan - goals)}


def interruption_note(before: dict, after: dict) -> dict | None:
    """Interruption declared, changed or lifted between two stored plans: {"summary", "lifted"}; None when unchanged."""
    old = (before.get("interruption") or {}).get("declared")
    new = (after.get("interruption") or {}).get("declared")
    if old == new:
        return None
    if new is None:
        return {"summary": "interruption over: running resumes", "lifted": True}
    decision = (after["interruption"].get("decision") or {}).get("title")
    return {"summary": f"interruption from {date.fromisoformat(new['start']):%d/%m}: cross-training instead of runs, then a return ramp"
                       + (f" (goal: {decision.lower()})" if decision else ""), "lifted": False}


def interruption_change(db: Session, stored: dict) -> dict | None:
    """The declared interruption differs from the one the stored plan was built with: {"summary"}; None in step."""
    if stored.get("race") is None:
        return None
    declared = interruption.load(db)
    held = (stored["plan"].get("interruption") or {}).get("declared")
    if declared == held:
        return None
    return {"summary": "interruption " + ("declared or changed" if declared else "lifted") + " in the Plan tab"}


def shift_note(before: dict | None, after: dict | None) -> str | None:
    """Summary of a quality pace step between two stored plans, None without one."""
    old, new = (before or {}).get("vdot", 0.0), (after or {}).get("vdot", 0.0)
    if old == new:
        return None
    last = (after or {}).get("history", [{}])[-1]
    return f"quality paces {new - old:+.1f} VDOT ({last.get('reason', 'quality workouts')})"


def terrain_change(db: Session, stored: dict, today: date) -> dict | None:
    """The terrain of Tuning (trips aside, see trip_change) differs from the one a trail plan to come was built with:
    {"summary"}; None in step or for another plan."""
    race, plan = stored.get("race"), stored["plan"]
    if not race or race["event_date"] <= today.isoformat() or not is_trail_goal(plan.get("goal") or ""):
        return None
    held, now = ({**p, "trips": [], "scenario": None} for p in (plan_terrain(plan) or default_profile(), terrain_store.load(db)))
    return None if held == now else {"summary": "terrain changed in the Tuning tab"}


def trip_change(db: Session, stored: dict, today: date) -> dict | None:
    """Upcoming mountain trips / shock weekends of Calendar differ from those the stored trail plan was built with:
    {"summary"}; None in step or for another plan."""
    race = stored.get("race")
    weeks = stored["plan"].get("weeks") or []
    if not race or not is_trail_goal(stored["plan"].get("goal") or "") or not weeks:
        return None
    last = race["event_date"]
    held = {t["start"] for w in weeks for t in w.get("trips") or () if t["start"] >= today.isoformat()}
    declared = {t["start"] for t in terrain_store.load(db).get("trips", []) if today.isoformat() <= t["start"] < last}
    if held == declared:
        return None
    return {"summary": "mountain trips or shock weekends changed in the Calendar tab"}
