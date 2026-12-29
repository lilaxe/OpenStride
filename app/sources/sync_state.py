"""Sync state shared by the sources: last sync date, purge of other sources."""

import json
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import HISTORY_START_DATE
from app.db.database import SessionLocal
from app.db.identity import WINDOW, compatible, move_exclusion
from app.db.models import Activity, ActivityFeedback, ActivityLaps, ActivityStream, AppSetting, RaceEvent, StrengthLog

LAST_SYNC_SETTING = "last_sync"
HISTORY_START_SETTING = "history_start"
DEFAULT_FIRST_SYNC_WEEKS = 104  # period offered at the first sync
IMPORT_SOURCE = "import"  # Activity.source of the activities imported from files (see app.imports)


def listed_from(source: str) -> str | None:
    """ISO date from which a complete listing of the source has been read (None: never). A history
    period starting earlier than this date must be listed again."""
    db = SessionLocal()
    try:
        row = db.get(AppSetting, f"{source}_listed_from")
        return row.value if row else None
    finally:
        db.close()


def set_listed_from(db: Session, source: str, start: str) -> None:
    """Remember the start date of a complete listing (in the caller's transaction, no commit)."""
    db.merge(AppSetting(key=f"{source}_listed_from", value=start))


def history_start() -> str:
    """ISO start date of the synced history: chosen at the first sync
    (`history_start` setting), otherwise HISTORY_START_DATE from private/.env."""
    db = SessionLocal()
    try:
        row = db.get(AppSetting, HISTORY_START_SETTING)
        return row.value if row else HISTORY_START_DATE
    finally:
        db.close()


def is_first_sync() -> bool:
    """True as long as no activity is in the database and no sync has succeeded."""
    db = SessionLocal()
    try:
        return db.get(AppSetting, LAST_SYNC_SETTING) is None and db.query(Activity.id).first() is None
    finally:
        db.close()


def set_history_weeks(weeks: int) -> str:
    """Set the start of the history `weeks` weeks before the Monday of the current week
    (whole weeks). Return the stored ISO date."""
    monday = date.today() - timedelta(days=date.today().weekday())
    start = (monday - timedelta(weeks=weeks - 1)).isoformat()
    db = SessionLocal()
    try:
        db.merge(AppSetting(key=HISTORY_START_SETTING, value=start))
        db.commit()
    finally:
        db.close()
    return start


def last_sync() -> str | None:
    """ISO date (UTC) of the last successful sync. Before the first call to
    mark_synced(): most recent update date of the activities."""
    db = SessionLocal()
    try:
        row = db.get(AppSetting, LAST_SYNC_SETTING)
        if row:
            return row.value
        latest = db.query(func.max(Activity.synced_at)).scalar()
        return latest.replace(tzinfo=timezone.utc).isoformat(timespec="seconds") if latest else None
    finally:
        db.close()


def mark_synced(db: Session) -> None:
    """Store the sync time (in the caller's transaction, no commit)."""
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row = db.get(AppSetting, LAST_SYNC_SETTING)
    if row:
        row.value = stamp
    else:
        db.add(AppSetting(key=LAST_SYNC_SETTING, value=stamp))


def purge_other_sources(db: Session, source: str) -> int:
    """Delete the activities (and their cached streams) of a source other than `source`.

    The database keeps one source at a time: the same run recorded on Garmin and
    Strava would have two different ids and count twice in all computations. Called
    within the sync transaction, so nothing is deleted if the sync fails.
    Activity.source NULL = activities synced from Strava before Garmin was added.
    Imported activities (source "import", added by hand from files) are never purged.
    """
    if source == "strava":
        other = Activity.source.isnot(None) & (Activity.source != "strava") & (Activity.source != IMPORT_SOURCE)
    else:
        other = or_(Activity.source.is_(None), Activity.source.notin_([source, IMPORT_SOURCE]))
    ids = [row.id for row in db.query(Activity.id).filter(other)]
    if not ids:
        return 0
    db.query(ActivityStream).filter(ActivityStream.activity_id.in_(ids)).delete(synchronize_session=False)
    db.query(Activity).filter(Activity.id.in_(ids)).delete(synchronize_session=False)
    return len(ids)


def _merge_import(db: Session, old: Activity, new: Activity) -> bool:
    """Preserve independent user edits. Conflicting edits require manual reconciliation."""
    feedback = db.get(ActivityFeedback, old.id)
    if feedback and db.get(ActivityFeedback, new.id):
        return False
    if old.category_override and new.category_override and old.category_override != new.category_override:
        return False
    if feedback:
        feedback.activity_id = new.id
    if old.category_override and not new.category_override:
        new.type_original = f"{new.type}|{new.sport_type}"
        new.category_override, new.type, new.sport_type = old.category_override, old.type, old.sport_type
    if old.elevation_choice and not new.elevation_choice:  # D+ read again on request; the one of `new` to return to
        new.elevation_recorded_json = json.dumps([new.total_elevation_gain, new.elevation_loss_m, new.elevation_loss_source])
        for field in ("elevation_choice", "total_elevation_gain", "elevation_loss_m", "elevation_loss_source"):
            setattr(new, field, getattr(old, field))
    if len(old.summary_polyline or "") > len(new.summary_polyline or ""):
        new.summary_polyline = old.summary_polyline
    move_exclusion(db, old.id, new.id)
    for model in (RaceEvent, StrengthLog):
        db.query(model).filter(model.activity_id == old.id).update({model.activity_id: new.id})
    for model, fields in ((ActivityStream, ("time_json", "heartrate_json", "distance_json", "altitude_json")),
                          (ActivityLaps, ("laps_json",))):
        source = db.get(model, old.id)
        if source is None:
            continue
        target = db.get(model, new.id)
        # Keep a complete stream together, never mix samples from different recordings.
        def score(row):
            return sum(len(getattr(row, field) or "") for field in fields)
        if target is None and score(source):
            source.activity_id = new.id
        else:
            if target and score(source) > score(target):
                for field in fields:
                    setattr(target, field, getattr(source, field))
            db.delete(source)
    db.delete(old)
    return True


def drop_imported_duplicates(db: Session) -> int:
    """Match both directions in two narrow reads. Load full records only for unique matches."""
    db.flush()
    query = db.query(Activity.id, Activity.type, Activity.start_date, Activity.distance_m,
                     Activity.elapsed_time_s, Activity.moving_time_s).filter(Activity.start_date.isnot(None))
    imports = query.filter(Activity.source == IMPORT_SOURCE).order_by(Activity.start_date).all()
    if not imports:
        return 0
    rows = (query.filter(or_(Activity.source.is_(None), Activity.source != IMPORT_SOURCE),
                         Activity.start_date.between(imports[0].start_date - WINDOW, imports[-1].start_date + WINDOW))
            .order_by(Activity.start_date).all())
    dates = [row.start_date for row in rows]
    matches, counts = {}, Counter()
    for a in imports:
        start, end = bisect_left(dates, a.start_date - WINDOW), bisect_right(dates, a.start_date + WINDOW)
        candidates = [b.id for b in rows[start:end] if compatible(a, b)]
        counts.update(candidates)
        if len(candidates) == 1:
            matches[a.id] = candidates[0]
    merged = sum(_merge_import(db, db.get(Activity, old), db.get(Activity, new))
                 for old, new in matches.items() if counts[new] == 1)
    db.flush()
    return merged
