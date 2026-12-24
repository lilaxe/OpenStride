"""Detail of a plan workout (exploration): what was planned, what was run that day,
and, for a workout with reps (quality, long run with blocks), each planned rep compared with the corresponding watch lap.

Laps: cache app.fitness.laps_cache (original Garmin file); reps and comparison: app.fitness.laps;
each planned step paired with its laps: app.fitness.phases.
"""

from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.activity_types import RUN_TYPES
from app.fitness.laps import compare, lap_detection, planned_efforts
from app.fitness.laps_cache import get_or_fetch_laps
from app.fitness.phases import phases
from app.fitness.run_type import run_type_info


def session_detail(db: Session, day: date, blocks: list[dict] | None) -> dict:
    """Runs of the day with their laps, compared with the planned reps (`blocks`: `fit`
    of the plan workout)."""
    planned, how = planned_efforts(blocks or []), lap_detection(blocks or [])
    rows = (
        db.query(Activity)
        .filter(Activity.type.in_(RUN_TYPES),
                Activity.start_date_local >= datetime.combine(day, datetime.min.time()),
                Activity.start_date_local < datetime.combine(day + timedelta(days=1), datetime.min.time()))
        .order_by(Activity.start_date_local)
        .all()
    )
    runs = []
    for a in rows:
        laps = get_or_fetch_laps(a, db)
        annotated, summary = compare(laps, planned, how) if laps else ([], None)
        runs.append({
            "id": a.id, "name": a.name, "distance_km": round((a.distance_m or 0) / 1000, 2),
            "moving_time_s": a.moving_time_s, "average_heartrate": a.average_heartrate,
            "gain_m": round(a.total_elevation_gain) if a.total_elevation_gain else None,
            "descent_m": round(a.elevation_loss_m) if a.elevation_loss_m is not None else None,
            "run_type": run_type_info(a), "laps": annotated, "summary": summary,
            "laps_available": laps is not None,
            "phases": phases(laps, blocks or []) if laps else None,  # planned step <-> laps
        })
    return {"date": day.isoformat(), "planned_efforts": planned, "runs": runs}
