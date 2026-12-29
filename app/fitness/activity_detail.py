"""Detail of an activity (window opened from the Overview tab): summary and watch laps,
effort laps identified as in the detail of a plan workout (app.fitness.laps)."""

from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityFeedback
from app.fitness import mas_test_activity
from app.fitness.activity_category import category_of
from app.fitness.activity_types import RUN_TYPES
from app.fitness.elevation import estimable
from app.fitness.run_type import run_type_info
from app.fitness.laps import compare
from app.fitness.laps_cache import get_or_fetch_laps


def activity_detail(db: Session, activity_id: int) -> dict | None:
    """Summary + annotated laps (pace, effort) of an activity; None if it does not exist."""
    a = db.get(Activity, activity_id)
    if a is None:
        return None
    laps = get_or_fetch_laps(a, db)
    annotated, summary = compare(laps, []) if laps else ([], None)
    is_run = a.type in RUN_TYPES
    fb = db.get(ActivityFeedback, a.id)
    return {
        "id": a.id,
        "name": a.name,
        "type": a.type,
        "is_run": is_run,
        "start_date_local": a.start_date_local.isoformat() if a.start_date_local else None,
        "distance_km": round((a.distance_m or 0) / 1000, 2),
        "moving_time_s": a.moving_time_s,
        "elapsed_time_s": a.elapsed_time_s,
        "elevation_m": a.total_elevation_gain,
        "elevation_loss_m": a.elevation_loss_m,
        "elevation_loss_source": a.elevation_loss_source,
        "elevation_choice": a.elevation_choice,  # reading chosen by the athlete, None = as recorded
        "elevation_estimable": estimable(a),
        "has_track": bool(a.summary_polyline),
        "vertical_m": fb.vertical_m if fb else None,
        "mas_test": fb.mas_test if fb else None,  # app.fitness.mas_test
        "mas_testable": mas_test_activity.allowed(a),
        # category (run / trail / hike / other) the athlete can change, None for the other sports
        "category": category_of(a),
        "category_chosen": bool(a.category_override),
        "indoor": a.start_lat is None and not a.summary_polyline,  # no GPS track: treadmill, stairs, gym
        "average_speed": a.average_speed,
        "max_speed": a.max_speed,
        "average_heartrate": a.average_heartrate,
        "max_heartrate": a.max_heartrate,
        "average_cadence": a.average_cadence,
        "run_type": run_type_info(a) if is_run else None,
        "laps": annotated,
        "summary": summary,
        "laps_available": laps is not None,
    }
