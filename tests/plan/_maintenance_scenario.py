"""Saved fitness maintenance plan, run in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py). Prints one JSON document read by test_maintenance_saved.py."""

import json

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock


def _weeks(plan: dict) -> list:
    return [[w["target_km"], w["recovery_week"], [[s["kind"], s.get("id")] for d in w["days"] for s in d["sessions"]]]
            for w in plan["weeks"]]


def run() -> dict:
    from app.plan import saved, saved_options, tuning, tuning_store

    db = SessionLocal()
    try:
        params = {"maintenance": True, "maintenance_weeks": 8, "runs_per_week": 3, "max_week_km": 30}
        plan_id = saved.create_plan(db, "Maintenance", params)["id"]
        row = db.get(saved.SavedPlan, plan_id)
        stored = json.loads(row.payload_json)
        out = {"created": _weeks(stored["plan"]), "volume": stored["plan"]["maintenance_volume"]}
        out["recomputed"] = _weeks(saved._candidate(db, row, TODAY)["stored"]["plan"])
        shown = saved.load_plan(db, plan_id, TODAY)
        out["options"] = saved_options.options_state(json.loads(row.params_json), shown["plan"], TODAY)
        change = {"runs": 2, "max_week_km": 20}
        out["preview"] = saved.preview_options(db, plan_id, change, TODAY)["label"]
        saved.apply_options(db, plan_id, change, today=TODAY)
        db.refresh(row)
        out["after"] = _weeks(saved.load_plan(db, plan_id, TODAY)["plan"])
        out["options_after"] = saved_options.options_state(json.loads(row.params_json), json.loads(row.payload_json)["plan"], TODAY)
        tuning_store.save(db, {tuning.TYPES_KEY: ["speed"]})
        out["tuning"] = saved.tuning_state(db, row)
        saved.apply_tuning(db, plan_id, today=TODAY)
        db.refresh(row)
        out["tuned"] = json.loads(row.payload_json)["plan"]["maintenance_types"]
        out["still_changed"] = saved.tuning_state(db, row)["changed"]
        # plan saved before this version: no start of the climb, no types
        old = json.loads(row.params_json)
        for key in ("maintenance_from", "max_week_km"):
            old.pop(key, None)
        row.params_json = json.dumps(old)
        db.commit()
        out["old_plan_weeks"] = len(saved._candidate(db, row, TODAY)["stored"]["plan"]["weeks"])
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run()))
