"""Elevation gain and loss (D+ / D-) of activities (2.0.0, ticket V2-1.4).

D- is the third load channel of the trail plans (eccentric load of descents). Its value comes from, in order:
- "device": the source total (Garmin `elevationLoss`, FIT session `total_descent`);
- "profile": computed from the altitude stream of the activity (hysteresis, as the D+ of imported files);
- "estimated": D- = D+ (a loop comes down what it climbs); flagged in the API and the interface;
- "none": neither D+ nor D- known (rides without altitude, indoor sessions...).

The athlete can replace both by a reading made on request (app.tracks.activity_climb, `elevation_choice`): the
recorded values are kept aside, no automatic value replaces the choice, and a sync keeps it (`keep_choice`).
"""

import json

from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityFeedback, ActivityStream
from app.fitness.activity_types import SWIM_TYPES

# Altitude changes smaller than this are noise (GPS / barometer); same threshold as the D+ of imported files
THRESHOLD_M = 3.0


def gain_loss(altitudes: list[float | None], threshold: float = THRESHOLD_M) -> tuple[float, float] | None:
    """(D+, D-) in metres of an altitude profile, ignoring changes smaller than `threshold` (hysteresis);
    None with fewer than two altitudes."""
    values = [a for a in altitudes if a is not None]
    if len(values) < 2:
        return None
    gain = loss = 0.0
    ref = values[0]
    for alt in values[1:]:
        if alt - ref >= threshold:
            gain += alt - ref
            ref = alt
        elif ref - alt >= threshold:
            loss += ref - alt
            ref = alt
    return round(gain, 1), round(loss, 1)


def _device_loss(a: Activity) -> float | None:
    try:
        raw = json.loads(a.raw_json or "{}") or {}
    except (TypeError, ValueError):
        return None
    loss = raw.get("elevationLoss") if isinstance(raw, dict) else None
    return float(loss) if isinstance(loss, (int, float)) else None


def resolve_loss(a: Activity, altitude: list[float | None] | None = None) -> tuple[float | None, str | None]:
    """(D-, source) of an activity from what is known now: device total, else altitude profile, else D+."""
    device = _device_loss(a)
    if device is not None:
        return round(device, 1), "device"
    if altitude:
        profile = gain_loss(altitude)
        if profile is not None:
            return profile[1], "profile"
    if a.total_elevation_gain is not None:
        return round(a.total_elevation_gain, 1), "estimated"
    return None, "none"


def set_loss(a: Activity, altitude: list[float | None] | None = None) -> bool:
    """Store the best D- known for the activity; a device value is never replaced. True when it changed."""
    if a.elevation_loss_source == "device" or a.elevation_choice:
        return False
    value, source = resolve_loss(a, altitude)
    if (value, source) == (a.elevation_loss_m, a.elevation_loss_source):
        return False
    a.elevation_loss_m, a.elevation_loss_source = value, source
    return True


def estimable(a: Activity) -> bool:
    """D+ readable again on request: outdoors (GPS), on the ground."""
    return bool(a.start_lat is not None or a.summary_polyline) and a.type not in SWIM_TYPES


def set_choice(a: Activity, choice: str | None, climb: tuple[float, float] | None = None,
               altitude: list[float | None] | None = None) -> None:
    """Give `a` the (D+, D-) `climb` of a reading ("profile", "track"), or its recorded values back (None; `altitude`:
    its stored profile, for a D- not worked out since the last sync)."""
    if choice is None:
        if a.elevation_choice:
            a.total_elevation_gain, a.elevation_loss_m, a.elevation_loss_source = json.loads(a.elevation_recorded_json)
        a.elevation_choice = a.elevation_recorded_json = None
        if a.elevation_loss_source is None:
            set_loss(a, altitude)
        return
    if not a.elevation_choice:  # a second reading replaces the first one, never the recorded values
        a.elevation_recorded_json = json.dumps([a.total_elevation_gain, a.elevation_loss_m, a.elevation_loss_source])
    a.elevation_choice = choice
    a.total_elevation_gain, a.elevation_loss_m = climb
    a.elevation_loss_source = "profile"


def keep_choice(old: Activity | None, new: Activity) -> Activity:
    """`new`, the activity `old` read again from its source (not yet merged): the choice made stays, the D+ just read
    becomes the one to return to."""
    if old is not None and old.elevation_choice:
        set_choice(new, old.elevation_choice, (old.total_elevation_gain, old.elevation_loss_m))
    return new


def backfill_losses(db: Session) -> int:
    """D- of the activities stored before 2.0.0 (column empty): device total, else the cached altitude
    profile, else estimated. Runs at startup; touches only rows without a D-; returns the number filled."""
    rows = db.query(Activity).filter(Activity.elevation_loss_source.is_(None)).all()
    if not rows:
        return 0
    profiles = {
        s.activity_id: s.altitude_json
        for s in db.query(ActivityStream.activity_id, ActivityStream.altitude_json)
        .filter(ActivityStream.activity_id.in_([a.id for a in rows]), ActivityStream.altitude_json.isnot(None))
    }
    changed = 0
    for a in rows:
        altitude = json.loads(profiles[a.id]) if a.id in profiles else None
        changed += set_loss(a, altitude)
    db.commit()
    return changed


def manual_verticals(db: Session, ids: list[int]) -> dict[int, int]:
    """D+ entered by hand (activity feedback) for the given activities: {activity id: metres}."""
    if not ids:
        return {}
    rows = (db.query(ActivityFeedback.activity_id, ActivityFeedback.vertical_m)
            .filter(ActivityFeedback.activity_id.in_(ids), ActivityFeedback.vertical_m.isnot(None)))
    return {activity_id: vertical for activity_id, vertical in rows}


def apply_manual_vertical(rows: list[Activity], verticals: dict[int, int]) -> None:
    """Give the entered D+ to the activities (indoor stairs, treadmill incline, or a recorded D+ corrected by
    hand), in memory only: `rows` must be detached from their session (closed), so nothing is written back.
    An entered D+ wins over the recorded one (an indoor barometer records noise)."""
    for a in rows:
        vertical = verticals.get(a.id)
        if vertical:
            a.total_elevation_gain = float(vertical)
