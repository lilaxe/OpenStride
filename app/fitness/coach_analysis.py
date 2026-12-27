""""Coach" analysis of the Analysis / Load tabs: intensity, load, status, VO2max,
recovery and suggested workouts. All numbers are computed here, in Python; the
AI coach (app.ai.coach_llm) only rephrases them.

Entry point: get_coach_analysis(weeks). Most blocks follow the period of the
slider (`weeks`), including the status history; today's status, current VO2max and
recovery have a fixed horizon.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import Activity
from app.fitness import physio_settings, stream_rows
from app.fitness.activity_types import (
    HIKE_TYPES,
    RIDE_TYPES,
    RUN_TYPES,
    WORKOUT_TYPE_INTERVALS,
    WORKOUT_TYPE_RACE,
)
from app.fitness.coach_settings import bike_suggestions
from app.fitness.cross_training import cross_training as compute_cross_training
from app.fitness import heat_weather
from app.fitness.cache import heat_env
from app.fitness.evolution import long_term_evolution
from app.fitness.running_tolerance import running_tolerance
from app.fitness.level import current_level, level_history, pace_reference, with_level_mas
from app.fitness.period import clamp_weeks, period_start
from app.fitness.records import best_vdot, get_records
from app.fitness.training_status import estimate_vo2max, training_status
from app.fitness.vdot import fmt_pace_range, training_paces, mas_kmh
from app.goals.modes import TrainingMode
from app.goals.service import get_mode, upcoming_events
from app.fitness.streams_cache import get_or_fetch_streams, is_cached
from app.fitness.zones_cache import get_hr_zones
from app.wellness.readiness import get_readiness

# Search horizon for the "last quality workout": beyond it, the gap is
# considered clear-cut rather than scanning the whole history on each call.
GAP_LOOKBACK_DAYS = 16 * 7

# Ramp rate alert (week-on-week load increase): beyond it, documented injury
# risk (rule of thumb of ~10%/week).
RAMP_ALERT_PCT = 15
MONOTONY_ALERT = 2.0

DEFAULT_WEEKS = 8

# "Hidden hard block" detection (intervals/threshold diluted by warm-up + recovery in the
# session average HR): cumulative time in the stream above these thresholds.
HARD_BLOCK_Z3_MINUTES = 8.0
HARD_BLOCK_Z4_MINUTES = 3.0
# No need to read a stream for a workout clearly easy on average or too
# short to contain a true quality block -- avoids useless API calls.
STREAM_CHECK_MIN_ZONE = 2
MAX_STREAM_FETCHES = 8  # downloads per analysis: the rest is read from the cache or estimated, then filled in later
STREAM_CHECK_MIN_DURATION_S = 20 * 60

# Polarised target (Seiler): the moderate ("grey") zone must not dominate the volume.
ZONE_GRISE_ALERT_PCT = 20
EASY_MIN_PCT = 70

# Severity of a missing quality workout according to the days elapsed since the last one.
GAP_OK_DAYS = 10
GAP_WARN_DAYS = 21


def get_coach_analysis(weeks: int = DEFAULT_WEEKS) -> dict:
    """Full analysis of the Analysis / Load tabs for the period of `weeks` weeks."""
    weeks = clamp_weeks(weeks)
    now = datetime.now()
    db = SessionLocal()
    try:
        hr_zones = get_hr_zones(db)
        zone_time = _ZoneTimer(hr_zones, db) if hr_zones else None
        mode = get_mode(db)

        # The recent/previous trends compare two windows of `weeks` -> at least
        # 2x weeks of history are needed, in addition to the fixed search horizon for quality
        # workouts (gaps).
        lookback = now - timedelta(days=max(GAP_LOOKBACK_DAYS, weeks * 14))
        two_periods = now - timedelta(days=weeks * 14)
        runs = _activities(db, RUN_TYPES, lookback)  # sorted from most recent to oldest
        loaded = stream_rows.prefetch(db, runs)  # noqa: F841 (kept alive while the zone times read them)
        rides = _activities(db, RIDE_TYPES, two_periods)
        hikes = _activities(db, HIKE_TYPES, two_periods)

        records_data = get_records()

        distribution = _zone_distribution(runs, zone_time, now, weeks)
        gaps = _intensity_gaps(runs, zone_time, now)
        cross_training = compute_cross_training(runs, rides, hikes, now, weeks)
        training_load_history = _training_load_history(db, now, weeks)
        tolerance = running_tolerance(db, now.date(), weeks)
        acwr_explainer = _acwr_explainer(training_load_history[-1] if training_load_history else None)
        combined_load_history = _combined_load_history(db, now, weeks, zone_time)
        hr_gap = _blank_weeks_without_hr(db, combined_load_history)
        # Status and current VO2max: independent of the slider (7 rolling days + 28 days of history);
        # only the VO2max curve follows the selected period.
        # MAS / Léger: reference level of the app (same values as plan, prediction, Workouts)
        vo2max = level_tile(db, now, weeks)
        paces_block = _training_paces_block(db, records_data, vo2max)
        status = training_status(vo2max, combined_load_history[-1] if combined_load_history else None)
        status_history = _training_status_history(db, now, weeks, combined_load_history)
        # easy runs against temperature, over 2 years (independent of the slider, see app.fitness.footing_heat)
        environment = heat_env(db, now.date())
        # records at fixed dates (today, -3, -6, -12 months): independent of the slider
        evolution = long_term_evolution(db, _activities(db, RUN_TYPES, now - timedelta(weeks=57)), now, hr_zones)

        readiness = get_readiness(db, now.date())
        bike = bike_suggestions(db)  # AI coach "Suggestions with bike" setting
        suggestions = _suggest_sessions(distribution, gaps, paces_block, hr_zones, mode, readiness, bike)
        summary = _summary(distribution, gaps, environment, training_load_history, cross_training, mode)

        return {
            "weeks": weeks,
            "hr_zones": hr_zones,
            "physio": physio_settings.get(db),  # entered settings (max HR, zones, VO2max calibration)
            "distribution": distribution,
            "gaps": gaps,
            "cross_training": cross_training,
            "training_paces": paces_block,
            "half_projection": records_data.get("prediction"),
            "training_load_history": training_load_history,
            "running_tolerance": tolerance,
            "acwr_explainer": acwr_explainer,
            "combined_load_history": combined_load_history,
            "environment": environment,
            "environment_filling": heat_weather.start(db, now.date()),  # weather still being fetched
            "summary": summary,
            "suggestions": suggestions,
            "bike_suggestions": bike,
            "readiness": readiness,
            "vo2max": vo2max,
            "hr_gap": hr_gap,
            "evolution": evolution,
            "training_status": status,
            "training_status_history": status_history,
            "goal": {"mode": mode.key, "mode_label": mode.label, "upcoming_events": upcoming_events(db, limit=10)},
        }
    finally:
        db.close()


def intensity_needs(db: Session, now: datetime, weeks: int) -> dict:
    """Zone distribution over `weeks` weeks and days since the last threshold
    and speed workout: same computations as the Analysis tab (the maintenance plan uses them to
    target what is missing, without contradicting the analysis)."""
    hr_zones = get_hr_zones(db)
    if not hr_zones:
        return {"available": False, "reason": "hr_zones_unavailable"}
    zone_time = _ZoneTimer(hr_zones, db)
    runs = _activities(db, RUN_TYPES, now - timedelta(days=max(GAP_LOOKBACK_DAYS, weeks * 7)))
    loaded = stream_rows.prefetch(db, runs)  # noqa: F841 (kept alive while the zone times read them)
    # rolling days here: the plan wants a constant history, whatever the day of the week
    distribution = _zone_distribution(runs, zone_time, now, weeks, window_start=now - timedelta(days=weeks * 7))
    if not distribution.get("available"):
        return {"available": False, "reason": distribution.get("reason")}
    return {"available": True, "distribution": distribution, "gaps": _intensity_gaps(runs, zone_time, now)}


def _activities(db: Session, types: set[str], since: datetime) -> list[Activity]:
    """Activities of the given types since `since`, from most recent to oldest."""
    return (
        db.query(Activity)
        .filter(Activity.type.in_(types))
        .filter(Activity.start_date_local >= since)
        .order_by(Activity.start_date_local.desc())
        .all()
    )


# --- Zones cardiaques -------------------------------------------------------------------


def _zone_max(zone: dict) -> float | None:
    """Upper bound of a zone; None for the last one (max = -1, Strava convention)."""
    hi = zone.get("max")
    return None if hi is None or hi == -1 else hi


def _hr_zone_for_value(hr: float, hr_zones: list[dict]) -> int:
    """Zone number (1..n) of a heart rate."""
    for i, z in enumerate(hr_zones, start=1):
        hi = _zone_max(z)
        if hr >= z["min"] and (hi is None or hr <= hi):
            return i
    return len(hr_zones)


def _zone_seconds(activity: Activity, hr_zones: list[dict], db: Session,
                  fetch_budget: list[int] | None = None) -> dict[int, float]:
    """Time (s) per zone for a workout: actual second-by-second stream when
    relevant (catches a hard block buried in the warm-up/recovery, e.g. 15 min of
    threshold in the middle of a run with an "easy" average HR), otherwise session average HR
    as a fallback (less accurate but free). The stream is only tried for workouts
    neither clearly short nor clearly easy on average -- no API call
    wasted on a quiet 20 min easy run."""
    if not activity.moving_time_s:
        return {}

    avg_zone = _hr_zone_for_value(activity.average_heartrate, hr_zones) if activity.average_heartrate else None
    eligible_for_stream = (
        avg_zone is not None
        and activity.moving_time_s >= STREAM_CHECK_MIN_DURATION_S
        and avg_zone >= STREAM_CHECK_MIN_ZONE
    )
    if eligible_for_stream and fetch_budget is not None and not is_cached(activity, db):
        # a download: bounded per analysis, the run is estimated from its average HR beyond
        if fetch_budget[0] <= 0:
            eligible_for_stream = False
        else:
            fetch_budget[0] -= 1
    if eligible_for_stream:
        streams = get_or_fetch_streams(activity, db)
        if streams and streams.get("heartrate") and streams.get("time"):
            t, hr = streams["time"], streams["heartrate"]
            secs: dict[int, float] = defaultdict(float)
            zone_of: dict[float, int] = {}  # a run holds thousands of points but about 60 different heart rates
            for i in range(1, len(t)):
                zone = zone_of.get(hr[i])
                if zone is None:
                    zone = zone_of[hr[i]] = _hr_zone_for_value(hr[i], hr_zones)
                secs[zone] += t[i] - t[i - 1]
            if secs:
                return dict(secs)

    if avg_zone is None:
        return {}
    return {avg_zone: activity.moving_time_s}


class _ZoneTimer:
    """Time per zone of each workout, computed only once per analysis.

    The same run is used for the zone distribution, the detection of quality
    workouts, the period load and the status timeline: without this cache, its
    stream (thousands of points in JSON) would be re-read and re-scanned each time.
    """

    def __init__(self, hr_zones: list[dict], db: Session):
        self.hr_zones = hr_zones
        self._db = db
        self._cache: dict[int, dict[int, float]] = {}
        self._budget = [MAX_STREAM_FETCHES]

    def __call__(self, activity: Activity) -> dict[int, float]:
        if activity.id not in self._cache:
            self._cache[activity.id] = _zone_seconds(activity, self.hr_zones, self._db, self._budget)
        return self._cache[activity.id]


def _zone_distribution(runs: list[Activity], zone_time: _ZoneTimer | None, now: datetime, weeks: int,
                       window_start: datetime | None = None) -> dict:
    """Distribution of running time per zone over the period (calendar weeks, unless
    `window_start` is explicit), and polarisation verdict."""
    if zone_time is None:
        return {"available": False, "reason": "hr_zones_unavailable"}

    window_start = window_start or period_start(now, weeks)
    time_by_zone: dict[int, float] = defaultdict(float)
    classified = 0
    for a in runs:
        if a.start_date_local < window_start:
            continue
        secs = zone_time(a)
        if not secs:
            continue
        for z, s in secs.items():
            time_by_zone[z] += s
        classified += 1

    total_s = sum(time_by_zone.values())
    if total_s == 0:
        return {"available": False, "reason": "no_workout_with_hr"}

    by_zone = [
        {
            "zone": i,
            "pct_time": round(time_by_zone.get(i, 0) / total_s * 100, 1),
            "minutes": round(time_by_zone.get(i, 0) / 60, 1),
        }
        for i in range(1, len(zone_time.hr_zones) + 1)
    ]
    easy_pct = sum(b["pct_time"] for b in by_zone if b["zone"] in (1, 2))
    moderate_pct = next((b["pct_time"] for b in by_zone if b["zone"] == 3), 0.0)
    hard_pct = sum(b["pct_time"] for b in by_zone if b["zone"] in (4, 5))

    if moderate_pct > ZONE_GRISE_ALERT_PCT:
        verdict = "grey_zone_excess"
    elif easy_pct < EASY_MIN_PCT:
        verdict = "not_enough_easy"
    else:
        verdict = "polarised_ok"

    return {
        "available": True,
        "weeks": weeks,
        "classified_sessions": classified,
        "by_zone": by_zone,
        "easy_pct": round(easy_pct, 1),
        "moderate_pct": round(moderate_pct, 1),
        "hard_pct": round(hard_pct, 1),
        "verdict": verdict,
    }


def level_tile(db: Session, now: datetime, weeks: int) -> dict:
    """Same four curves on initial load and after the runner changes calibration."""
    vo2 = with_level_mas(estimate_vo2max(db, now, weeks), current_level(db, now.date()))
    series = vo2.get("series") or []
    levels = level_history(db, now.date(), [date.fromisoformat(p["week_ending"]) for p in series])
    for point, level in zip(series, levels, strict=True):
        point.update(level or {"vdot": None, "mas": None, "leger": None})
    return vo2


# --- Training load ----------------------------------------------------------------------


def _calendar_weeks(now: datetime, weeks: int) -> list[tuple[date, date, bool]]:
    """Calendar weeks Monday -> Sunday, from oldest to most recent:
    (Monday, last day counted, current week?). The last one is the current week,
    counted from Monday up to today."""
    today = now.date()
    monday = today - timedelta(days=today.weekday())
    out = []
    for w in range(weeks - 1, -1, -1):
        start = monday - timedelta(days=7 * w)
        current = w == 0
        out.append((start, today if current else start + timedelta(days=6), current))
    return out


def _training_load_history(db: Session, now: datetime, weeks: int) -> list[dict]:
    """Running load per calendar week (Monday -> Sunday, current week up to
    today): ACWR (Gabbett), monotony (Foster 1996 --
    overload/illness linked to overly uniform training, even at constant volume) and
    ramp rate (increase vs previous week, rule of thumb of ~10-15%/week max)."""
    rows = _activities(db, RUN_TYPES, now - timedelta(days=weeks * 7 + 28))

    daily_km: dict[date, float] = defaultdict(float)
    for a in rows:
        daily_km[a.start_date_local.date()] += (a.distance_m or 0) / 1000

    def km_over(end: date, days: int) -> list[float]:
        return [daily_km.get(end - timedelta(days=i), 0.0) for i in range(days)]

    history = []
    prev_acute_km = None
    for start, end, current in _calendar_weeks(now, weeks):
        acute_km = sum(km_over(end, (end - start).days + 1))
        # ACWR over 7 rolling days / 28 days: for the current week, a Monday would only count
        # one day of running and would drop the ratio -- the Gabbett definition is kept.
        rolling_km = sum(km_over(end, 7))
        chronic_km_week = sum(km_over(end, 28)) / 4
        ratio = round(rolling_km / chronic_km_week, 2) if chronic_km_week > 0 else None

        # monotony = mean / standard deviation of daily km over the last 7 days
        week_kms = km_over(end, 7)
        mean_km = rolling_km / 7
        stddev = (sum((k - mean_km) ** 2 for k in week_kms) / 7) ** 0.5
        monotony = round(mean_km / stddev, 2) if stddev > 0 else None

        # incomplete current week: comparing it with the previous one would make no sense
        ramp_pct = round((acute_km - prev_acute_km) / prev_acute_km * 100, 1) if prev_acute_km and not current else None

        history.append({
            "week_start": start.isoformat(),
            "week_ending": end.isoformat(),
            "current": current,
            "acute_km": round(acute_km, 1),
            "rolling_km": round(rolling_km, 1),
            "chronic_km_week": round(chronic_km_week, 1),
            "ratio": ratio,
            "monotony": monotony,
            "ramp_pct": ramp_pct,
        })
        prev_acute_km = acute_km
    return history


def _hr_load_points(activity: Activity, zone_time: _ZoneTimer) -> float:
    """Workout load "Edwards TRIMP" style: minutes spent in each zone
    weighted by the zone number (Z1=x1 ... Z5=x5). Works from HR
    alone, hence applicable to cycling even without a power meter -- not a measure of
    mechanical load/watts, but a measure of cardiovascular load comparable
    across disciplines (the heart does not know whether it is pedalling or running)."""
    return sum(zone * (s / 60) for zone, s in zone_time(activity).items())


def _combined_load_history(db: Session, now: datetime, weeks: int, zone_time: _ZoneTimer | None) -> list[dict]:
    """Overall cardiovascular load run + ride + hike, week by week. Distinct
    from the ACWR (which stays running-only, in km -- the Gabbett literature on the
    acute/chronic ratio is calibrated on a running-type impact load, not
    transferable as is to impact-free cycling). Here the goal is different:
    see the total cardio load, cycling included, so as not to underestimate the overall
    fatigue if cycling is used as a complement/active recovery in large volume."""
    if zone_time is None:
        return []

    rows = _activities(db, RUN_TYPES | RIDE_TYPES | HIKE_TYPES, now - timedelta(days=weeks * 7 + 28))
    daily = {"run": defaultdict(float), "ride": defaultdict(float), "hike": defaultdict(float)}
    for a in rows:
        load = _hr_load_points(a, zone_time)
        if load <= 0:
            continue
        sport = "run" if a.type in RUN_TYPES else "ride" if a.type in RIDE_TYPES else "hike"
        daily[sport][a.start_date_local.date()] += load

    def total(sport: str, days: list[date]) -> float:
        return sum(daily[sport].get(d, 0.0) for d in days)

    history = []
    for start, end, current in _calendar_weeks(now, weeks):
        week_days = [end - timedelta(days=i) for i in range((end - start).days + 1)]
        rolling_days = [end - timedelta(days=i) for i in range(7)]
        chronic_days = [end - timedelta(days=i) for i in range(28)]
        loads = {sport: total(sport, week_days) for sport in daily}
        week_total = sum(loads.values())
        rolling_total = sum(total(sport, rolling_days) for sport in daily)
        chronic_week = sum(total(sport, chronic_days) for sport in daily) / 4
        history.append({
            "week_start": start.isoformat(),
            "week_ending": end.isoformat(),
            "current": current,
            "run_load": round(loads["run"], 1),
            "ride_load": round(loads["ride"], 1),
            "hike_load": round(loads["hike"], 1),
            "total_load": round(week_total, 1),
            "ratio": round(rolling_total / chronic_week, 2) if chronic_week > 0 else None,
        })
    return history


def _blank_weeks_without_hr(db: Session, history: list[dict]) -> dict | None:
    """Weeks with activities but NO heart rate (old data
    without a sensor): None rather than 0, so that the chart shows a gap and not a
    misleading zero load. Modifies `history` in place and returns the affected range
    to explain it in the UI."""
    if not history:
        return None
    first = date.fromisoformat(history[0]["week_start"])
    rows = (
        db.query(Activity.start_date_local, Activity.average_heartrate)
        .filter(Activity.type.in_(RUN_TYPES | RIDE_TYPES | HIKE_TYPES))
        .filter(Activity.start_date_local >= datetime.combine(first, datetime.min.time()))
        .all()
    )
    blanked = []
    for w in history:
        start, end = date.fromisoformat(w["week_start"]), date.fromisoformat(w["week_ending"])
        week = [hr for d, hr in rows if d and start <= d.date() <= end]
        if week and all(hr is None for hr in week):
            for k in ("run_load", "ride_load", "hike_load", "total_load", "ratio"):
                w[k] = None
            blanked.append((start, end))
    if not blanked:
        return None
    return {"weeks": len(blanked), "from": blanked[0][0].isoformat(), "to": blanked[-1][1].isoformat()}


def _training_status_history(db: Session, now: datetime, weeks: int, loads: list[dict]) -> list[dict]:
    """Training status week by week over the slider period (same computation as
    today's status, replayed at the end of each week). VO2max trend of a week =
    28-day median at that date - 28-day median four weeks earlier. `loads`: _combined_load_history."""
    if not loads:
        return []
    vo2_series = estimate_vo2max(db, now, weeks + 4).get("series", [])

    history = []
    for i, week in enumerate(loads):
        cur = vo2_series[i + 4]["vo2max"] if i + 4 < len(vo2_series) else None
        prev = vo2_series[i]["vo2max"] if i < len(vo2_series) else None
        delta = round(cur - prev, 1) if cur is not None and prev is not None else None
        st = training_status({"available": delta is not None, "delta": delta}, week)
        history.append({
            "week_start": week["week_start"],
            "week_ending": week["week_ending"],
            "key": st.get("key"),
            "label": st.get("label", "No status"),
            "load_ratio": week.get("ratio"),
            "vo2_delta": delta,
        })
    return history


def _acwr_explainer(latest: dict | None) -> str:
    """Explanation of the ACWR with your actual numbers of the week, not an abstract
    formula -- the computation becomes concrete rather than a black box."""
    generic = (
        "ACWR = acute load (km run over the last 7 days) ÷ chronic load "
        "(average km/week over the last 28 days). Gabbett thresholds (2016): "
        "<0.8 = low load (detraining/return), 0.8-1.3 = optimal zone, "
        "1.3-1.5 = caution, >1.5 = high injury risk."
    )
    if not latest or not latest["ratio"]:
        return generic
    return (
        f"{generic} Today: {latest['rolling_km']} km over 7 days (acute) ÷ {latest['chronic_km_week']} km a week "
        f"over 28 days (chronic) = {latest['ratio']}."
    )


# --- Quality workouts, sports, paces ----------------------------------------------------


def _intensity_gaps(runs: list[Activity], zone_time: _ZoneTimer | None, now: datetime) -> list[dict]:
    """Days elapsed since the last threshold and speed / VO2max workout."""
    if zone_time is None:
        return []
    hr_zones = zone_time.hr_zones

    def is_threshold(a: Activity) -> bool:
        """Threshold workout: intervals or enough time in Z3/Z4."""
        if a.workout_type == WORKOUT_TYPE_INTERVALS:
            return True
        secs = zone_time(a)
        # same logic/same numbers as the distribution -- a "threshold" workout for
        # one must be one for the other, otherwise the report contradicts itself.
        return secs.get(4, 0) / 60 >= HARD_BLOCK_Z4_MINUTES or secs.get(3, 0) / 60 >= HARD_BLOCK_Z3_MINUTES

    def is_high_intensity(a: Activity) -> bool:
        """Speed / VO2max workout: race, intervals, or time in Z5."""
        if a.workout_type in (WORKOUT_TYPE_RACE, WORKOUT_TYPE_INTERVALS):
            return True
        secs = zone_time(a)
        if secs.get(5, 0) > 0 or secs.get(4, 0) / 60 >= HARD_BLOCK_Z4_MINUTES:
            return True
        # fallback without stream (workout too short/easy on average to trigger its
        # reading in `_zone_seconds`): max HR already in the database, no extra cost.
        z5_min = hr_zones[4]["min"] if len(hr_zones) > 4 else None
        return z5_min is not None and a.max_heartrate is not None and a.max_heartrate >= z5_min

    def days_since(predicate) -> int | None:
        for a in runs:  # already sorted from most recent to oldest
            if predicate(a):
                return (now.date() - a.start_date_local.date()).days
        return None

    return [
        _build_gap("threshold", "Threshold (T)", days_since(is_threshold)),
        _build_gap("interval", "Speed / VO2max (I-R)", days_since(is_high_intensity)),
    ]


def _build_gap(kind: str, label: str, days: int | None) -> dict:
    """Severity (green / orange / red) and text of a missing quality workout."""
    if days is None:
        severity = "red"
        note = f"no workout detected over the last {GAP_LOOKBACK_DAYS // 7} weeks"
    elif days <= GAP_OK_DAYS:
        severity = "green"
        note = f"last workout {days} d ago"
    elif days <= GAP_WARN_DAYS:
        severity = "orange"
        note = f"last workout {days} d ago — to reschedule soon"
    else:
        severity = "red"
        note = f"last workout {days} d ago — significant gap"
    return {"kind": kind, "label": label, "days_since": days, "severity": severity, "note": note}


def _training_paces_block(db: Session, records_data: dict, vo2: dict) -> dict:
    """Coach paces follow the current level even when a faster record exists."""
    level = vo2.get("level_source")
    best = None if level else best_vdot(records_data["bests"])
    vdot, source = pace_reference(db, level, best[0] if best else None, vo2.get("current"))
    if vdot is None:
        return {"available": False}
    return {
        "available": True,
        "vdot": vdot,
        "mas": round(mas_kmh(vdot), 1),
        "source": source,
        "source_activity": best[1]["name"] if best else None,
        "source_distance_km": best[1]["distance_km"] if best else None,
        "paces": training_paces(vdot),
    }


# --- Summary ----------------------------------------------------------------------------


def _summary(
    distribution: dict,
    gaps: list[dict],
    environment: dict,
    training_load_history: list[dict],
    cross_training: dict,
    mode: TrainingMode,
) -> dict:
    """Deliberately short summary: one line per point, key number first."""
    strengths, weaknesses = [], []

    if distribution.get("available"):
        if distribution["verdict"] == "grey_zone_excess":
            weaknesses.append(f"Grey zone: {distribution['moderate_pct']}% of the time in Z3 (target <20%).")
        elif distribution["verdict"] == "not_enough_easy":
            weaknesses.append(f"Not enough easy running: {distribution['easy_pct']}% in Z1-Z2 (target >70%).")
        else:
            strengths.append(f"Polarised intensity: {distribution['easy_pct']}% easy, {distribution['hard_pct']}% hard.")

    # Return from injury: the absence of threshold / VO2max work is not a gap to correct.
    for gap in (gaps if mode.flag_intensity_gaps else []):
        short = gap["label"].split(" (")[0]
        if gap["severity"] == "red":
            days = gap["days_since"]
            weaknesses.append(f"{short}: {'no workout' if days is None else f'{days} d without a workout'}.")
        elif gap["severity"] == "green":
            strengths.append(f"{short} trained {gap['days_since']} d ago.")

    if environment.get("available"):
        heat = environment["heat"]
        hot = environment["neutral"]["to_c"]
        if heat and heat["pace_s_per_c"] >= 1:
            weaknesses.append(f"Heat: easy runs +{heat['pace_s_per_c']} s/km per °C above {hot} °C, at equal HR.")
        elif not heat:
            strengths.append(f"Easy runs without measurable effect of temperature up to {hot} °C.")

    if cross_training.get("available"):
        hike = cross_training["sports"]["hike"]
        if hike["count"]:
            strengths.append(f"Hiking: {hike['count']} outings, {hike['hours']} h, {hike['elevation_m']} m elevation gain (aerobic base).")

    if training_load_history:
        latest = training_load_history[-1]
        # incomplete current week: the increase is judged on the last completed week
        done = [w for w in training_load_history if not w["current"]]
        ramp = done[-1]["ramp_pct"] if done else None
        if ramp is not None and ramp > RAMP_ALERT_PCT:
            weaknesses.append(f"Load +{ramp}% vs previous week (max ~10-15%): injury risk.")
        if latest["monotony"] is not None and latest["monotony"] > MONOTONY_ALERT:
            weaknesses.append(f"Monotonous week (index {latest['monotony']}, target <2).")

    return {"strengths": strengths, "weaknesses": weaknesses}


# --- Suggested workouts -----------------------------------------------------------------

# Workout templates: minutes spent in each HR zone (Z1..Z5), warm-up and
# cool-down included. Usual values of template workouts (Daniels / Seiler), not
# measurements: HR takes ~30-60 s to rise, so a 3 min rep in Z5 actually spends
# only ~1-2 min in the zone -- the intention of the workout is kept.
SESSION_TEMPLATES = {
    "easy": {
        "title": "Easy run",
        "duration": 50,
        "zones": {1: 10, 2: 40},
        "pace_key": "easy",
        "structure": "45-50 min at endurance pace, comfortable conversation.",
        # bike: ~1.5 times the running time at endurance pace (see app.plan.bike)
        "bike": "Bike: 1 h 15 at Z2 endurance (56-75 % FTP), conversation possible.",
    },
    "long": {
        "title": "Long run",
        "duration": 90,
        "zones": {1: 10, 2: 75, 3: 5},
        "pace_key": "easy",
        "structure": "80-100 min at endurance pace, last part without speeding up.",
        "bike": "Bike: 2 h 15 at Z2 endurance, smooth (less impact for a similar aerobic volume).",
    },
    "threshold": {
        "title": "Threshold 2 x 10 min",
        "duration": 60,
        "zones": {1: 6, 2: 24, 3: 2, 4: 20, 5: 0},
        "pace_key": "threshold",
        "structure": "15 min warm-up, 2 x 10 min at threshold (2 min jog recovery), 10 min cool-down.",
        "bike": "Bike: 20 min warm-up, 2 x 12 min at Z4 threshold (95-105 % FTP, 3 min recovery), 15 min cool-down.",
    },
    "interval": {
        "title": "VO2max 6 x 3 min",
        "duration": 55,
        "zones": {1: 12, 2: 22, 3: 2, 4: 6, 5: 13},
        "pace_key": "interval",
        "structure": "15 min warm-up, 6 x 3 min fast (2-3 min jog recovery), 10 min cool-down.",
        "bike": "Bike: 20 min warm-up, 6 x 3 min at Z5 MAP (106-120 % FTP, 3 min easy recovery), 15 min cool-down.",
    },
    "recovery": {
        "title": "Active recovery",
        "duration": 30,
        "zones": {1: 30},
        "pace_key": "recovery",
        "structure": "30 min very easy, low HR.",
        "bike": "Bike: 45 min Z1 recovery (< 55 % FTP), very easy spinning.",
    },
}
MAX_SUGGESTIONS = 3
HARD_SESSIONS = {"threshold", "interval"}


def _adjust_for_readiness(
    picks: list[tuple[str, str]], readiness: dict | None, mode: TrainingMode
) -> tuple[list[tuple[str, str]], str | None]:
    """Filter workouts according to today's recovery. Return (workouts, displayed note)."""
    if not readiness or not readiness.get("available") or readiness["level"] == "ready":
        return picks, None
    score = readiness["score"]
    if readiness["level"] == "rest":
        key = "recovery" if "recovery" in mode.allowed_sessions else "easy"
        return [(key, f"Today's recovery {score}/100: let the body recover.")], (
            f"Recovery {score}/100: workouts replaced by recovery."
        )
    kept = [p for p in picks if p[0] not in HARD_SESSIONS]
    if len(kept) == len(picks):
        return picks, None
    if "easy" in mode.allowed_sessions and not any(k == "easy" for k, _ in kept):
        kept.insert(0, ("easy", f"Partial recovery ({score}/100): easy run instead of intensity."))
    return kept, f"Recovery {score}/100: intense workouts postponed to a better-recovered day."


def _session_picks(distribution: dict, gaps: list[dict], mode: TrainingMode) -> list[tuple[str, str]]:
    """(workout type, reason) of what the period lacks, by priority; the training mode bounds the types (e.g. no intensity
    when returning from injury)."""
    picks: list[tuple[str, str]] = []
    if distribution["verdict"] == "not_enough_easy":
        picks.append(("easy", "Easy volume (Z1-Z2) is missing: endurance base before intensity."))
    elif distribution["verdict"] == "grey_zone_excess":
        picks.append(("easy", "Too much Z3: a true easy run replaces runs at moderate pace."))
    gap_by_kind = {g["kind"]: g for g in gaps}
    for kind, name in (("threshold", "Threshold"), ("interval", "Speed / VO2max")):
        gap = gap_by_kind.get(kind)
        if gap and gap["severity"] != "green":
            picks.append((kind, f"{name} not trained recently ({gap['note']})."))
    if distribution["easy_pct"] >= EASY_MIN_PCT:
        picks.append(("long", "Maintain base endurance with a long run."))
    allowed = [p for p in picks if p[0] in mode.allowed_sessions]
    return allowed or [p for p in (
        ("easy", "Maintain easy volume."),
        ("long", "Maintain base endurance."),
        ("recovery", "Active recovery between two runs."),
    ) if p[0] in mode.allowed_sessions]


def _suggested(key: str, why: str, paces_block: dict, hr_zones: list[dict], bike: bool) -> dict:
    """Workout offered: its template with the paces and the HR zones of the runner."""
    tpl = SESSION_TEMPLATES[key]
    paces = paces_block["paces"][tpl["pace_key"]] if paces_block.get("available") else None
    minutes = {z: m for z, m in tpl["zones"].items() if z <= len(hr_zones)}
    total = sum(minutes.values()) or 1
    return {
        "key": key,
        "title": tpl["title"],
        "why": why,
        "duration_min": tpl["duration"],
        "structure": tpl["structure"],
        "pace": f"{fmt_pace_range(paces)}/km" if paces else None,
        "zones": [{"zone": z, "minutes": minutes.get(z, 0), "pct_time": round(minutes.get(z, 0) / total * 100, 1),
                   "hr_min": zone["min"], "hr_max": _zone_max(zone)} for z, zone in enumerate(hr_zones, 1)],
        **({"bike": tpl["bike"]} if bike else {}),
    }


def _suggest_sessions(
    distribution: dict,
    gaps: list[dict],
    paces_block: dict,
    hr_zones: list[dict] | None,
    mode: TrainingMode,
    readiness: dict | None = None,
    bike: bool = False,
) -> dict:
    """Workouts offered according to the gaps of the period (zone distribution and
    last threshold / VO2max workouts), with expected HR zones. The training mode
    bounds the workout types; today's recovery takes precedence: no intensity if it
    is partial, recovery only if fatigue is marked. `bike`: each workout has its
    bike alternative (AI coach setting)."""
    if not hr_zones or not distribution.get("available"):
        return {"available": False}
    picks, readiness_note = _adjust_for_readiness(_session_picks(distribution, gaps, mode), readiness, mode)
    # a single instance of each workout type (the first reason given), in order of priority
    why_by_key: dict[str, str] = {}
    for key, why in picks:
        why_by_key.setdefault(key, why)
    sessions = [_suggested(key, why, paces_block, hr_zones, bike) for key, why in list(why_by_key.items())[:MAX_SUGGESTIONS]]
    return {"available": True, "readiness_note": readiness_note, "sessions": sessions}

