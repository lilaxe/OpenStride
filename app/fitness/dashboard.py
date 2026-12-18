"""Overview tab: totals and trend of the period, km / hours per week
and consistency."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from app.db.database import SessionLocal
from app.db.models import Activity
from app.fitness.elevation import apply_manual_vertical, manual_verticals
from app.fitness.activity_types import (
    HIKE_TYPES,
    KNOWN_TYPES,
    RIDE_TYPES,
    RUN_TYPES,
    SWIM_TYPES,
    matches_overview_sport,
)
from app.fitness.cross_training import cross_training
from app.fitness.period import clamp_weeks, period_start


def window_bounds(weeks: int, start: date | None = None, end: date | None = None) -> tuple[datetime, datetime]:
    """Displayed window [start, end[: the last `weeks` calendar weeks up to
    now (current week since Monday included), or the range chosen on the histogram
    (`start` and `end` included, end at most today)."""
    now = datetime.now()
    if start and end:
        start, end = min(start, end), max(start, end)
        stop = min(datetime.combine(end + timedelta(days=1), datetime.min.time()), now)
        return datetime.combine(start, datetime.min.time()), stop
    return period_start(now, clamp_weeks(weeks)), now


def get_dashboard(weeks: int = 12, sport: str = "all", start: date | None = None, end: date | None = None) -> dict:
    """`sport` filters the general view (all/weekly/trend): "all", "run", "ride", "hike",
    "swim" or "other" (strength, yoga, HIIT...: everything that is not one of the previous sports).
    `start` / `end`: range chosen on the histogram (zoom) instead of the last `weeks`
    weeks; the trend compares with the previous period of the same length.

    The "running" block (pace, HR, consistency) is always
    computed on RUN_TYPES only, independently of `sport` -- it is the app's fixed
    "running coach" lens, not a filterable view.
    """
    weeks = clamp_weeks(weeks)
    display_cutoff, window_end = window_bounds(weeks, start, end)
    span = window_end - display_cutoff
    previous_cutoff = display_cutoff - span
    # Fetch window >= current period + previous period (trend), + margin
    # for week alignment
    fetch_cutoff = previous_cutoff - timedelta(days=7)

    db = SessionLocal()
    try:
        rows = (
            db.query(Activity)
            .filter(Activity.start_date_local >= fetch_cutoff, Activity.start_date_local < window_end)
            .order_by(Activity.start_date_local.asc())
            .all()
        )
        verticals = manual_verticals(db, [a.id for a in rows])
    finally:
        db.close()
    apply_manual_vertical(rows, verticals)  # D+ entered for indoor sessions (rows detached: in memory only)

    sport_rows = _filter_sport(rows, sport)
    current_rows = [a for a in sport_rows if a.start_date_local and a.start_date_local >= display_cutoff]
    previous_rows = [
        a for a in sport_rows
        if a.start_date_local and previous_cutoff <= a.start_date_local < display_cutoff
    ]

    last_day = (window_end - timedelta(microseconds=1)).date()
    totals, weekly = _aggregate(current_rows, display_cutoff.date(), last_day)
    previous_totals, _ = _aggregate(previous_rows)
    trend = _trend(totals, previous_totals)

    run_rows_in_window = [
        a for a in rows
        if a.type in RUN_TYPES and a.start_date_local and a.start_date_local >= display_cutoff
    ]
    consistency = _consistency(run_rows_in_window, display_cutoff, window_end)
    by_type = [[a for a in rows if a.type in types] for types in (RUN_TYPES, RIDE_TYPES, HIKE_TYPES, SWIM_TYPES)]
    other_rows = [a for a in rows if a.type not in KNOWN_TYPES]

    return {
        "weeks": weeks if not (start and end) else max(1, round(span.days / 7)),
        "sport": sport,
        "range": bool(start and end),
        "period_start": display_cutoff.date().isoformat(),
        "period_end": last_day.isoformat(),
        "totals": totals,
        "weekly": weekly,
        "trend": trend,
        "consistency": consistency,
        "cross_training": cross_training(*by_type[:3], window_end, weeks, window_start=display_cutoff,
                                          swims=by_type[3], others=other_rows),
    }


def _filter_sport(rows: list[Activity], sport: str) -> list[Activity]:
    """Activities of the chosen sport ("run", "ride", "hike", "swim", "other"); otherwise all."""
    return [a for a in rows if matches_overview_sport(a.type, sport)]


def _trend(current_totals: dict, previous_totals: dict) -> dict:
    """Change (%) in km, number of activities and running pace vs the previous period."""
    def pct(cur, prev):
        if cur is None or not prev:
            return None
        return round((cur - prev) / prev * 100, 1)

    return {
        "km_change_pct": pct(current_totals["all"]["km"], previous_totals["all"]["km"]),
        "activities_change_pct": pct(current_totals["all"]["activities"], previous_totals["all"]["activities"]),
        "run_pace_change_pct": pct(current_totals["run"]["avg_pace_min_km"], previous_totals["run"]["avg_pace_min_km"]),
    }


def _consistency(run_rows: list[Activity], window_start: datetime, window_end: datetime) -> dict:
    """Consistency: share of the weeks of the period with at least one run."""
    # weeks_total = number of distinct ISO weeks covered by the window (not just
    # `weeks`: a window of N*7 days that does not fall exactly on Monday-Sunday
    # bounds can touch N+1 ISO weeks -> both sides must be counted the same way,
    # otherwise weeks_with_run may exceed weeks_total).
    all_weeks = set()
    d = window_start.date()
    end = window_end.date()
    while d <= end:
        all_weeks.add(d.isocalendar()[:2])
        d += timedelta(days=1)

    weeks_with_run = len({a.start_date_local.isocalendar()[:2] for a in run_rows})
    weeks_total = len(all_weeks)
    return {
        "weeks_total": weeks_total,
        "weeks_with_run": weeks_with_run,
        "ratio": round(weeks_with_run / weeks_total, 2) if weeks_total else None,
    }


def _aggregate(rows: list[Activity], start=None, end=None) -> tuple[dict, list[dict]]:
    """Period totals and detail per ISO week (km, elevation gain, hours per sport, average
    running pace and HR). `start` / `end`: empty weeks included in the detail."""
    buckets = defaultdict(lambda: {
        "km": 0.0, "activities": 0, "elevation_m": 0.0,
        "run_km": 0.0, "run_count": 0,
        "_pace_sum": 0.0, "_pace_n": 0, "_hr_sum": 0.0, "_hr_n": 0,
        "ride_km": 0.0, "ride_count": 0,
        "hike_km": 0.0, "hike_count": 0,
        "swim_km": 0.0, "swim_count": 0, "other_count": 0,
        "run_h": 0.0, "ride_h": 0.0, "hike_h": 0.0, "swim_h": 0.0, "other_h": 0.0,
        "sessions": {"run": [], "ride": [], "hike": [], "swim": [], "other": []},
    })

    # Empty weeks included: without this, filtering on a sport keeps only the weeks
    # with a run and the chart time axis skips the gaps.
    if start is not None and end is not None:
        d = start
        while d <= end:
            iso = d.isocalendar()
            buckets[(iso[0], iso[1])]
            d += timedelta(days=7)
        iso = end.isocalendar()
        buckets[(iso[0], iso[1])]

    total_km = total_elevation = total_time_h = 0.0
    total_activities = 0
    run_km = run_pace_sum = run_hr_sum = 0.0
    run_count = run_pace_n = run_hr_n = 0
    ride_km = hike_km = swim_km = 0.0
    ride_count = hike_count = swim_count = other_count = 0
    # totals per sport for average speed (moving km / h), elevation gain and HR
    extra = {k: {"time_s": 0.0, "elev": 0.0, "hr_sum": 0.0, "hr_n": 0} for k in ("ride", "hike", "swim", "other")}

    for a in rows:
        km = (a.distance_m or 0) / 1000
        iso_year, iso_week, _ = a.start_date_local.isocalendar()
        b = buckets[(iso_year, iso_week)]

        b["km"] += km
        b["activities"] += 1
        b["elevation_m"] += a.total_elevation_gain or 0

        total_km += km
        total_activities += 1
        total_elevation += a.total_elevation_gain or 0
        hours = (a.moving_time_s or 0) / 3600
        total_time_h += hours
        b["sessions"][_sport_key(a.type)].append({
            "id": a.id,
            "name": a.name,
            "date": a.start_date_local.date().isoformat(),
            "km": round(km, 1),
            "hours": round(hours, 2),
            "elevation_m": round(a.total_elevation_gain or 0),  # Overview totals without the hidden sports
        })

        if a.type in RUN_TYPES:
            b["run_h"] += hours
            b["run_km"] += km
            b["run_count"] += 1
            run_km += km
            run_count += 1
            if a.average_speed:
                pace = 1000 / (a.average_speed * 60)
                b["_pace_sum"] += pace
                b["_pace_n"] += 1
                run_pace_sum += pace
                run_pace_n += 1
            if a.average_heartrate:
                b["_hr_sum"] += a.average_heartrate
                b["_hr_n"] += 1
                run_hr_sum += a.average_heartrate
                run_hr_n += 1
        elif a.type in RIDE_TYPES:
            b["ride_h"] += hours
            _add_extra(extra["ride"], a)
            b["ride_km"] += km
            b["ride_count"] += 1
            ride_km += km
            ride_count += 1
        elif a.type in HIKE_TYPES:
            b["hike_h"] += hours
            _add_extra(extra["hike"], a)
            b["hike_km"] += km
            b["hike_count"] += 1
            hike_km += km
            hike_count += 1
        elif a.type in SWIM_TYPES:
            b["swim_h"] += hours
            _add_extra(extra["swim"], a)
            b["swim_km"] += km
            b["swim_count"] += 1
            swim_km += km
            swim_count += 1
        else:
            # other sports (strength, yoga, HIIT...): count and activity time, no km
            b["other_h"] += hours
            b["other_count"] += 1
            _add_extra(extra["other"], a)
            other_count += 1

    weekly = []
    for (iso_year, iso_week), b in sorted(buckets.items()):
        weekly.append({
            "iso_year": iso_year,
            "iso_week": iso_week,
            "week_start": date.fromisocalendar(iso_year, iso_week, 1).isoformat(),
            "all": {
                "km": round(b["km"], 1),
                "activities": b["activities"],
                "elevation_m": round(b["elevation_m"]),
            },
            "run": {
                "km": round(b["run_km"], 1),
                "count": b["run_count"],
                "avg_pace_min_km": round(b["_pace_sum"] / b["_pace_n"], 2) if b["_pace_n"] else None,
                "avg_hr": round(b["_hr_sum"] / b["_hr_n"], 1) if b["_hr_n"] else None,
            },
            "ride": {
                "km": round(b["ride_km"], 1),
                "count": b["ride_count"],
            },
            "hike": {
                "km": round(b["hike_km"], 1),
                "count": b["hike_count"],
            },
            "swim": {
                "km": round(b["swim_km"], 2),
                "count": b["swim_count"],
            },
            "other": {
                "count": b["other_count"],
            },
            "hours": {
                "run": round(b["run_h"], 2),
                "ride": round(b["ride_h"], 2),
                "hike": round(b["hike_h"], 2),
                "swim": round(b["swim_h"], 2),
                "other": round(b["other_h"], 2),
            },
            # runs of the week per sport, in chronological order (bar outlines)
            "sessions": b["sessions"],
        })

    totals = {
        "all": {
            "km": round(total_km, 1),
            "activities": total_activities,
            "elevation_m": round(total_elevation),
            "moving_time_h": round(total_time_h, 1),
        },
        "run": {
            "km": round(run_km, 1),
            "count": run_count,
            "avg_pace_min_km": round(run_pace_sum / run_pace_n, 2) if run_pace_n else None,
            "avg_hr": round(run_hr_sum / run_hr_n, 1) if run_hr_n else None,
        },
        "ride": _sport_totals(ride_km, ride_count, extra["ride"]),
        "hike": _sport_totals(hike_km, hike_count, extra["hike"]),
        "swim": _sport_totals(swim_km, swim_count, extra["swim"]),
        "other": _sport_totals(0.0, other_count, extra["other"]),
    }
    return totals, weekly


def _sport_key(activity_type: str) -> str:
    """Sport key of the weekly charts: "run", "ride", "hike", "swim" or "other"."""
    if activity_type in RUN_TYPES:
        return "run"
    if activity_type in RIDE_TYPES:
        return "ride"
    if activity_type in HIKE_TYPES:
        return "hike"
    if activity_type in SWIM_TYPES:
        return "swim"
    return "other"


def _add_extra(acc: dict, a: Activity) -> None:
    """Accumulate duration, elevation gain and HR of an activity (sport block averages)."""
    acc["time_s"] += a.moving_time_s or 0
    acc["elev"] += a.total_elevation_gain or 0
    if a.average_heartrate:
        acc["hr_sum"] += a.average_heartrate
        acc["hr_n"] += 1


def _sport_totals(km: float, count: int, acc: dict) -> dict:
    """Totals block of a sport (km, hours, speed, elevation gain, average HR)."""
    hours = acc["time_s"] / 3600
    return {
        "km": round(km, 1),
        "count": count,
        "hours": round(hours, 1),
        "avg_speed_kmh": round(km / hours, 1) if hours > 0 else None,
        "elevation_m": round(acc["elev"]),
        "avg_elevation_m": round(acc["elev"] / count) if count else None,
        "avg_hr": round(acc["hr_sum"] / acc["hr_n"], 1) if acc["hr_n"] else None,
    }
