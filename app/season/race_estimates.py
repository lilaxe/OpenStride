"""Time estimate of each upcoming race, shown in the Calendar tab.

- Road (up to ROAD_MAX_KM): the prediction of the Analysis tab (app.fitness.race_prediction) on the race's
  own distance: today's MAS and the share of it sustainable over the distance, from the last weeks.
- Trail: the range of the trail estimate (app.fitness.trail_estimate) from the trail results, else from the MAS, with the
  cut-off margin, and the experience warnings (app.season.safety).
- Other sports and road ultras: none.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.fitness.level import current_level
from app.fitness.race_prediction import flat_time, predict_distance
from app.fitness.trail_estimate import estimate as trail_estimate
from app.fitness.trail_history import trail_history
from app.goals import races
from app.season.model import SeasonRace
from app.season.safety import experience_gate, xl_a_race_gate

ROAD_MAX_KM = 45.0  # beyond, a road race is planned as an ultra: no road time equivalence


def _trail_race(e: dict, outings: list, xl: dict | None, road: dict | None, today: date) -> tuple[dict | None, list[str]]:
    """Estimate of a trail race, and the warnings about the experience it asks for."""
    estimate, result = None, trail_estimate(outings, e.get("km_effort"), today, e.get("cutoff_h"), road=road)
    if result["available"]:
        estimate = {"kind": "trail", **{k: result[k] for k in ("low_s", "mid_s", "high_s") if k in result},
                    "finish_only": result["kind"] == "finish", "method": result["method"],
                    "cutoff_level": (result.get("cutoff") or {}).get("level")}
    gate = experience_gate(races.itra_category(e.get("km_effort")), outings, today)
    return estimate, [g["message"] for g in (gate, xl if xl and e["id"] in xl["race_ids"] else None) if g]


def _road_race(db: Session, distance: float | None, level, today: date) -> dict | None:
    """Estimate of a road race up to ROAD_MAX_KM."""
    if not level or not distance or distance > ROAD_MAX_KM:
        return None
    times = predict_distance(db, races.road_goal_key(distance), distance, level, today)
    return {"kind": "road", **{k: times[k] for k in ("low_s", "mid_s", "high_s")}}


def race_estimates(db: Session, events: list[dict], today: date | None = None) -> dict[int, dict]:
    """{race id: {"estimate": dict or None, "warnings": [str]}} for the planned races from today."""
    today = today or date.today()
    upcoming = [e for e in events if e["event_date"] >= today.isoformat() and (e.get("status") or "planned") == "planned"
                and e.get("kind") != "other"]
    if not upcoming:
        return {}
    level = current_level(db, today)
    trails = [e for e in upcoming if e.get("kind") == "trail"]
    outings = trail_history(db, today)["outings"] if trails else []
    xl = xl_a_race_gate([SeasonRace.from_event(e) for e in trails])
    out = {}
    for e in upcoming:
        estimate, warnings = (_trail_race(e, outings, xl, flat_time(db, e.get("km_effort"), level, today), today) if e.get("kind") == "trail"
                              else (_road_race(db, e.get("distance_km"), level, today), []))
        out[e["id"]] = {"estimate": estimate, "warnings": warnings}
    return out
