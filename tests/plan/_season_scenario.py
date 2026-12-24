"""Saved plan and season races (V2-2.7), run in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py): a plan saved without B / C races, then a B race added and removed in Calendar.

Prints one JSON document read by test_saved_season.py."""

import json
from datetime import date, timedelta

from app.db.database import SessionLocal, init_db
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock


def _weeks(plan: dict) -> list:
    return [[w["monday"], w["target_km"], [[s["kind"], s.get("id")] for d in w["days"] for s in d["sessions"]]]
            for w in plan["weeks"]]


def run() -> dict:
    from app.goals import service as goals
    from app.plan import saved, saved_edits

    monday = TODAY - timedelta(days=TODAY.weekday())
    race_day = monday + timedelta(weeks=14, days=6)
    b_day = monday + timedelta(weeks=7, days=6)
    db = SessionLocal()
    try:
        out = {"b_day": b_day.isoformat()}
        params = {"goal": "half", "race_date": race_day.isoformat(), "race_km": 21.0975, "runs_per_week": 5}
        plan_id = saved.create_plan(db, "Season test", params)["id"]
        stored = json.loads(db.get(saved.SavedPlan, plan_id).payload_json)
        loaded = saved.load_plan(db, plan_id, TODAY)
        out["opens_unchanged"] = _weeks(loaded["plan"]) == _weeks(stored["plan"])
        out["change_before"] = loaded["saved"]["season_change"]
        row = db.get(saved.SavedPlan, plan_id)
        base = _weeks(saved._candidate(db, row, TODAY)["stored"]["plan"])  # update without the B race

        event = goals.add_event(db, "City 10 km", b_day, 10.0, None, priority="B", kind="road")
        loaded = saved.load_plan(db, plan_id, TODAY)
        out["still_unchanged"] = _weeks(loaded["plan"]) == _weeks(stored["plan"])
        out["change_after_add"] = loaded["saved"]["season_change"]
        preview = saved.preview_update(db, plan_id, TODAY)
        out["preview_summary"] = preview["summary"]
        with_b = _weeks(saved._candidate(db, row, TODAY)["stored"]["plan"])
        out["weeks_changed_by_b"] = [a[0] for a, b in zip(base, with_b, strict=True) if a != b]
        saved.apply_update(db, plan_id, today=TODAY)
        loaded = saved.load_plan(db, plan_id, TODAY)
        out["change_after_update"] = loaded["saved"]["season_change"]
        out["race_sessions"] = [[d["date"], s["name"], s["season_race"]] for w in loaded["plan"]["weeks"]
                                for d in w["days"] for s in d["sessions"] if s.get("season_race")]
        out["versions"] = [v["summary"] for v in saved.list_versions(db, plan_id)]

        # an edit after the update (a quality workout moved one day later): the comparison of the first version
        # with the current one applies the current schedule changes on both sides, so it does not move
        first = saved.list_versions(db, plan_id)[-1]

        def compared():
            diff = saved.version_view(db, plan_id, first["id"], TODAY)["diff"]
            return [[w["monday"], w["sessions_changed"], [d["date"] for d in w["days"] if d["changed"]]] for w in diff["weeks"]]

        out["diff_before_edit"] = compared()
        days = [d for w in loaded["plan"]["weeks"] for d in w["days"] if d["date"] > (TODAY + timedelta(days=14)).isoformat()]
        q_day = next(d for i, d in enumerate(days[:-1]) if [s["kind"] for s in d["sessions"]] == ["Q"]
                     and not days[i + 1]["sessions"])
        target = (date.fromisoformat(q_day["date"]) + timedelta(days=1)).isoformat()
        out["edit_refused"] = saved_edits.set_overrides(db, plan_id, {target: {"kind": "Q", "from": q_day["date"]}}, TODAY)
        out["diff_after_edit"] = compared()
        out["edited_days"] = [q_day["date"], target]
        saved_edits.reset_overrides(db, plan_id, TODAY)

        goals.delete_event(db, event["id"])
        out["change_after_delete"] = saved.load_plan(db, plan_id, TODAY)["saved"]["season_change"]
        out["preview_after_delete"] = saved.preview_update(db, plan_id, TODAY)["summary"]
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps(run()))
