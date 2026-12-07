"""Sensitivity of easy runs to temperature: effect of temperature on easy pace and HR.

Easy runs only (app.fitness.run_type: "easy"), on road, of at least MIN_DURATION_S, not very
hilly, with HR and weather (Open-Meteo, see app.weather), over HISTORY_WEEKS:
- Efficiency of an easy run: speed scaled to a reference HR through the heart rate reserve
  (aerobic_fitness.ref_speed, Swain / Karvonen), grade-adjusted pace if the source provides it.
- Fitness / season effect removed: each easy run is compared with the median of the easy runs within
  ±BASELINE_DAYS (excluding itself); the difference in % is the effect of the day, including weather. Without this
  adjustment, summer fitness masks the heat (pace × temperature line almost flat).
- Curve rather than line: median difference per BIN_C °C bin. Neutral zone = contiguous
  bins within NEUTRAL_TOLERANCE_PCT of the best difference (run-to-run noise);
  penalty per °C beyond (heat) and below (cold), regression on the easy runs outside the zone
  and those of the boundary bin.
- Readings: "pace at equal HR" (s/km) and "HR at equal pace" (bpm), from the same difference,
  scaled to the typical easy run (median pace and HR).
- Cardiac drift (Friel, pace / HR decoupling): HR / speed ratio of the 2nd half of the
  easy run over the 1st, from cached streams only (never an API call).

Thresholds and windows chosen by the application: orders of magnitude, not a validated model.
"""

import json
import statistics
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import HR_REST
from app.db.models import Activity, ActivityStream
from app.fitness.activity_types import RUN_TYPES, is_trail
from app.fitness.aerobic_fitness import _gap_speed, _hr_max, ref_speed
from app.fitness.run_type import classify_run
from app.weather.cache import get_or_fetch_weather

HISTORY_WEEKS = 104
MIN_DURATION_S = 20 * 60
MAX_CLIMB_M_PER_KM = 15  # without grade-adjusted pace
MAX_CLIMB_M_PER_KM_WITH_GAP = 25
REF_HR_PCT_MAX = 0.75  # reference HR of the efficiency (easy run)
BASELINE_DAYS = 21  # fitness window: ±3 weeks (6 weeks around the easy run)
BASELINE_MIN_RUNS = 4
BIN_C = 5
BIN_MIN_RUNS = 5
MIN_RUNS = 20
NEUTRAL_TOLERANCE_PCT = 1.5  # difference from the best (% points) still "without effect"
WEATHER_FETCH_MAX = 40  # easy runs without cached weather: Open-Meteo calls per request, at most
DRIFT_SKIP_S = 5 * 60  # warm-up excluded from the drift
DRIFT_MIN_S = 25 * 60


def _footings(db: Session, today: date) -> list[Activity]:
    since = datetime.combine(today - timedelta(weeks=HISTORY_WEEKS), datetime.min.time())
    rows = (
        db.query(Activity)
        .filter(Activity.type.in_(RUN_TYPES), Activity.start_date_local >= since)
        .filter(Activity.distance_m > 0, Activity.moving_time_s >= MIN_DURATION_S)
        .filter(Activity.average_heartrate.isnot(None))
        .order_by(Activity.start_date_local)
        .all()
    )
    return [a for a in rows if not is_trail(a) and classify_run(a) == "easy"]


STREAM_BATCH = 500  # ids per IN (...) query, under the SQLite variable limit


def _drift_streams(db: Session, activity_ids: list[int]) -> dict[int, tuple]:
    """(time, distance, HR) JSON of the stored streams of these runs, in one query per batch."""
    found = {}
    for k in range(0, len(activity_ids), STREAM_BATCH):
        found.update({row[0]: row[1:] for row in db.query(
            ActivityStream.activity_id, ActivityStream.time_json, ActivityStream.distance_json,
            ActivityStream.heartrate_json).filter(ActivityStream.activity_id.in_(activity_ids[k:k + STREAM_BATCH]))})
    return found


def _drift(stream: tuple | None) -> float | None:
    """HR / speed decoupling (%): 2nd half vs 1st, warm-up excluded; None without stream."""
    if stream is None or not all(stream):
        return None
    t, d, hr = (json.loads(s) for s in stream)
    if len(t) != len(d) or len(t) != len(hr) or not t or t[-1] < DRIFT_MIN_S:
        return None
    start = next((i for i, x in enumerate(t) if x >= DRIFT_SKIP_S), None)
    if start is None:
        return None
    mid_t = (t[start] + t[-1]) / 2
    mid = next(i for i in range(start, len(t)) if t[i] >= mid_t)

    def ratio(i: int, j: int) -> float | None:
        dt, dd = t[j] - t[i], d[j] - d[i]
        beats = [h for h in hr[i:j] if h]
        if dt <= 0 or dd <= 0 or not beats:
            return None
        return statistics.mean(beats) / (dd / dt)

    first, second = ratio(start, mid), ratio(mid, len(t) - 1)
    if not first or not second:
        return None
    return round((second / first - 1) * 100, 1)


def _regression(points: list[tuple[float, float]]) -> float | None:
    """Slope (y per °C) of a simple linear regression; None if too few points."""
    if len(points) < BIN_MIN_RUNS:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / den if den else None


def footing_heat(db: Session, today: date | None = None, fetch_weather: bool = True) -> dict:
    """Effect of temperature on easy runs, see the module docstring. `fetch_weather`:
    False = cached weather only (no network call, e.g. level computation)."""
    today = today or date.today()
    hr_max = _hr_max(db)
    if not hr_max:
        return {"available": False, "reason": "Max HR unknown (can be set in the Analysis tab)."}
    hr_rest = float(HR_REST)
    hr_ref = REF_HR_PCT_MAX * hr_max

    samples, fetched, skipped = [], 0, 0
    for a in _footings(db, today):
        gap = _gap_speed(a)
        climb = (a.total_elevation_gain or 0) / (a.distance_m / 1000)
        if climb > (MAX_CLIMB_M_PER_KM_WITH_GAP if gap else MAX_CLIMB_M_PER_KM):
            skipped += 1
            continue
        if a.weather_temp_c is None:
            if not fetch_weather or fetched >= WEATHER_FETCH_MAX or a.start_lat is None:
                continue
            fetched += 1
            if not get_or_fetch_weather(a, db):
                continue
        if a.weather_temp_c is None or a.average_heartrate <= hr_rest + 10:
            continue
        speed = gap or a.distance_m / a.moving_time_s
        samples.append({
            "activity_id": a.id,
            "date": a.start_date_local.date(),
            "name": a.name,
            "distance_km": round(a.distance_m / 1000, 1),
            "temp_c": round(a.weather_temp_c, 1),
            "pace_s_km": 1000 / speed,
            "hr": a.average_heartrate,
            "eff": ref_speed(speed, a.average_heartrate, hr_rest, hr_ref),
        })

    for s in samples:
        near = [o["eff"] for o in samples if o is not s and abs((o["date"] - s["date"]).days) <= BASELINE_DAYS]
        s["residual"] = s["eff"] / statistics.median(near) - 1 if len(near) >= BASELINE_MIN_RUNS else None
    samples = [s for s in samples if s["residual"] is not None]
    if len(samples) < MIN_RUNS:
        return {"available": False, "n": len(samples),
                "reason": f"{len(samples)} usable easy runs (HR, weather, comparable fitness): {MIN_RUNS} at least."}

    pace_ref = statistics.median(s["pace_s_km"] for s in samples)
    hr_typ = statistics.median(s["hr"] for s in samples)

    def pace_delta(r: float) -> float:  # s/km at equal HR (positive: slower)
        return pace_ref * (1 / (1 + r) - 1)

    def hr_delta(r: float) -> float:  # bpm at equal pace (positive: higher HR)
        return (hr_typ - hr_rest) * (1 / (1 + r) - 1)

    streams = _drift_streams(db, [s["activity_id"] for s in samples])
    for s in samples:
        s["drift_pct"] = _drift(streams.get(s["activity_id"]))

    lo = int(min(s["temp_c"] for s in samples) // BIN_C * BIN_C)
    bins = []
    for start in range(lo, int(max(s["temp_c"] for s in samples)) + 1, BIN_C):
        group = [s for s in samples if start <= s["temp_c"] < start + BIN_C]
        if len(group) < BIN_MIN_RUNS:
            continue
        r = statistics.median(s["residual"] for s in group)
        drifts = [s["drift_pct"] for s in group if s["drift_pct"] is not None]
        bins.append({
            "from_c": start, "to_c": start + BIN_C, "n": len(group),
            "residual_pct": round(r * 100, 1),
            "pace_delta_s": round(pace_delta(r), 1), "hr_delta_bpm": round(hr_delta(r), 1),
            "drift_pct": round(statistics.median(drifts), 1) if len(drifts) >= BIN_MIN_RUNS else None,
            "drift_n": len(drifts),
        })
    if not bins:
        return {"available": False, "n": len(samples), "reason": "Not enough easy runs per temperature bin."}

    # neutral zone: contiguous bins around the best one, within NEUTRAL_TOLERANCE_PCT
    top = max(range(len(bins)), key=lambda i: bins[i]["residual_pct"])
    floor = bins[top]["residual_pct"] - NEUTRAL_TOLERANCE_PCT
    first = last = top
    while first > 0 and bins[first - 1]["residual_pct"] >= floor and bins[first - 1]["to_c"] == bins[first]["from_c"]:
        first -= 1
    while last < len(bins) - 1 and bins[last + 1]["residual_pct"] >= floor and bins[last + 1]["from_c"] == bins[last]["to_c"]:
        last += 1
    neutral_from, neutral_to = bins[first]["from_c"], bins[last]["to_c"]
    for i, b in enumerate(bins):
        b["neutral"] = first <= i <= last
    warm_pts = [(s["temp_c"], s["residual"]) for s in samples if s["temp_c"] >= neutral_to - BIN_C]
    cold_pts = [(s["temp_c"], s["residual"]) for s in samples if s["temp_c"] < neutral_from + BIN_C]
    hotter = any(s["temp_c"] >= neutral_to for s in samples)
    colder = any(s["temp_c"] < neutral_from for s in samples)
    warm = _regression(warm_pts) if last < len(bins) - 1 and hotter else None
    cold = _regression(cold_pts) if first > 0 and colder else None
    neutral_drift = [b["drift_pct"] for b in bins if b["neutral"] and b["drift_pct"] is not None]

    def effect(slope: float | None, sign: int) -> dict | None:
        """Slope scaled to "per °C away from the optimum" (positive = penalty)."""
        if slope is None:
            return None
        r = -sign * slope  # efficiency loss per °C away (fraction)
        return {"pct_per_c": round(r * 100, 2), "pace_s_per_c": round(pace_ref * r, 1),
                "hr_bpm_per_c": round((hr_typ - hr_rest) * r, 2)}

    return {
        "available": True,
        "n": len(samples),
        "excluded_hilly": skipped,
        "weeks": HISTORY_WEEKS,
        "pace_ref_s_km": round(pace_ref),
        "hr_typical": round(hr_typ),
        "neutral": {"from_c": neutral_from, "to_c": neutral_to},
        "neutral_drift_pct": round(statistics.median(neutral_drift), 1) if neutral_drift else None,
        "heat": effect(warm, +1),
        "cold": effect(cold, -1),
        "bins": bins,
        "runs": [{
            "date": s["date"].isoformat(), "name": s["name"], "distance_km": s["distance_km"],
            "temp_c": s["temp_c"], "residual_pct": round(s["residual"] * 100, 1),
            "pace_delta_s": round(pace_delta(s["residual"]), 1), "hr_delta_bpm": round(hr_delta(s["residual"]), 1),
            "drift_pct": s["drift_pct"],
        } for s in samples],
    }
