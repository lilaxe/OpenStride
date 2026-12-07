"""Health tab: daily health data from the watch (Garmin) over the selected period."""

from datetime import date

from fastapi import APIRouter

from app.api.deps import DbSession
from app.fitness.period import clamp_weeks
from app.health.summary import get_health
from app.health.load_recovery import load_recovery

router = APIRouter(prefix="/api/health")


@router.get("")
def health(db: DbSession, weeks: int = 12):
    """Period averages vs previous period, and series for the charts."""
    return get_health(db, clamp_weeks(weeks), date.today())


@router.get("/load")
def health_load(db: DbSession, weeks: int = 12):
    """Sleep / HRV crossed with load: nights after a hard vs easy day, HRV and load ratio
    per week (8 weeks minimum)."""
    return load_recovery(db, clamp_weeks(weeks), date.today())
