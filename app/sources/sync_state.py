"""Sync state shared by the sources: last sync date, purge of other sources."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import HISTORY_START_DATE
from app.db.database import SessionLocal
from app.db.models import Activity, ActivityLaps, ActivityStream, AppSetting

LAST_SYNC_SETTING = "last_sync"
HISTORY_START_SETTING = "history_start"
DEFAULT_FIRST_SYNC_WEEKS = 104  # period offered at the first sync
IMPORT_SOURCE = "import"  # Activity.source of the activities imported from files (see app.imports)
IMPORT_DUPLICATE_WINDOW_S = 120  # same start (+/-) = the same activity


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


def drop_imported_duplicates(db: Session) -> int:
    """Delete the imported activities that a sync has since brought itself (same start time, within
    IMPORT_DUPLICATE_WINDOW_S): the synced one is kept, so the run counts once. Called within the sync
    transaction, after the upsert."""
    imported = db.query(Activity).filter(Activity.source == IMPORT_SOURCE).all()
    if not imported:
        return 0
    window = timedelta(seconds=IMPORT_DUPLICATE_WINDOW_S)
    ids = []
    for act in imported:
        if act.start_date is None:
            continue
        twin = (db.query(Activity.id)
                .filter(or_(Activity.source.is_(None), Activity.source != IMPORT_SOURCE))
                .filter(Activity.start_date >= act.start_date - window, Activity.start_date <= act.start_date + window)
                .first())
        if twin:
            ids.append(act.id)
    if ids:
        for model in (ActivityStream, ActivityLaps):
            db.query(model).filter(model.activity_id.in_(ids)).delete(synchronize_session=False)
        db.query(Activity).filter(Activity.id.in_(ids)).delete(synchronize_session=False)
    return len(ids)
