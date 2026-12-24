"""Other sports of a saved plan, every week and on one day, run in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py). Prints one JSON document read by test_other_sports.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock

WEEKLY = "1:tennis:90,5:ski:180"


def run() -> dict:
    from app.plan import saved, saved_edits

    monday = TODAY - timedelta(days=TODAY.weekday())
    race = {"goal": "10k", "race_date": monday + timedelta(weeks=9, days=6), "race_km": 10.0, "runs_per_week": 4}
    db = SessionLocal()
    try:
        plain = saved.create_plan(db, "Plain", dict(race))["id"]
        plan_id = saved.create_plan(db, "With sports", {**race, "sports": WEEKLY})["id"]

        def shown(i: int = plan_id) -> dict:
            weeks = saved.load_plan(db, i, TODAY)["plan"]["weeks"]
            sports = {d["date"]: [f"{s['sport']} {s['total_s'] // 60}" for s in d["sessions"] if s["kind"] == "O"]
                      for w in weeks for d in w["days"]}
            return {"sports": {d: v for d, v in sports.items() if v},
                    "runs": [[s["name"], s.get("total_km")] for w in weeks for d in w["days"] for s in d["sessions"] if s["kind"] != "O"],
                    "totals": [[w["planned_km"], w["planned_time"], w["warnings"]] for w in weeks]}

        next_week = [(monday + timedelta(days=7 + i)).isoformat() for i in range(7)]
        out = {"today": TODAY.isoformat(), "race": race["race_date"].isoformat(), "next_week": next_week,
               "plain": shown(plain), "weekly": shown()}
        padel = {"kind": "O", "sport": "padel", "minutes": 60}
        out["refused"] = [saved_edits.set_overrides(db, plan_id, days, TODAY, extra) for days, extra in (
            ({next_week[2]: padel}, {}), ({}, {next_week[2]: [{"kind": "O", "sport": "chess", "minutes": 60}]}),
            ({}, {next_week[2]: [{"kind": "O", "sport": "padel"}]}), ({}, {out["race"]: [padel]}))]
        saved_edits.set_overrides(db, plan_id, {}, TODAY, {next_week[2]: [padel]})
        out["one_day"] = shown()
        saved_edits.set_overrides(db, plan_id, {}, TODAY, {}, {next_week[1]: ["O"]})
        saved.apply_update(db, plan_id, today=TODAY)
        out["removed_then_updated"] = shown()
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run(), default=str))
