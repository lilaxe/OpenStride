"""Saved trail plan on flat terrain, updated twice while it runs (subprocess on a seeded temporary database, see
tests/fitness/_scenario.py). Prints the climbing circuits of the plan after each step, read by test_trail_circuits.py."""

import json
from datetime import date, timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock, move_clock

FLAT = {"days": {**{str(d): ["flat"] for d in range(5)}, "5": ["road_hills"], "6": ["road_hills"]}, "weekend_gain_m": [100, 200]}


def _circuits(plan: dict) -> list:
    return [[d["date"], s.get("version"), s["equiv_m"]] for w in plan["weeks"] for d in w["days"] for s in d["sessions"]
            if s.get("id") == "climbing-circuit"]


def run() -> dict:
    from app.goals import service as goals
    from app.plan import saved
    from app.strength import journal
    from app.terrain import store

    db = SessionLocal()
    try:
        store.save(db, FLAT)
        race = TODAY - timedelta(days=TODAY.weekday()) + timedelta(weeks=20, days=6)
        event = goals.add_event(db, "City trail", race, 50.0, None, priority="A", kind="trail", elevation_gain_m=2800)
        plan_id = saved.create_plan(db, "Trail", {"event_id": event["id"], "runs_per_week": 5})["id"]
        steps = [{"today": TODAY.isoformat(), "circuits": _circuits(saved.load_plan(db, plan_id, TODAY)["plan"])}]
        for days in (63, 77):
            today = TODAY + timedelta(days=days)
            move_clock(today)
            saved.apply_update(db, plan_id, today=today)
            updated = saved.load_plan(db, plan_id, today)["plan"]
            steps.append({"today": today.isoformat(), "circuits": _circuits(updated),
                          "terrain": updated["meta"].get("terrain"), "estimated": updated["urban"]["estimated"],
                          "recent": updated["meta"].get("recent_gain_per_km")})
        # circuit done the day before its day, then an update that lacks more D+
        plan = saved.load_plan(db, plan_id, today)["plan"]
        planned = [d for w in plan["weeks"] for d in w["days"][1:] for s in d["sessions"]
                   if s.get("id") == "climbing-circuit" and d["date"] > today.isoformat()]
        due = date.fromisoformat(planned[0]["date"])
        today = due - timedelta(days=1)
        move_clock(today)
        journal.add(db, today, "Climbing circuit", "climbing-circuit")
        store.save(db, {**FLAT, "days": {str(d): ["flat"] for d in range(7)}})
        saved.apply_update(db, plan_id, today=today)
        after = {d["date"]: d for w in saved.load_plan(db, plan_id, today)["plan"]["weeks"] for d in w["days"]}
        return {"steps": steps, "done_early": [[s for s in d["sessions"] if s.get("id") == "climbing-circuit"]
                                               for d in (planned[0], after[due.isoformat()])]}
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run()))
