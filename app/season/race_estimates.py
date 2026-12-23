"""Time estimate of each upcoming race, shown in the Calendar tab.

- Road (up to ROAD_MAX_KM): the prediction of the Analysis tab (app.fitness.race_prediction) on the race's
  own distance: today's MAS and the share of it sustainable over the distance, from the last weeks.
- Trail: the range of the trail estimate (app.fitness.trail_estimate) from the trail results, with the cut-off
  margin, and the experience warnings (app.season.safety).
- Other sports and road ultras: none.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.fitness.level import current_level
from app.fitness.race_prediction import predict_distance
from app.fitness.trail_estimate import estimate as trail_estimate
from app.fitness.trail_history import trail_history
from app.goals import races
from app.season.model import SeasonRace
from app.season.safety import experience_gate, xl_a_race_gate

ROAD_MAX_KM = 45.0  # beyond, a road race is planned as an ultra: no road time equivalence


def race_estimates(db: Session, events: list[dict], today: date | None = None) -> dict[int, dict]:
    """{race id: {"estimate": dict or None, "warnings": [str]}} for the planned races from today."""
    today = today or date.today()
    upcoming = [e for e in events if e["event_date"] >= today.isoformat() and (e.get("status") or "planned") == "planned"
                and e.get("kind") != "other"]
    if not upcoming:
        return {}
    level = current_level(db, today)
    outings = None
    seasons = [SeasonRace.from_event(e) for e in upcoming if e.get("kind") == "trail"]
    xl = xl_a_race_gate(seasons)
    out = {}
    for e in upcoming:
        distance = e.get("distance_km")
        estimate, warnings = None, []
        if e.get("kind") == "trail":
            outings = trail_history(db, today)["outings"] if outings is None else outings
            result = trail_estimate(outings, e.get("km_effort"), today, e.get("cutoff_h"))
            if result["available"]:
                estimate = {"kind": "trail", **{k: result[k] for k in ("low_s", "mid_s", "high_s") if k in result},
                            "finish_only": result["kind"] == "finish",
                            "cutoff_level": (result.get("cutoff") or {}).get("level")}
            gate = experience_gate(races.itra_category(e.get("km_effort")), outings, today)
            warnings = [g["message"] for g in (gate, xl if xl and e["id"] in xl["race_ids"] else None) if g]
        elif level and distance and distance <= ROAD_MAX_KM:
            times = predict_distance(db, races.road_goal_key(distance), distance, level, today)
            estimate = {"kind": "road", **{k: times[k] for k in ("low_s", "mid_s", "high_s")}}
        out[e["id"]] = {"estimate": estimate, "warnings": warnings}
    return out
