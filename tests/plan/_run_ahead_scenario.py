"""Saved plan updated after a workout was run ahead of its day, in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py). Prints one JSON document read by test_run_ahead.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, _activity, seed
from tests.fitness.frozen_date import freeze_app_clock

MARK = "Stored workout"  # name written in the stored plan: gone as soon as the day is generated again


def run() -> dict:
    from app.plan import saved

    race_day = TODAY - timedelta(days=TODAY.weekday()) + timedelta(weeks=14, days=6)
    today, tomorrow = TODAY.isoformat(), (TODAY + timedelta(days=1)).isoformat()
    db = SessionLocal()
    try:
        params = {"goal": "half", "race_date": race_day.isoformat(), "race_km": 21.0975, "runs_per_week": 6,
                  "long_day": 6, "quality_days": "1,3", "easy_days": "0,2,4"}
        plan_id = saved.create_plan(db, "Run ahead", params)["id"]
        row = db.get(saved.SavedPlan, plan_id)
        stored = json.loads(row.payload_json)
        for w in stored["plan"]["weeks"]:
            for d in w["days"]:
                for s in d["sessions"]:
                    s["name"] = MARK
        days = {d["date"]: d for w in stored["plan"]["weeks"] for d in w["days"]}
        if not days[today]["sessions"]:  # a workout today, whatever the layout of the first week
            days[today]["sessions"] = [dict(days[tomorrow]["sessions"][0])]
        row.payload_json = json.dumps(stored)

        def kept(overrides: dict) -> list[str]:
            """Days from today on that keep their stored workout after an update."""
            row.overrides_json = json.dumps({"days": overrides})
            db.commit()
            weeks = saved._candidate(db, row, TODAY)["stored"]["plan"]["weeks"]
            return [d["date"] for w in weeks for d in w["days"] if d["date"] >= today
                    and any(s["name"] == MARK for s in d["sessions"])]

        yesterday = (TODAY - timedelta(days=1)).isoformat()
        out = {"today": today, "tomorrow": tomorrow, "none": kept({}),
               "moved_to_past": kept({yesterday: {"kind": "Q", "from": tomorrow}}),
               "moved_to_today_not_run": kept({today: {"kind": "E", "from": tomorrow}})}
        db.add(_activity(900, TODAY, 8.0, 48, 140))
        db.commit()
        out["run_today"] = kept({})
        out["moved_to_today_run"] = kept({today: {"kind": "E", "from": tomorrow}})
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run()))
