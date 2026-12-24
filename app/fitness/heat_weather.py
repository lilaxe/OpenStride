"""Weather of the easy runs read by the heat curve (app.fitness.footing_heat), fetched in the background: the
Analysis tab is displayed with the weather already stored."""

import threading
import time
from datetime import date

from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.fitness import footing_heat
from app.weather.cache import fetch_missing

BATCH = 40  # Open-Meteo calls between two saves
MAX_RUNS = 400  # calls of one filling
RETRY_S = 600  # no new filling before (network down, runs too recent for the archive)

_running = threading.Lock()
_last_start: float | None = None


def filling() -> bool:
    return _running.locked()


def start(db: Session, today: date) -> bool:
    """Start a filling if easy runs lack their weather. True while one is running."""
    global _last_start
    if filling():
        return True
    if _last_start is not None and time.monotonic() - _last_start < RETRY_S:
        return False
    if not footing_heat.without_weather(db, today) or not _running.acquire(blocking=False):
        return filling()
    _last_start = time.monotonic()
    threading.Thread(target=_fill, args=(today,), name="heat-weather", daemon=True).start()
    return True


def _fill(today: date) -> None:
    try:
        with SessionLocal() as db:
            runs = footing_heat.without_weather(db, today)[:MAX_RUNS]
            for k in range(0, len(runs), BATCH):
                if not fetch_missing(db, runs[k:k + BATCH]):
                    break  # API unreachable: next filling
    finally:
        _running.release()
