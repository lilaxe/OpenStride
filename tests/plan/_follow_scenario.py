"""Saved plan followed live: Analysis and Plan tabs read the same level after a new run, in a subprocess on a seeded
temporary database (see tests/fitness/_scenario.py). Prints one JSON document read by test_follow.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, _activity, seed
from tests.fitness.frozen_date import freeze_app_clock


def run() -> dict:
    from app.fitness import cache, physio_settings
    from app.fitness.race_prediction import predict_races
    from app.plan import saved

    db = SessionLocal()
    try:
        race_day = TODAY - timedelta(days=TODAY.weekday()) + timedelta(weeks=14, days=6)
        params = {"goal": "half", "race_date": race_day.isoformat(), "race_km": 21.0975, "runs_per_week": 5,
                  "target_s": 6000}
        plan_id = saved.create_plan(db, "Followed", params)["id"]
        fixed_id = saved.create_plan(db, "Endurance entered", {**params, "endurance_pct": 78.0})["id"]

        def state(pid: int = plan_id) -> dict:
            saved.follow(db, pid, TODAY)
            plan = saved.load_plan(db, pid, TODAY)
            versions = saved.list_versions(db, pid)
            half = next(r for r in predict_races(db, TODAY)["races"] if r["key"] == "half")
            return {"plan": {"vdot": plan["level"]["vdot"], "share": plan["endurance"]["value"],
                             "estimate_share": plan["estimate"]["fraction_now"], "today_s": plan["estimate"]["predicted_now_s"]},
                    "analysis": {"vdot": predict_races(db, TODAY)["vdot"], "share": half["fraction"], "today_s": half["mid_s"]},
                    "kinds": [v["kind"] for v in versions], "summary": versions[0]["summary"],
                    "past": [d["sessions"] for w in plan["plan"]["weeks"] for d in w["days"] if d["date"] < TODAY.isoformat()]}

        out = {"created": state(), "again": state()}
        saved.set_auto_update(db, fixed_id, False)
        db.add(_activity(901, TODAY, 18.0, 90, 150))
        db.commit()
        cache.invalidate()
        out["new_run"] = state()
        out["new_run_again"] = state()
        physio_settings.save(db, {"vo2max_pct": 3.0})
        cache.invalidate()
        out["calibrated"] = state()
        out["paused"] = state(fixed_id)
        saved.set_auto_update(db, fixed_id, True)
        out["fixed"] = state(fixed_id)
        first = saved.list_versions(db, plan_id)[-1]
        saved.restore_version(db, plan_id, first["id"])
        out["restored"] = state()
        physio_settings.save(db, {"vo2max_pct": 5.0})
        cache.invalidate()
        shown = saved.load_plan(db, plan_id, TODAY)
        out["restored_other_level"] = [shown["level"]["vdot"], predict_races(db, TODAY)["vdot"], shown["plan"]["vdot"]]
        for i in range(8):
            physio_settings.save(db, {"vo2max_pct": float(-i)})
            cache.invalidate()
            last = state()
        out["many"] = last["kinds"]
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run()))
