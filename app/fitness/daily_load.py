"""Daily training load (run, ride, hike), without second-by-second streams.

Load of an activity: moving minutes × HR zone number of its average HR (simplified
Edwards; without HR: zone 2). Used by the Health tab (nights after a hard day) and by the curve
form / fatigue of the Load tab.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.activity_types import HIKE_TYPES, RIDE_TYPES, RUN_TYPES
from app.fitness.run_type import classify_run
from app.fitness.zones_cache import get_hr_zones

HARD_RUN_TYPES = {"interval", "threshold", "race"}


def zone_of(hr: float | None, zones: list[dict] | None) -> int:
    """Zone number (1-5) of an average HR; 2 without HR nor zones (moderate effort by default)."""
    if not hr or not zones:
        return 2
    for i, z in enumerate(zones, start=1):
        if z.get("max") in (None, -1) or hr <= z["max"]:
            return min(i, 5)
    return min(len(zones), 5)


def daily_loads(db: Session, start: date, end: date) -> tuple[dict[date, float], set[date]]:
    """Load per day of [start, end] and days with a hard running workout (quality, race)."""
    zones = get_hr_zones(db)
    rows = (
        db.query(Activity)
        .filter(Activity.type.in_(RUN_TYPES | RIDE_TYPES | HIKE_TYPES),
                Activity.start_date_local >= datetime.combine(start, datetime.min.time()),
                Activity.start_date_local < datetime.combine(end + timedelta(days=1), datetime.min.time()))
        .all()
    )
    loads: dict[date, float] = defaultdict(float)
    hard_runs: set[date] = set()
    for a in rows:
        day = a.start_date_local.date()
        loads[day] += (a.moving_time_s or 0) / 60 * zone_of(a.average_heartrate, zones)
        if a.type in RUN_TYPES and classify_run(a) in HARD_RUN_TYPES:
            hard_runs.add(day)
    return dict(loads), hard_runs
