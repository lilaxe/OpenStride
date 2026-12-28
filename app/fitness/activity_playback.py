"""Flyover of an activity on the map of the Overview: distance, moving time, altitude and heart rate along it, from the stream
already stored (nothing is downloaded). The track itself is the polyline the page already has."""

import json

from sqlalchemy.orm import Session

from app.db.models import ActivityStream

MAX_SAMPLES = 1500  # enough for a point every 7 s of a 3 h run, every 90 s of a 36 h race
STILL_M_S = 0.3  # slower than this: a stop, left out of the time played


def activity_playback(db: Session, activity_id: int) -> dict | None:
    """{"distance_m", "time_s" (stops left out), "altitude_m", "heartrate"}: lists of the same length, the last two None when not
    recorded. None without a usable stream: the page then plays the track at an even speed."""
    row = db.get(ActivityStream, activity_id)
    if row is None or not row.time_json or not row.distance_json:
        return None
    time, distance = json.loads(row.time_json), json.loads(row.distance_json)
    if len(time) != len(distance) or len(time) < 2:
        return None

    def aligned(text: str | None) -> list | None:
        values = json.loads(text) if text else None
        return values if values and len(values) == len(time) else None

    altitude, heartrate = aligned(row.altitude_json), aligned(row.heartrate_json)
    kept, moving = [], 0.0
    step = max(1, -(-len(time) // MAX_SAMPLES))
    done = max(distance[0] or 0, 0)
    for i in range(len(time)):
        here = max(distance[i] or 0, done)  # never backwards; a hole in the recording is a stop
        if i:
            seconds = (time[i] or 0) - (time[i - 1] or 0)
            if seconds > 0 and (here - done) / seconds >= STILL_M_S:
                moving += seconds
        done = here
        if i % step == 0 or i == len(time) - 1:
            kept.append((i, done, moving))
    if not moving:
        return None
    return {
        "distance_m": [round(d, 1) for _, d, _ in kept],
        "time_s": [round(t, 1) for _, _, t in kept],
        "altitude_m": [altitude[i] for i, _, _ in kept] if altitude else None,
        "heartrate": [heartrate[i] for i, _, _ in kept] if heartrate else None,
    }
