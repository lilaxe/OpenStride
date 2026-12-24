"""Race of a saved plan changed in Calendar, and plan created in the middle of a week, run in a subprocess on a seeded
temporary database (see tests/fitness/_scenario.py). Prints one JSON document read by test_race_change.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock, move_clock


def run() -> dict:
    from app.goals import service as goals
    from app.plan import saved

    monday = TODAY - timedelta(days=TODAY.weekday())
    created = monday + timedelta(days=9)  # Wednesday of next week: Monday and Tuesday have no run
    move_clock(created)
    db = SessionLocal()
    try:
        race_day = monday + timedelta(weeks=11, days=6)
        event = goals.add_event(db, "City 10K", race_day, 10.0, None, priority="A", kind="road")
        plan_id = saved.create_plan(db, "City", {"event_id": event["id"], "runs_per_week": 6, "target_s": 2700})["id"]
        plan = saved.load_plan(db, plan_id, created)
        first = plan["plan"]["weeks"][0]
        out = {"first_days_planned": sum(s["kind"] in ("E", "Q", "L") for d in first["days"][:2] for s in d["sessions"]),
               "first_adherence": first["adherence"], "before_plan": [bool(d.get("before_plan")) for d in first["days"]],
               "in_step": plan["saved"]["race_change"]}
        later = plan["plan"]["weeks"][0]["days"][2]["date"]
        after = saved.load_plan(db, plan_id, created + timedelta(days=3))["plan"]["weeks"][0]
        out["days_after"] = [s["tracking"]["status"] for d in after["days"] for s in d["sessions"]
                        if later <= d["date"] < (created + timedelta(days=3)).isoformat() and s.get("tracking")]
        for name, days, km in (("later", 14, 10.0), ("sooner", -14, 10.0), ("longer", 0, 21.1)):
            goals.update_event(db, event["id"], "City 10K", race_day + timedelta(days=days), km, None, priority="A", kind="road")
            change = saved.load_plan(db, plan_id, created)["saved"]["race_change"]
            saved.apply_update(db, plan_id, today=created)
            now = saved.load_plan(db, plan_id, created)
            out[name] = {"change": change, "after": now["saved"]["race_change"], "race": now["race"]["event_date"],
                         "km": now["race"]["distance_km"], "expected": (race_day + timedelta(days=days)).isoformat(),
                         "last_week": now["plan"]["weeks"][-1]["days"][-1]["date"], "goal": now["plan"]["goal"],
                         "target_s": now["saved"]["params"].get("target_s"),
                         "listed": saved.list_plans(db)[0]["race_date"]}
        goals.update_event(db, event["id"], "City 10K", race_day, 200.0, None, priority="A", kind="trail", elevation_gain_m=6000)
        before = saved.load_plan(db, plan_id, created)
        refused = saved.preview_update(db, plan_id, today=created)
        saved.apply_update(db, plan_id, today=created)
        now = saved.load_plan(db, plan_id, created)
        out["beyond"] = {"change": before["saved"]["race_change"], "preview": refused, "after": now["saved"]["race_change"],
                         "same_plan": now["plan"]["weeks"] == before["plan"]["weeks"], "version": [
                             before["saved"]["version"]["number"], now["saved"]["version"]["number"]]}
        goals.update_event(db, event["id"], "City 10K", race_day, 21.1, None, priority="A", kind="road")
        goals.delete_event(db, event["id"])
        gone = saved.load_plan(db, plan_id, created)
        other = goals.add_event(db, "Other race", race_day + timedelta(days=21), 42.2, None, priority="A", kind="road")
        reused = saved.load_plan(db, plan_id, created)
        saved.apply_update(db, plan_id, today=created)
        updated = saved.load_plan(db, plan_id, created)
        out["deleted"] = {"change": gone["saved"]["race_change"], "race": gone["race"]["event_date"],
                          "same_id": other["id"] == event["id"], "other_change": reused["saved"]["race_change"],
                          "after_update": [updated["race"]["name"], updated["race"]["event_date"], updated["race"]["distance_km"]]}
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run(), default=str))
