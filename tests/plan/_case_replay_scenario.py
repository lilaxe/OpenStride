"""Synthetic replay of the Hautacam season (V2-5.6), run in a subprocess on a seeded temporary database with the
application clock frozen at the start of the preparation (see test_case_replay.py).

History: 12 weeks of synthetic easy runs (about 70 km a week) and long runs, plus one earlier finished trail race (39.7 km, 2,959 m D+,
6 h 19: public figures of the Montcalm marathon, no name, GPS or heart rate of the owner's activities). Race: 69.7 km,
4,746 m D+ on 30/05/2026 (cut-off 16 h assumed). Terrain: Paris profile. Interruption: from D-39 for 14 days
(stairs, treadmill walking, bike). Prints one JSON document."""

import json
from datetime import date, timedelta

from app.db.database import SessionLocal, init_db
from app.db.models import RaceEvent
from app.fitness.trail_estimate import estimate as trail_estimate
from app.fitness.trail_history import trail_history
from app.goals.races import km_effort
from app.goals import service as goals
from app.plan import interruption as ir
from app.plan import saved, service
from app.terrain import store as terrain_store
from tests.fitness._scenario import _activity
from tests.fitness.frozen_date import freeze_app_clock

START = date(2026, 1, 12)  # a Monday, 20 weeks before the race
RACE = date(2026, 5, 30)
PARIS = {"days": {**{str(d): ["flat", "stairs", "treadmill"] for d in range(5)}, "5": ["nature"], "6": ["nature"]},
         "stairs_height_m": 36, "treadmill": {"incline_max_pct": 15}, "road_hills": False,
         "weekend_gain_m": [400, 700]}


def _history(db) -> None:
    for k, offset in enumerate(range(7 * 12, 0, -1)):
        day = START - timedelta(days=offset)
        if day.weekday() in (1, 2, 3, 5):
            db.add(_activity(k, day, 12.0, 72, 142))
        elif day.weekday() == 6:
            db.add(_activity(k, day, 24.0, 150, 144, workout_type=2, name="long run"))
    montcalm = _activity(900, date(2025, 8, 16), 39.7, 6 * 60 + 19, 150, workout_type=1, name="Earlier trail race")
    montcalm.type = montcalm.sport_type = "TrailRun"
    montcalm.total_elevation_gain = 2959.0
    db.add(montcalm)
    db.commit()
    past = goals.add_event(db, "Earlier trail race", date(2025, 8, 16), 39.7, None, priority="B", kind="trail",
                           elevation_gain_m=2959)
    row = db.get(RaceEvent, past["id"])
    row.activity_id, row.status = montcalm.id, "finished"
    db.commit()


def _stripped(plan: dict) -> dict:
    return {"weeks": [{"monday": w["monday"], "phase": w["phase"], "planned_hours": w["planned_hours"],
                       "target_km": w["target_km"], "recovery_week": w.get("recovery_week"),
                       "weeks_to_race": w.get("weeks_to_race"), "vertical": w.get("vertical"), "trips": w.get("trips"),
                       "days": [{"date": d["date"], "sessions": [
                           {k: s.get(k) for k in ("kind", "category", "means", "mode", "gain_m", "descent_m", "total_s",
                                                  "b2b", "trip", "name", "description", "domain", "shock")}
                           for s in d["sessions"]]} for d in w["days"]]} for w in plan["weeks"]]}


def run() -> dict:
    db = SessionLocal()
    try:
        _history(db)
        terrain_store.save(db, {**PARIS, "trips": [
            {"start": "2026-04-18", "days": 2, "place": "Pyrenees", "gain_m": 3000},
            {"start": "2026-05-02", "days": 2, "place": "Alps", "gain_m": 3500},
            {"start": "2026-05-16", "days": 2, "place": "Vosges", "gain_m": 1500}]})
        event = goals.add_event(db, "Hautacam 70K", RACE, 69.7, None, priority="A", kind="trail",
                                elevation_gain_m=4746, cutoff_h=16)
        payload = service.plan_payload(db, event_id=event["id"], runs_per_week=6, today=START)
        out = {"plan": _stripped(payload["plan"]), "coverage": payload["plan"].get("vertical_coverage"),
               "estimate": payload["trail_estimate"],
               "estimate_126": trail_estimate(trail_history(db, START)["outings"], km_effort(69.7, 4746), START, 16,
                                              exponent=1.26)}
        plan_id = saved.create_plan(db, "Hautacam", {"event_id": event["id"], "runs_per_week": 5})["id"]
        out["saved"] = _stripped(saved.load_plan(db, plan_id, START)["plan"])
        ir.save(db, {"start": (RACE - timedelta(days=39)).isoformat(), "end": (RACE - timedelta(days=26)).isoformat(),
                     "cause": "injury", "allowed": ["stairs", "bike", "treadmill_walk"]})
        preview = saved.preview_update(db, plan_id, START)
        out["decision"] = preview["interruption"]
        saved.apply_update(db, plan_id, today=START)
        out["interrupted"] = _stripped(saved.load_plan(db, plan_id, START)["plan"])
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    print(json.dumps(run(), default=str))
