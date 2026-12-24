"""Figures of a track: distance, climb, time, kinds of ways, and the elevation profile.

Time, breaks excluded:
- hike: DIN 33466, the rule of the signposts: 4 km, 300 m up or 500 m down per hour; the shorter of the two times (flat,
  vertical) counts for half.
- run, trail: km-effort (km + D+ / 100) at the easy speed of the athlete, as in a trail plan (app.plan.effort). On
  foot both times are given (walk_s, run_s): the map has one mode for the hike and the trail;
- road, gravel, mtb: 100 m of D+ count for 2 km, at the speed of the rides of the athlete (app.fitness.ride_speed).
"""

from app.fitness.elevation import gain_loss
from app.fitness.ride_speed import flat_km
from app.garmin.fit import _haversine_m
from app.goals.races import km_effort
from app.tracks.routing import BIKES, FOOT

HIKE_KMH, HIKE_UP_M_H, HIKE_DOWN_M_H = 4, 300, 500
PROFILE_POINTS = 700
SLOPE_HALF_M = 50  # slope over 100 m: on a shorter way, it shows the errors of the altitudes
WAYS = ("path", "track", "road", "marked")
BIKE_WAYS = ("cycleway", "main")  # by bike only
LEVELS = ("sac", "mtb")  # hardest path met: on foot, by bike


def duration_s(activity: str, distance_km: float, gain_m: float, loss_m: float, speed_kmh: float) -> int:
    if activity == "hike":
        flat, vertical = distance_km / HIKE_KMH, gain_m / HIKE_UP_M_H + loss_m / HIKE_DOWN_M_H
        return round((max(flat, vertical) + min(flat, vertical) / 2) * 3600)
    km = flat_km(distance_km, gain_m) if activity in BIKES else km_effort(distance_km, gain_m)
    return round(km / speed_kmh * 3600)


def _with_distance(legs: list[dict]) -> tuple[list[list], list[float]]:
    """([metres from the start, altitude | None, lat, lng] of every position, metres of each leg)."""
    rows, lengths, total, last = [], [], 0.0, None
    for leg in legs:
        begin = total
        for lat, lng, alt in leg["track"]:
            if last is not None:
                if (lat, lng) == last:
                    continue
                total += _haversine_m(last, (lat, lng))
            last = (lat, lng)
            rows.append([total, alt, lat, lng])
        lengths.append(total - begin)
    return rows, lengths


def _at(rows: list[list], start: int, metres: float) -> tuple[float, int]:
    """Altitude at a distance, between the two positions around it; the search goes on from the position `start`."""
    i = start
    while i < len(rows) - 2 and rows[i + 1][0] < metres:
        i += 1
    a, b = rows[i], rows[min(i + 1, len(rows) - 1)]
    share = min(max((metres - a[0]) / (b[0] - a[0]), 0), 1) if b[0] > a[0] else 0
    return a[1] + (b[1] - a[1]) * share, i


def profile(rows: list[list]) -> list[list]:
    """[metres, altitude, slope in %, lat, lng] at most PROFILE_POINTS times along the track; empty without altitudes."""
    rows = [r for r in rows if r[1] is not None]
    if len(rows) < 2:
        return []
    length, step = rows[-1][0], rows[-1][0] / PROFILE_POINTS
    kept, due = [], 0.0
    for r in rows[:-1]:
        if r[0] >= due:
            kept.append(r)
            due = r[0] + step
    out, i, j = [], 0, 0
    for metres, alt, lat, lng in [*kept, rows[-1]]:
        low, high = max(metres - SLOPE_HALF_M, 0), min(metres + SLOPE_HALF_M, length)
        (before, i), (after, j) = _at(rows, i, low), _at(rows, j, high)
        out.append([round(metres), alt, round((after - before) / (high - low) * 100) if high > low else 0, lat, lng])
    return out


def _ways(legs: list[dict], lengths: list[float]) -> dict | None:
    """Metres by kind of way (`other`: straight lines, files, legs without this detail) and the hardest path met; None when
    no leg tells its ways."""
    known = [leg["ways"] for leg in legs if leg.get("ways")]
    if not known:
        return None
    out = {k: sum(w[k] for w in known) for k in WAYS} | {k: sum(w[k] for w in known) for k in BIKE_WAYS if all(k in w for w in known)}
    other = round(sum(m for leg, m in zip(legs, lengths) if not leg.get("ways")))
    return {**out, "other": other, **{k: max(w[k] for w in known) for k in LEVELS if all(k in w for w in known)}}


def summary(activity: str, legs: list[dict], speed_kmh: float) -> dict:
    """Figures of a drawn track; D+, D- and time over the whole of it, not the sum of its legs (a few metres of noise at
    each end would add up)."""
    rows, lengths = _with_distance(legs)
    distance = round(rows[-1][0] / 1000, 2) if rows else 0.0
    climb = gain_loss([r[1] for r in rows])
    gain, loss = (round(climb[0]), round(climb[1])) if climb else (None, None)
    heights = [r[1] for r in rows if r[1] is not None]
    parts = [gain_loss([p[2] for p in leg["track"]]) for leg in legs]

    def time_s(way: str) -> int:
        return duration_s(way, distance, gain or 0, loss or 0, speed_kmh)

    return {
        "distance_km": distance, "elevation_gain_m": gain, "elevation_loss_m": loss,
        "lowest_m": round(min(heights)) if heights else None, "highest_m": round(max(heights)) if heights else None,
        "effort_km": km_effort(distance, gain), "time_s": time_s(activity),
        **({"walk_s": time_s("hike"), "run_s": time_s("run")} if activity in FOOT else {}),
        "ways": _ways(legs, lengths), "profile": profile(rows),
        "legs": [{"distance_km": round(m / 1000, 2), "elevation_gain_m": round(p[0]) if p else None,
                  "elevation_loss_m": round(p[1]) if p else None} for m, p in zip(lengths, parts)],
    }
