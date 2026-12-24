"""Facts about the current week of the latest saved plan, for the "Training comment" coach mode:
planned workouts with their tracking status (app.plan.tracking) and adherence."""

from datetime import date

from sqlalchemy.orm import Session

from app.plan import saved

KIND_LABELS = {"E": "easy run", "Q": "quality workout", "L": "long run", "T": "test race"}


def training_week_facts(db: Session, today: date) -> dict:
    """Current week of the most recently updated saved plan; `available: False` without a plan."""
    plans = saved.list_plans(db)
    if not plans:
        return {"available": False}
    saved.follow(db, plans[0]["id"], today)
    data = saved.load_plan(db, plans[0]["id"], today)
    if not data or not data.get("plan"):
        return {"available": False}
    plan = data["plan"]
    week = next((w for w in plan["weeks"] if any(d["date"] == today.isoformat() for d in w["days"])), None)
    if week is None:
        return {"available": False}
    workouts = []
    for d in week["days"]:
        for s in d["sessions"]:
            if s["kind"] not in KIND_LABELS:
                continue
            kind = f"{s['season_race']} race" if s.get("season_race") else KIND_LABELS[s["kind"]]  # B / C race
            item = {"day": d["day"], "type": kind, "name": s.get("name"), "planned_km": s.get("total_km")}
            t = s.get("tracking")
            if t:
                item["status"] = t["status"]
                if "done_km" in t:
                    item.update(done_km=t["done_km"], gap_pct=t["delta_pct"])
            elif d["date"] > today.isoformat():
                item["status"] = "upcoming"
            workouts.append(item)
    adherence = plan.get("adherence") or {}
    return {
        "available": True,
        "plan": data["saved"]["name"],
        "race": (data.get("race") or {}).get("name"),
        "week": f"{week['index']} of {len(plan['weeks'])}",
        "phase": week.get("phase_label"),
        "recovery_week": bool(week.get("recovery_week")),
        "planned_km": week.get("planned_km"),
        "done_km_so_far": week.get("done_km"),
        # trail week: volume in km-effort (km + D+ / 100)
        **({"planned_effort_km": week["planned_effort_km"], "done_effort_km_so_far": week.get("done_effort_km")}
           if "planned_effort_km" in week else {}),
        "workouts": workouts,
        "adherence_week": week.get("adherence"),
        "adherence_plan": {k: adherence.get(k) for k in ("count", "done", "partial", "missed", "km_pct")} if adherence else None,
    }
