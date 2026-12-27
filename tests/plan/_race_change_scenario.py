"""Race of a saved plan changed in Calendar, and plan created in the middle of a week, run in a subprocess on a seeded
temporary database (see tests/fitness/_scenario.py). Prints one JSON document read by test_race_change.py."""

import json
from datetime import timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock, move_clock


def _move(db, goals, saved, event, plan_id, race_day, today) -> dict:
    """What Calendar says of a race moved by 4 weeks; the race and the plan are put back."""
    from app.plan import race_move

    def move(day):
        goals.update_event(db, event["id"], "City 10K", day, 10.0, None, priority="A", kind="road")

    later = race_day + timedelta(weeks=4)
    out = {"same_date": race_move.forecast(db, event["id"], race_day, today),
           "forecast": race_move.forecast(db, event["id"], later, today)[0],
           "past_date": race_move.forecast(db, event["id"], today, today)[0], "none_pending": race_move.pending(db, today)}
    move(later)
    out["pending"] = race_move.pending(db, today)[event["id"]][0]
    saved.apply_update(db, plan_id, today=today)
    out["after_update"] = race_move.pending(db, today)
    move(race_day)
    saved.apply_update(db, plan_id, today=today)
    return out


def _own_race(db, goals, saved, day, today) -> dict:
    """Plan whose race is entered by hand, then a second one for the same race, then one that cannot be made."""
    from app.plan.service import manual_race_name, plan_payload

    settings = {"race_date": day, "race_km": 21.1, "race_kind": "road", "race_priority": "B", "runs_per_week": 5}
    preview = plan_payload(db, today=today, **settings)["plan"]["weeks"]
    plan_id = saved.create_plan(db, manual_race_name(day), settings)["id"]
    plan = saved.load_plan(db, plan_id, today)
    event_id = plan["saved"]["params"]["event_id"]
    event = next(e for e in goals.list_events(db) if e["id"] == event_id)
    n = len(goals.list_events(db))
    saved.create_plan(db, "Same race", settings)
    second = len(goals.list_events(db)) - n
    again = plan_payload(db, today=today, **settings)["plan"]
    refused = saved.create_plan(db, "Too long", {**settings, "race_date": day + timedelta(days=7), "race_km": 250.0,
                                                 "race_kind": "trail", "race_gain_m": 12000})
    refused_adds = len(goals.list_events(db)) - n - second
    goals.update_event(db, event_id, event["name"], day + timedelta(weeks=2), 21.1, None, priority="B", kind="road")
    saved.apply_update(db, plan_id, today=today)
    return {"race": [event["name"], event["distance_km"], event["priority"], event["from_plan"]],
            "change": plan["saved"]["race_change"],
            "same_weeks": [w["target_km"] for w in plan["plan"]["weeks"]] == [w["target_km"] for w in preview],
            "again": [w["target_km"] for w in again["weeks"]] == [w["target_km"] for w in preview] and not again.get("season_plan"),
            "second_adds": second, "refused": refused, "refused_adds": refused_adds,
            "moved": saved.load_plan(db, plan_id, today)["race"]["event_date"], "moved_expected": (day + timedelta(weeks=2)).isoformat(),
            "still_marked": next(e for e in goals.list_events(db) if e["id"] == event_id)["from_plan"]}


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
        out["move"] = _move(db, goals, saved, event, plan_id, race_day, created)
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
        out["own"] = _own_race(db, goals, saved, monday + timedelta(weeks=14, days=6), created)
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run(), default=str))
