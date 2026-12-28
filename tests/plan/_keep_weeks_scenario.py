"""Updates refused for some weeks of a saved plan, in a subprocess on a seeded temporary database (see
tests/fitness/_scenario.py). Prints one JSON document read by test_keep_weeks.py."""

import json
from datetime import date, timedelta

from app.db.database import SessionLocal, init_db
from app.db.models import SavedPlan
from tests.fitness._scenario import TODAY, seed
from tests.fitness.frozen_date import freeze_app_clock

MONDAY = TODAY - timedelta(days=TODAY.weekday())
SHOWN = ("kept_as_is", "done_km", "done_effort_km", "adherence", "dplus", "vertical_done", "done", "past", "strength_done")
RACES = {"road": {"goal": "half", "race_date": (MONDAY + timedelta(weeks=14, days=6)).isoformat(), "race_km": 21.0975,
                  "runs_per_week": 5, "target_s": 6000},
         "trail": {"race_date": (MONDAY + timedelta(weeks=16, days=6)).isoformat(), "race_km": 45.0, "race_kind": "trail",
                   "race_gain_m": 2200, "race_loss_m": 2200, "runs_per_week": 5}}


def _weeks(db, plan_id: int) -> dict:
    """Content of each stored week, without its mark nor what is read again at each display (runs done)."""
    plan = json.loads(db.get(SavedPlan, plan_id, populate_existing=True).payload_json)["plan"]
    return {w["monday"]: {**{k: v for k, v in w.items() if k not in SHOWN}, "days": [
        {k: v for k, v in d.items() if k not in SHOWN} for d in w["days"]]} for w in plan["weeks"]}


def _kept(db, plan_id: int) -> list[str]:
    from app.plan.saved_progress import kept_weeks

    return sorted(kept_weeks(json.loads(db.get(SavedPlan, plan_id, populate_existing=True).payload_json)["plan"]))


def run(params: dict) -> dict:
    from app.fitness import cache, physio_settings
    from app.plan import saved, saved_settings

    db = SessionLocal()
    try:
        plan_id = saved.create_plan(db, "Chosen weeks", params)["id"]
        before = _weeks(db, plan_id)
        preview = saved.preview_options(db, plan_id, {"quality_delta": -1}, TODAY)
        changed = [w["monday"] for w in preview["weeks"]]
        refused = changed[2:4]
        applied = saved.apply_options(db, plan_id, {"quality_delta": -1}, preview["base_version"], TODAY, keep=refused)
        after = _weeks(db, plan_id)
        out = {"keepable": [w["keepable"] for w in preview["weeks"]], "refused": refused, "kept": _kept(db, plan_id),
               "refused_same": [before[m] == after[m] for m in refused],
               "others_changed": [before[m] != after[m] for m in changed if m not in refused],
               "applied": [w["monday"] for w in applied["weeks"]], "changed": changed, "summary": applied["summary"]}

        physio_settings.save(db, {"vo2max_pct": 5.0})
        cache.invalidate()
        saved.follow(db, plan_id, TODAY)
        followed = _weeks(db, plan_id)
        out["automatic"] = {"kept": _kept(db, plan_id), "refused_same": [before[m] == followed[m] for m in refused],
                            "others_changed": any(after[m] != followed[m] for m in changed if m not in refused)}

        again = saved.preview_update(db, plan_id, TODAY)
        out["again"] = [w["monday"] for w in again["weeks"] if w["kept"]]
        version = saved.list_versions(db, plan_id)[0]["id"]

        saved_settings.set_week_settings(db, plan_id, refused[0], adjust=-1, today=TODAY)
        out["own_setting"] = _kept(db, plan_id)
        saved.apply_update(db, plan_id, today=TODAY, keep=[])
        out["accepted"] = {"kept": _kept(db, plan_id), "changed": _weeks(db, plan_id)[refused[1]] != before[refused[1]]}

        saved.restore_version(db, plan_id, version)
        out["restored"] = _kept(db, plan_id)
        row = db.get(SavedPlan, plan_id)
        p = json.loads(row.params_json)
        p.pop("event_id", None)  # the race moves by a week
        p["race_date"] = (date.fromisoformat(p["race_date"]) + timedelta(weeks=1)).isoformat()
        row.params_json = json.dumps(p)
        db.commit()
        moved = saved.preview_update(db, plan_id, TODAY)
        out["moved_keepable"] = any(w["keepable"] for w in moved["weeks"])
        saved.apply_update(db, plan_id, today=TODAY)
        out["moved_kept"] = _kept(db, plan_id)
        physio_settings.save(db, {"vo2max_pct": 0.0})
        cache.invalidate()
        return out
    finally:
        db.close()


if __name__ == "__main__":
    freeze_app_clock()
    init_db()
    seed()
    print(json.dumps({name: run(params) for name, params in RACES.items()}))
