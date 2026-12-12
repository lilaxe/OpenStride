"""Quality pace shift: the quality workouts get harder or easier according to how the last ones went.

The quality workouts run since the last decision are read from their tracking (app.plan.tracking: km
at pace and pace of the reps, from the watch laps) and their RPE (app.plan.feedback). From MIN_WORKOUTS
new workouts (about two weeks), the decision is taken on their averages:
- harder (+STEP VDOT on the quality paces of the upcoming weeks): reps EASY_GAP_S s/km or more faster than
  planned on average, at least EASY_COMPLETION of the km at pace, average RPE (rated ones) at most
  EASY_RPE_MAX;
- easier (-STEP): reps HARD_GAP_S s/km or more slower on average, or less than HARD_COMPLETION of the km
  at pace, or HARD_RPE_COUNT workouts at RPE HARD_RPE or more, or pain reported;
- otherwise no change.
The workouts are then counted, so that a repeated update does not count them twice; fewer than
MIN_WORKOUTS: they wait for the next update. The shift adds up over the plan, bounded at ±MAX_SHIFT: a
workout run at the new paces as planned keeps it.

Averages rather than a verdict per workout: the pace of the reps varies by ±4 s/km from one day to the
next (wind, terrain, fatigue). Monte Carlo over simulated athletes (scripts/plan_check/update_mc.py,
2026-12-11): with a verdict per workout on 2 workouts, an athlete exactly on plan got a step in 39 % of
the weeks and drifted by -0.5 VDOT in 12 weeks; with averages over 3+ workouts, 9 % of the weeks and no
drift, while an athlete 5 s/km faster (slower) gets +1.2 (-1.1) VDOT over the same 12 weeks.

Quality workouts without readable laps (pace of the reps unknown) are not counted. Applied at plan
update (app.plan.saved), stored with the plan (`quality_shift`); the generator adds it to the VDOT
of the quality paces (build_plan's `quality_shift`).
"""

from datetime import date
from statistics import mean

from app.plan.feedback import EXPECTED_RPE

STEP = 0.5  # VDOT per step (≈ 1 % of pace, ~2 s/km at threshold)
MAX_SHIFT = 2.0
MIN_WORKOUTS = 3
EASY_GAP_S = -3  # average gap of the reps (s/km), negative = faster than planned
HARD_GAP_S = 4
EASY_COMPLETION = 0.9  # average share of the planned km at pace
HARD_COMPLETION = 0.8
EASY_RPE_MAX = EXPECTED_RPE["Q"] + 0.5
HARD_RPE = EXPECTED_RPE["Q"] + 2  # 9 / 10
HARD_RPE_COUNT = 2


def empty() -> dict:
    return {"vdot": 0.0, "runs": [], "history": []}


def _done_run(day: dict, run_id: int) -> dict | None:
    return next((r for r in day.get("done") or [] if r["id"] == run_id), None)


def new_workouts(plan: dict, counted: set[int]) -> list[dict]:
    """Quality workouts of `plan` run and tracked (needs attach_done), not counted yet, oldest first:
    [{"run_id", "date", "gap_s", "completion", "rpe", "pain"}]."""
    out = []
    for w in plan["weeks"]:
        for d in w["days"]:
            for s in d["sessions"]:
                t = s.get("tracking")
                if s.get("kind") != "Q" or not t or t["status"] not in ("done", "partial"):
                    continue
                if t.get("run_id") in counted:
                    continue
                at_pace = t.get("at_pace")
                if not at_pace or not at_pace.get("planned_km"):
                    continue  # reps not read
                run = _done_run(d, t["run_id"]) or _done_run_anywhere(w, t["run_id"]) or {}
                out.append({"run_id": t["run_id"], "date": d["date"], "gap_s": t.get("pace_delta_s"),
                            "completion": round(at_pace["done_km"] / at_pace["planned_km"], 2),
                            "rpe": run.get("rpe"), "pain": bool(run.get("pain"))})
    return sorted(out, key=lambda x: x["date"])


def _done_run_anywhere(week: dict, run_id: int) -> dict | None:
    """Run of the week (a workout done a day early or late is paired with a run of another day)."""
    return next((r for d in week["days"] for r in d.get("done") or [] if r["id"] == run_id), None)


def _decision(workouts: list[dict]) -> float:
    """+STEP, -STEP or 0 from the averages of the new workouts (see the module header)."""
    gaps = [x["gap_s"] for x in workouts if x["gap_s"] is not None]
    gap = mean(gaps) if gaps else None
    completion = mean(x["completion"] for x in workouts)
    rated = [x["rpe"] for x in workouts if x["rpe"] is not None]
    if (any(x["pain"] for x in workouts) or completion < HARD_COMPLETION or (gap is not None and gap >= HARD_GAP_S)
            or sum(r >= HARD_RPE for r in rated) >= HARD_RPE_COUNT):
        return -STEP
    if gap is not None and gap <= EASY_GAP_S and completion >= EASY_COMPLETION and (not rated or mean(rated) <= EASY_RPE_MAX):
        return STEP
    return 0.0


def update(state: dict | None, plan: dict, today: date) -> tuple[dict, dict | None]:
    """New shift state from the quality workouts run since the last step (see the module header).
    `state`: stored one (None: no shift yet). Returns (new state, the step taken or None)."""
    state = {**empty(), **(state or {})}
    state = {**state, "runs": list(state["runs"]), "history": list(state["history"])}
    fresh = new_workouts(plan, set(state["runs"]))
    if len(fresh) < MIN_WORKOUTS:
        return state, None
    step = _decision(fresh)
    new = max(-MAX_SHIFT, min(MAX_SHIFT, state["vdot"] + step))
    state["runs"] += [x["run_id"] for x in fresh]
    entry = None
    if new != state["vdot"]:
        reason = ("quality workouts easier than planned" if step > 0 else "quality workouts harder than planned")
        entry = {"date": today.isoformat(), "step": round(new - state["vdot"], 1), "vdot": round(new, 1),
                 "reason": reason, "workouts": [{k: x[k] for k in ("date", "gap_s", "completion", "rpe")} for x in fresh]}
        state["history"].append(entry)
        state["vdot"] = round(new, 1)
    return state, entry
