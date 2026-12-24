"""Detected races removed manually (Analysis tab): runs no segment of which can
serve as a reference race time nor as recent speed.

Safety net when automatic detection (tagged race, steadiness, fast / slow
alternation of intervals, see app.fitness.aerobic_fitness) lets a workout through.
Stored in the database (app_settings, key `excluded_efforts`): list of run ids.
"""

import json

from sqlalchemy.orm import Session

from app.db.identity import EXCLUDED_EFFORTS as KEY
from app.db.models import AppSetting


def get(db: Session) -> set[int]:
    row = db.get(AppSetting, KEY)
    return set(json.loads(row.value)) if row else set()


def set_excluded(db: Session, activity_id: int, excluded: bool) -> set[int]:
    """Remove (excluded=True) or restore a run; return the updated set."""
    ids = get(db)
    if excluded:
        ids.add(activity_id)
    else:
        ids.discard(activity_id)
    row = db.get(AppSetting, KEY)
    if ids:
        if row is None:
            row = AppSetting(key=KEY, value="")
            db.add(row)
        row.value = json.dumps(sorted(ids))
    elif row is not None:
        db.delete(row)
    db.commit()
    return ids
