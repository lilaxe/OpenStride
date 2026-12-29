"""D+ / D- of an activity read again, on request (button of its detail window). Two independent readings:

- "profile": the altitudes recorded by the watch, downloaded once when they are not stored. They hold every climb met,
  stairs and bridges included, but also the errors of the sensor (drift of a barometer, GPS altitude).
- "track": the altitudes of the ground along the GPS track, read in the elevation tiles of the maps. No sensor error, but
  bridges, tunnels and stairs are missed, and short climbs are smoothed.

They are not mixed: on flat ground, correcting the profile with the tiles adds more noise than it removes. The athlete
picks one; it replaces the D+ and D- everywhere, the recorded ones are kept (app.fitness.elevation.set_choice).
"""

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.elevation import gain_loss
from app.fitness.streams_cache import get_or_fetch_altitude
from app.garmin.fit import _haversine_m, decode_polyline
from app.maps.altitude import altitudes

# Ground: one altitude every STEP_M, averaged over 2 x SMOOTH_STEPS steps, because a track a few metres beside its path
# climbs and falls on a steep slope. Tried on a 159 km loop around Mont Blanc (about 10,000 m of D+): 9,700 m, 10,100 m
# with a GPS error of 10 m; without the average, 11,800 m with that error.
STEP_M = 10
SMOOTH_STEPS = 2
ZOOM = 12  # about 25 m per pixel, as fine as the source data; zoom 13 gives the same D+ in twice the time


def _every(track: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    """Positions about every `step` metres along the track, both ends included."""
    done = [0.0]
    for a, b in zip(track, track[1:]):
        done.append(done[-1] + _haversine_m(a, b))
    n, out, i = max(1, round(done[-1] / step)), [], 0
    for k in range(n + 1):
        at = done[-1] * k / n
        while i < len(track) - 2 and done[i + 1] < at:
            i += 1
        share = (at - done[i]) / (done[i + 1] - done[i]) if done[i + 1] > done[i] else 0
        (lat, lng), (lat2, lng2) = track[i], track[i + 1]
        out.append((lat + (lat2 - lat) * share, lng + (lng2 - lng) * share))
    return out


def _smooth(values: list[float], half: int) -> list[float]:
    """Mean of each value with the `half` ones on each side (fewer at the ends)."""
    return [sum(near) / len(near) for i in range(len(values)) for near in (values[max(i - half, 0):i + half + 1],)]


def track_climb(polyline: str | None) -> tuple[float, float] | None:
    """(D+, D-) of the ground along an encoded track; None without a track or when a tile is missing (offline)."""
    track = decode_polyline(polyline or "")
    if len(track) < 2:
        return None
    heights = altitudes(_every(track, STEP_M), zoom=ZOOM)
    return None if None in heights else gain_loss(_smooth(heights, SMOOTH_STEPS))


def reading(db: Session, a: Activity, choice: str) -> tuple[float, float] | None:
    """(D+, D-) of the activity read on its "profile" or on its "track"; None when it cannot be read."""
    if choice == "track":
        return track_climb(a.summary_polyline)
    return gain_loss(get_or_fetch_altitude(a, db) or [])
