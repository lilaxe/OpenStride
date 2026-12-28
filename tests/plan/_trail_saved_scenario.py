"""Saved trail plan (2.0.0, V2-3.9), run in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py): a 70 km / 4,700 m race in Calendar, a plan saved for it, reopened, edited (one of the two
long efforts of a back-to-back weekend moved, then the edit reset) and updated.

Prints one JSON document read by test_trail_saved.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock


def _weeks(plan: dict) -> list:
    return [[w["monday"], [[s["kind"], s.get("id")] for d in w["days"] for s in d["sessions"]]] for w in plan["weeks"]]


def _b2b_week(plan: dict) -> dict | None:
    return next((w for w in plan["weeks"] if sum(s["kind"] == "L" for d in w["days"] for s in d["sessions"]) == 2
                 and w["days"][0]["date"] > TODAY.isoformat()), None)


def run() -> dict:
    from app.goals import service as goals
    from app.plan import saved, saved_edits
    from app.terrain import store

    monday = TODAY - timedelta(days=TODAY.weekday())
    race_day = monday + timedelta(weeks=22, days=6)
    db = SessionLocal()
    try:
        event = goals.add_event(db, "Alpine 70K", race_day, 70.0, None, priority="A", kind="trail",
                                elevation_gain_m=4700, cutoff_h=16)
        plan_id = saved.create_plan(db, "Trail test", {"event_id": event["id"], "runs_per_week": 5})["id"]
        stored = json.loads(db.get(saved.SavedPlan, plan_id).payload_json)
        loaded = saved.load_plan(db, plan_id, TODAY)
        plan = loaded["plan"]
        out = {"goal": plan["goal"], "opens_unchanged": _weeks(plan) == _weeks(stored["plan"]),
               "weeks_with_vertical": sum(bool(w.get("vertical")) for w in plan["weeks"]), "weeks": len(plan["weeks"])}
        out["trail_estimate"] = loaded.get("trail_estimate")
        week = _b2b_week(plan)
        out["b2b_week"] = week["monday"] if week else None
        longs = [d["date"] for d in week["days"] for s in d["sessions"] if s["kind"] == "L"]
        free = next(d["date"] for d in week["days"] if not d["sessions"] and d["date"] not in longs)
        # move the second long effort to a free day of the week, then reset the edit
        out["move_refused"] = saved_edits.set_overrides(db, plan_id, {free: {"kind": "L", "from": longs[1]}}, TODAY)
        moved = _b2b_week_by_monday(saved.load_plan(db, plan_id, TODAY)["plan"], week["monday"])
        out["after_move"] = sorted(d["date"] for d in moved["days"] for s in d["sessions"] if s["kind"] == "L")
        out["expected_after_move"] = sorted([longs[0], free])
        saved_edits.reset_overrides(db, plan_id, TODAY)
        restored = _b2b_week_by_monday(saved.load_plan(db, plan_id, TODAY)["plan"], week["monday"])
        out["after_reset"] = sorted(d["date"] for d in restored["days"] for s in d["sessions"] if s["kind"] == "L")
        out["longs"] = sorted(longs)
        out["preview"] = saved.preview_update(db, plan_id, TODAY)["summary"] is not None
        saved.apply_update(db, plan_id, today=TODAY)
        after = saved.load_plan(db, plan_id, TODAY)["plan"]
        out["goal_after_update"] = after["goal"]
        out["vertical_after_update"] = sum(bool(w.get("vertical")) for w in after["weeks"])

        def terrain() -> tuple:
            return bool(saved.load_plan(db, plan_id, TODAY)["saved"]["terrain_change"]), saved.terrain_effects(db, TODAY)

        city = {str(d): ["flat", "stairs"] if d < 5 else ["nature"] for d in range(7)}
        out["terrain"] = {"same": terrain()}
        store.save(db, {"days": city, "trips": [{"start": (monday + timedelta(weeks=9, days=5)).isoformat(), "days": 2, "gain_m": 2000}]})
        out["terrain"]["changed"] = terrain()
        saved.apply_update(db, plan_id, today=TODAY)
        out["terrain"]["applied"] = terrain()
        gauges = saved.load_plan(db, plan_id, TODAY)["plan"]["urban"]["gauges"]
        out["terrain"]["placed_m"] = gauges["placed_m_week"]
        store.save(db, {**store.load(db), "treadmill": {"incline_max_pct": 12}})  # none ticked: nothing to change in the plan
        out["terrain"]["no_effect"] = terrain()
        return out
    finally:
        db.close()


def _b2b_week_by_monday(plan: dict, monday: str) -> dict:
    return next(w for w in plan["weeks"] if w["monday"] == monday)


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run(), default=str))
