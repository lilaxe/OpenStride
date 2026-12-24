"""Trail history of the runner (2.0.0, ticket V2-1.6): what the trail plans start from.

- outings: trail races and long trail outings, with km-effort (km + D+/100, ITRA), km-effort per hour on the
  elapsed time (the clock of a trail race, stops included) and ITRA category;
- weekly series of D+, D- and km-effort (runs and hikes; D+ entered for indoor sessions included);
- longest trail effort in time;
- vertical speed (m/h) on the climbs steeper than 10 % lasting more than 10 minutes, from the altitude streams
  already stored (never fetched here).

Pure functions on activities + one cached entry point (`trail_history`).
Reference figures: a case study of two trail races.
"""

import json
from datetime import date, timedelta
from statistics import median

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityFeedback, ActivityStream, RaceEvent
from app.fitness import cache as fitness_cache
from app.fitness.activity_category import OTHER_TYPES
from app.fitness.activity_types import HIKE_TYPES, RUN_TYPES, is_trail
from app.fitness.elevation import manual_verticals
from app.goals.races import TRAIL_GAIN_PER_KM, itra_category, km_effort

# [assumption] a "long" trail outing: >= 30 km-effort or >= 3 h on the clock (the case study lists >= 35 km)
LONG_KM_EFFORT = 30.0
LONG_ELAPSED_S = 3 * 3600
# Vertical speed: climbs steeper than 10 % (gain / horizontal distance) lasting more than 10 minutes
CLIMB_MIN_GRADE = 0.10
CLIMB_MIN_S = 600
# A climb ends when the altitude falls this far below its top (small dips inside a climb are kept)
CLIMB_REVERSAL_M = 10.0
HISTORY_WEEKS = 52


def _gain(a: Activity, verticals: dict[int, int]) -> float:
    """D+ entered by hand (indoor session, or a recorded D+ corrected), else the recorded D+."""
    return verticals.get(a.id) or a.total_elevation_gain or 0.0


def is_trail_outing(a: Activity) -> bool:
    """A run on trails: tagged trail run, or climbing >= TRAIL_GAIN_PER_KM metres per km."""
    if a.type not in RUN_TYPES:
        return False
    km = (a.distance_m or 0) / 1000
    return is_trail(a) or (km > 0 and (a.total_elevation_gain or 0) / km >= TRAIL_GAIN_PER_KM)


def outing(a: Activity, race_ids: set[int]) -> dict:
    """One trail outing: km, D+, D-, km-effort, elapsed time, km-effort/h (elapsed) and ITRA category."""
    km = (a.distance_m or 0) / 1000
    effort = km_effort(km, a.total_elevation_gain or 0) or 0.0
    elapsed = a.elapsed_time_s or a.moving_time_s or 0
    return {
        "id": a.id,
        "date": a.start_date_local.date().isoformat(),
        "name": a.name,
        "race": a.id in race_ids,
        "km": round(km, 1),
        "gain_m": round(a.total_elevation_gain or 0),
        "loss_m": round(a.elevation_loss_m) if a.elevation_loss_m is not None else None,
        "loss_estimated": a.elevation_loss_source == "estimated",
        "km_effort": effort,
        "elapsed_s": elapsed,
        "km_effort_per_h": round(effort / (elapsed / 3600), 1) if elapsed else None,
        "category": itra_category(effort),
    }


def trail_outings(rows: list[Activity], race_ids: set[int]) -> list[dict]:
    """Trail races (any length) and long trail outings, oldest first."""
    out = []
    for a in rows:
        if not is_trail_outing(a) and a.id not in race_ids:
            continue
        o = outing(a, race_ids)
        if o["race"] or o["km_effort"] >= LONG_KM_EFFORT or o["elapsed_s"] >= LONG_ELAPSED_S:
            out.append(o)
    return out


def weekly_vertical(rows: list[Activity], start: date, end: date, verticals: dict[int, int] | None = None) -> list[dict]:
    """D+, D- and km-effort per ISO week (Monday) of the runs and hikes between `start` and `end` (included);
    empty weeks kept. D+ entered for indoor sessions counted (`verticals`); D- falls back on the D+ when
    unknown (counted as estimated), nothing for an indoor session (source "none")."""
    verticals = verticals or {}
    weeks: dict[date, dict] = {}
    monday = start - timedelta(days=start.weekday())
    while monday <= end:
        weeks[monday] = {"week": monday.isoformat(), "gain_m": 0.0, "loss_m": 0.0, "km_effort": 0.0,
                         "loss_estimated_m": 0.0}
        monday += timedelta(days=7)
    for a in rows:
        # runs and hikes; an "other" session (treadmill, stairs) only for its D+
        if a.type not in RUN_TYPES | HIKE_TYPES and not (a.type in OTHER_TYPES and _gain(a, verticals)):
            continue
        day = a.start_date_local.date()
        w = weeks.get(day - timedelta(days=day.weekday()))
        if w is None:
            continue
        gain = _gain(a, verticals)
        known = a.elevation_loss_source in ("device", "profile")
        # unknown D-: the D+ for an outdoor outing (a loop), nothing for an indoor session (treadmill incline)
        loss = a.elevation_loss_m if known else (0.0 if a.elevation_loss_source == "none" else gain)
        w["gain_m"] += gain
        w["loss_m"] += loss or 0
        if not known:
            w["loss_estimated_m"] += loss or 0
        w["km_effort"] += km_effort((a.distance_m or 0) / 1000, gain) or 0
    return [{k: (round(v, 1) if isinstance(v, float) else v) for k, v in w.items()} for w in weeks.values()]


def climbs(time_s: list[float], distance_m: list[float], altitude_m: list[float | None]) -> list[dict]:
    """Climbs of a stream: from a low point to the next top, ending when the altitude falls CLIMB_REVERSAL_M
    below that top. Kept: steeper than CLIMB_MIN_GRADE and longer than CLIMB_MIN_S. Each: gain (m),
    duration (s), grade and vertical speed (m/h)."""
    pts = [(t, d, z) for t, d, z in zip(time_s, distance_m, altitude_m, strict=False)
           if t is not None and d is not None and z is not None]
    found = []
    i, n = 0, len(pts)
    while i < n - 1:
        low = i  # lowest point before the climb starts
        while low + 1 < n and pts[low + 1][2] <= pts[low][2]:
            low += 1
        top = low
        j = low + 1
        while j < n and pts[j][2] > pts[top][2] - CLIMB_REVERSAL_M:
            if pts[j][2] > pts[top][2]:
                top = j
            j += 1
        if top > low:
            gain = pts[top][2] - pts[low][2]
            dt = pts[top][0] - pts[low][0]
            dist = pts[top][1] - pts[low][1]
            if dt >= CLIMB_MIN_S and dist > 0 and gain / dist >= CLIMB_MIN_GRADE:
                found.append({"gain_m": round(gain), "duration_s": round(dt), "grade": round(gain / dist, 3),
                              "vertical_m_per_h": round(gain / dt * 3600)})
        i = max(top, low + 1)
    return found


def vertical_speed(db: Session, outings: list[dict]) -> dict:
    """Vertical speed on the climbs of the trail outings whose altitude stream is stored: median and best
    (m/h), number of climbs and outings measured."""
    ids = [o["id"] for o in outings]
    rows = (db.query(ActivityStream).filter(ActivityStream.activity_id.in_(ids), ActivityStream.altitude_json.isnot(None),
                                           ActivityStream.distance_json.isnot(None)).all()) if ids else []
    speeds = []
    for s in rows:
        speeds += [c["vertical_m_per_h"] for c in climbs(json.loads(s.time_json), json.loads(s.distance_json),
                                                           json.loads(s.altitude_json))]
    return {
        "median_m_per_h": round(median(speeds)) if speeds else None,
        "best_m_per_h": max(speeds) if speeds else None,
        "climbs": len(speeds),
        "outings_measured": len(rows),
    }


def build(db: Session, rows: list[Activity], race_ids: set[int], today: date,
          verticals: dict[int, int] | None = None) -> dict:
    """Trail history from activities already loaded (oldest first); `verticals`: D+ entered for indoor sessions."""
    outings = trail_outings(rows, race_ids)
    longest = max(outings, key=lambda o: o["elapsed_s"], default=None)
    start = today - timedelta(weeks=HISTORY_WEEKS)
    return {
        "outings": outings,
        "weekly": weekly_vertical([a for a in rows if a.start_date_local.date() >= start], start, today, verticals),
        "longest_effort": {"id": longest["id"], "date": longest["date"], "name": longest["name"],
                           "elapsed_s": longest["elapsed_s"], "km_effort": longest["km_effort"]} if longest else None,
        "vertical_speed": vertical_speed(db, outings),
    }


def trail_history(db: Session, today: date) -> dict:
    """Trail history of the whole stored history (cached until the data, the races or the entered D+ change)."""
    race_ids = {i for (i,) in db.query(RaceEvent.activity_id).filter(  # a race not finished is no result
        RaceEvent.activity_id.isnot(None), func.coalesce(RaceEvent.status, "") != "dnf")}
    feedback = db.query(func.count(ActivityFeedback.activity_id), func.max(ActivityFeedback.updated_at)).one()

    def compute() -> dict:
        rows = (db.query(Activity).filter(Activity.type.in_(RUN_TYPES | HIKE_TYPES | OTHER_TYPES))
                .order_by(Activity.start_date_local).all())
        return build(db, rows, race_ids, today, manual_verticals(db, [a.id for a in rows]))

    return fitness_cache.cached(db, ("trail_history", today, tuple(sorted(race_ids)), tuple(feedback)), compute)

