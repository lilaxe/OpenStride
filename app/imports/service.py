"""Storage of imported activities.

An imported activity has `source = "import"`: a sync never deletes it (see sync_state.purge_other_sources),
and it works with or without a connected source. Its id is derived from its start time (negative, so
it cannot collide with a Garmin / Strava id): importing the same file twice is a no-op.
Streams and laps are stored at import time, since there is no source to download them from later.
"""

import gzip
import io
import json
import zipfile
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.identity import WINDOW, compatible
from app.db.models import Activity, ActivityLaps, ActivityStream, DeletedActivity
from app.garmin.fit import encode_polyline
from app.imports.parse import ImportFileError, parse_file

SOURCE = "import"
SUPPORTED = (".fit", ".tcx", ".gpx")
# File sport -> (type, sport_type), Strava vocabulary (like app.garmin.mapping.TYPE_MAP)
_SPORTS = {
    "running": ("Run", "Run"),
    "run": ("Run", "Run"),
    "walking": ("Walk", "Walk"),
    "walk": ("Walk", "Walk"),
    "hiking": ("Hike", "Hike"),
    "hike": ("Hike", "Hike"),
    "cycling": ("Ride", "Ride"),
    "biking": ("Ride", "Ride"),
    "ride": ("Ride", "Ride"),
    "swimming": ("Swim", "Swim"),
    "swim": ("Swim", "Swim"),
}
_SUB_SPORTS = {
    "treadmill": ("Workout", "Treadmill"),  # indoor: category "other", like the Garmin treadmill
    "trail": ("Run", "TrailRun"),
    "virtual_activity": None,  # resolved below with the sport
    "mountain": ("Ride", "MountainBikeRide"),
    "gravel_cycling": ("Ride", "GravelRide"),
    "indoor_cycling": ("VirtualRide", "VirtualRide"),
    "e_bike_fitness": ("EBikeRide", "EBikeRide"),
    "e_bike_mountain": ("EBikeRide", "EMountainBikeRide"),
    "strength_training": ("WeightTraining", "WeightTraining"),
    "yoga": ("Yoga", "Yoga"),
    "pilates": ("Pilates", "Pilates"),
}
_DEFAULT_NAMES = {"Run": "Run", "Ride": "Ride", "Walk": "Walk", "Hike": "Hike", "Swim": "Swim"}


def activity_type(sport: str | None, sub_sport: str | None) -> tuple[str, str]:
    """(type, sport_type) in the Strava vocabulary; unknown sport = "Workout" with the original name kept."""
    if sub_sport in _SUB_SPORTS:
        mapped = _SUB_SPORTS[sub_sport]
        if mapped:
            return mapped
        if sport in ("running", "run"):
            return "Run", "VirtualRun"
        if sport in ("cycling", "biking", "ride"):
            return "VirtualRide", "VirtualRide"
    if sport in _SPORTS:
        return _SPORTS[sport]
    return "Workout", sport or "Workout"


def activity_id(start: datetime) -> int:
    """Negative id from the UTC start time (seconds since epoch)."""
    return -int((start - datetime(1970, 1, 1)).total_seconds())


def expand(name: str, data: bytes):
    """Yield (name, bytes) of the activity files held by an upload: the file itself, its content when
    gzipped (`.fit.gz`, as in a Strava export), or every supported file of a `.zip`."""
    lower = name.lower()
    if lower.endswith(".gz"):
        yield name[:-3], gzip.decompress(data)
    elif lower.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue
                base = member.filename.rsplit("/", 1)[-1]
                if base.lower().endswith(SUPPORTED + (".gz",)):
                    try:
                        yield from expand(base, archive.read(member))
                    except (OSError, EOFError, zipfile.BadZipFile):
                        yield base, None
    else:
        yield name, data


def _duplicate_of(db: Session, parsed: dict) -> Activity | None:
    start = parsed["start"]
    kind, _ = activity_type(parsed["sport"], parsed["sub_sport"])
    candidate = Activity(type=kind, start_date=start, distance_m=parsed["distance_m"],
                         moving_time_s=parsed["moving_time_s"], elapsed_time_s=parsed["elapsed_time_s"])
    rows = db.query(Activity).filter(Activity.start_date.between(start - WINDOW, start + WINDOW))
    # several matches: the file is one of them, a further copy would count the run once more
    return min((a for a in rows if compatible(candidate, a)), key=lambda a: abs(a.start_date - start), default=None)


def add_activity(db: Session, parsed: dict, id_: int, source: str, name: str | None, raw: dict,
                 synced_at: datetime | None = None) -> tuple[str, str]:
    """Add (no commit) an activity read by `parse_file`, with its HR stream and laps; return (type, sport_type).
    Streams and laps rows are always written (empty = "already tried"): the source is never asked for them later.
    Used by the file import."""
    type_, sport_type = activity_type(parsed["sport"], parsed["sub_sport"])
    distance, moving = parsed["distance_m"], parsed["moving_time_s"]
    db.add(Activity(
        id=id_,
        source=source,
        name=name or _DEFAULT_NAMES.get(type_, "Workout") + (" (imported)" if source == SOURCE else ""),
        type=type_,
        sport_type=sport_type,
        start_date=parsed["start"],
        start_date_local=parsed["start_local"],
        timezone=None,
        distance_m=distance,
        moving_time_s=moving,
        elapsed_time_s=parsed["elapsed_time_s"] or moving,
        total_elevation_gain=parsed["elevation_gain"],
        elevation_loss_m=parsed["elevation_loss"],
        elevation_loss_source=parsed["elevation_loss_source"],  # None: estimated after the import (backfill_losses)
        average_speed=distance / moving if distance and moving else None,
        max_speed=parsed["max_speed"],
        average_heartrate=parsed["avg_hr"],
        max_heartrate=parsed["max_hr"],
        average_cadence=parsed["avg_cadence"],
        suffer_score=None,
        workout_type=None,
        start_lat=parsed["start_lat"],
        start_lng=parsed["start_lng"],
        summary_polyline=encode_polyline(parsed["latlng"]) or "",  # "" = read, no GPS
        gear_id=None,
        raw_json=json.dumps(raw),
        synced_at=synced_at,  # None for an import: not a sync, keeps "last sync" for real syncs
    ))
    streams = parsed["streams"]
    # rows always written (even empty = "already tried"): the source would be asked for an id it does not know
    db.merge(ActivityStream(
        activity_id=id_,
        time_json=json.dumps(streams["time"]) if streams["time"] else None,
        heartrate_json=json.dumps(streams["heartrate"]) if streams["heartrate"] else None,
        distance_json=json.dumps(streams["distance"]) if streams["distance"] else None,
        altitude_json=json.dumps(streams["altitude"]) if streams.get("altitude") else None,
        fetched_at=datetime.now(),
    ))
    db.merge(ActivityLaps(
        activity_id=id_,
        laps_json=json.dumps(parsed["laps"]) if parsed["laps"] else None,
        fetched_at=datetime.now(),
    ))
    return type_, sport_type


def import_file(db: Session, name: str, data: bytes, *, commit: bool = True) -> dict:
    """Parse and store one activity file. Return {"file", "status", ...}: status "imported",
    "duplicate" (same start as an activity already in the database) or "error" (with "reason").
    Commits only on success."""
    result = {"file": name}
    try:
        parsed = parse_file(name, data)
    except ImportFileError as e:
        return {**result, "status": "error", "reason": str(e)}

    existing = _duplicate_of(db, parsed)
    if existing is not None:
        return {**result, "status": "duplicate", "reason": f"already in the database ({existing.name or existing.id})"}

    id_ = activity_id(parsed["start"])
    while db.get(Activity, id_) is not None:
        id_ -= 1
    type_, sport_type = add_activity(db, parsed, id_, SOURCE, name=parsed["name"],
                                     raw={"imported_from": name, "sport": parsed["sport"], "sub_sport": parsed["sub_sport"]})
    distance = parsed["distance_m"]
    db.query(DeletedActivity).filter(DeletedActivity.activity_id == id_).delete()  # deleted, then imported again
    db.commit() if commit else db.flush()
    return {
        **result,
        "status": "imported",
        "id": id_,
        "name": parsed["name"],
        "type": type_,
        "date": parsed["start_local"].date().isoformat(),
        "distance_km": round((distance or 0) / 1000, 2),
    }


def import_upload(db: Session, name: str, data: bytes) -> list[dict]:
    """Import an upload (file, .gz or .zip of files): one result per activity file."""
    results = []
    try:
        for file_name, content in expand(name, data):
            if content is None or not file_name.lower().endswith(SUPPORTED):
                reason = "unreadable archive member" if content is None else "unsupported file type: expected .fit, .tcx or .gpx"
                results.append({"file": file_name, "status": "error", "reason": reason})
            else:
                results.append(import_file(db, file_name, content, commit=False))
            if len(results) % 50 == 0:
                db.commit()
    except (OSError, zipfile.BadZipFile, EOFError) as e:
        results.append({"file": name, "status": "error", "reason": f"unreadable archive ({type(e).__name__})"})
    db.commit()
    return results or [{"file": name, "status": "error", "reason": "no .fit, .tcx or .gpx file inside"}]
