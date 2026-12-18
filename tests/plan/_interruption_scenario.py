"""Saved trail plan and interruption (2.0.0, V2-5.5), run in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py): a 70 km / 4,700 m race 22 weeks away, a plan saved for it, an interruption declared
39 days before the race, previewed (the decision is in the preview), applied, then lifted.

Prints one JSON document read by test_interruption_saved.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock


def run() -> dict:
    from app.goals import service as goals
    from app.plan import interruption as ir
    from app.plan import saved

    monday = TODAY - timedelta(days=TODAY.weekday())
    race_day = monday + timedelta(weeks=22, days=6)
    db = SessionLocal()
    try:
        event = goals.add_event(db, "Alpine 70K", race_day, 70.0, None, priority="A", kind="trail",
                                elevation_gain_m=4700, cutoff_h=16)
        plan_id = saved.create_plan(db, "Trail test", {"event_id": event["id"], "runs_per_week": 5})["id"]
        out = {"before": saved.load_plan(db, plan_id, TODAY)["saved"]["interruption_change"]}
        ir.save(db, {"start": (race_day - timedelta(days=39)).isoformat(), "end": (race_day - timedelta(days=25)).isoformat(),
                     "cause": "injury", "allowed": ["stairs", "bike", "treadmill_walk"]})
        out["declared"] = saved.load_plan(db, plan_id, TODAY)["saved"]["interruption_change"]
        preview = saved.preview_update(db, plan_id, TODAY)
        out["preview"] = {"summary": preview["summary"], "interruption": preview["interruption"]}
        saved.apply_update(db, plan_id, today=TODAY)
        loaded = saved.load_plan(db, plan_id, TODAY)
        out["after"] = loaded["saved"]["interruption_change"]
        out["cross_weeks"] = sum(1 for w in loaded["plan"]["weeks"] if w.get("cross_training"))
        out["kinds_in_break"] = sorted({s["kind"] for w in loaded["plan"]["weeks"] for d in w["days"] for s in d["sessions"]
                                        if (race_day - timedelta(days=39)).isoformat() <= d["date"]
                                        <= (race_day - timedelta(days=25)).isoformat()})
        ir.clear(db)
        out["lifted"] = saved.load_plan(db, plan_id, TODAY)["saved"]["interruption_change"]
        lifted = saved.preview_update(db, plan_id, TODAY)
        out["lifted_summary"] = lifted["summary"]
        out["lifted_has_decision"] = "interruption" in lifted
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run(), default=str))
