"""Km-effort of a trail plan (km + D+ / 100, app.goals.races.km_effort): the unit of its weekly volume, planned and done.

An hour covers more or less ground depending on the terrain: a trail week is counted by what it asks, its km and its
climb. Its time is an estimate, its km-effort at the easy speed (app.plan.trail_goals.easy_kmh).

- Planned: a run weighs its km + its D+ / 100. Easy runs have no D+ target, they weigh their km. The cross-training of an
  interruption weighs nothing, even in a climbing mode: like the done volume, it counts runs only.
- Done: a run weighs its km + its recorded D+ / 100.
- A trail week carries `planned_effort_km` and `long_effort_km` (`week_fields`), then `done_effort_km`
  (app.plan.service.attach_done) next to its real km; its `target_km` is in km-effort. Road weeks have km only.
"""

from app.goals.races import km_effort
from app.plan import sessions as ss
from app.plan.trail_goals import is_trail_goal

LONG_KINDS = ("L", "T")
NOT_RUN = ("O", "X")  # other sports, cross-training of an interruption


def session_effort(session: dict) -> float:
    """Km-effort of a planned session, or of a workout with its `total_km` and `gain_m`."""
    return km_effort(session.get("total_km") or 0, session.get("gain_m") or 0)


def run_effort(run: dict) -> float:
    """Km-effort of a run done (`distance_km`, `gain_m`)."""
    return round(km_effort(run.get("distance_km") or 0, run.get("gain_m") or 0), 1)


def total_effort(sessions) -> float:
    """Unrounded planned km-effort for the weekly cap, using the same activities as the displayed total."""
    return sum((s.get("total_km") or 0) + (s.get("gain_m") or 0) / 100 for s in sessions if s["kind"] not in NOT_RUN)


def week_fields(days_sessions) -> dict:
    """`planned_effort_km` and `long_effort_km` of a trail week; `days_sessions` = lists of sessions, one per day."""
    sessions = [s for day in days_sessions for s in day if s["kind"] not in NOT_RUN]
    return {"planned_effort_km": round(sum(session_effort(s) for s in sessions)),
            "long_effort_km": round(max((session_effort(s) for s in sessions if s["kind"] in LONG_KINDS), default=0), 1)}


def is_trail_week(plan: dict, week: dict) -> bool:
    """A week of a trail preparation (in a season plan, each week has the goal of its own preparation)."""
    return is_trail_goal(week.get("part_goal") or plan.get("goal") or "")


def volume(plan: dict, week: dict) -> float:
    """Planned volume of a week in its own unit: km-effort of a trail week (read from its sessions when the plan was
    stored without it), km otherwise."""
    if not is_trail_week(plan, week):
        return week["planned_km"]
    if "planned_effort_km" in week:
        return week["planned_effort_km"]
    return week_fields([d["sessions"] for d in week["days"]])["planned_effort_km"]


def retotal(week: dict, trail: bool | None = None) -> None:
    """Totals of a week read again from its sessions: km and time, and its km-effort in a trail week (`trail` None:
    a week that already carries them)."""
    days = [d["sessions"] for d in week["days"]]
    week.update(ss.week_totals(days))
    if trail or (trail is None and "planned_effort_km" in week):
        week.update(week_fields(days))
