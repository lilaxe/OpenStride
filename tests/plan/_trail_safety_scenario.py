"""Safety block of the plan payload (V2-5.4), run in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py): an XL goal (160 km / 9,000 m) without then with a finished L race linked to the
history, and a marathon. Prints one JSON document read by test_trail_safety.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, _activity, seed
from tests.fitness.frozen_date import freeze_app_clock


def _summary(p: dict) -> dict:
    s = p["safety"]
    return {"weeks": len(p["plan"]["weeks"]), "gates": s["gates"], "gear": s["race_week"]["gear"],
            "medical": s["race_week"]["medical"]}


def run() -> dict:
    from app.db.models import RaceEvent
    from app.goals import service as goals
    from app.plan import service

    db = SessionLocal()
    try:
        xl = goals.add_event(db, "Big Ultra", TODAY + timedelta(weeks=40), 160.0, None, priority="A", kind="trail",
                             elevation_gain_m=9000)
        road = goals.add_event(db, "City Marathon", TODAY + timedelta(weeks=20), 42.195, None, priority="A", kind="road")
        out = {"xl": _summary(service.plan_payload(db, event_id=xl["id"], runs_per_week=5, today=TODAY)),
               "road": service.plan_payload(db, event_id=road["id"], runs_per_week=5, today=TODAY)["safety"]}
        # a finished L race (70 km / 4,700 m) 6 months ago, linked to its activity
        day = TODAY - timedelta(days=180)
        act = _activity(500, day, 70.0, 12 * 60, 150, workout_type=1, name="Alpine 70K")
        act.total_elevation_gain = 4700.0
        db.add(act)
        past = goals.add_event(db, "Alpine 70K", day, 70.0, None, priority="A", kind="trail", elevation_gain_m=4700)
        row = db.get(RaceEvent, past["id"])
        row.activity_id, row.status = act.id, "finished"
        db.commit()
        out["xl_with_l"] = _summary(service.plan_payload(db, event_id=xl["id"], runs_per_week=5, today=TODAY))
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run(), default=str))
