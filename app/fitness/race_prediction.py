"""Day-to-day race prediction (Analysis tab): 5 km, 10 km, half marathon, marathon.

Same model as the Plan tab (app.fitness.endurance): time = distance ÷ (MAS × share of MAS
sustainable over the distance).
- MAS: that of today's level (app.fitness.level: last runs × calibration of the Analysis tab), recomputed every day.
- Share of MAS: predicted today for the distance (volume of the last 4 full weeks, longest run of the last 30 days),
  lowered by a high HR drift in the long runs. `share_today` is the only source of it: the Plan tab (endurance of a new
  or saved plan, chance of success) and the race times of the Calendar tab read the same value.
- Fast / cautious: range of the MAS between the runs, wider with few runs and as the last run gets older
  (app.fitness.recent_runs_level). Without enough heart rate data (level of a reference race): bounds of the share.
Order of magnitude, not a statistical interval.
"""

from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.fitness.cache import cached, level_spread, training_history
from app.fitness.history import endurance_by_day, recent_running
from app.fitness.level import current_level, level_history
from app.fitness.recent_runs_level import drift_by_day, share_shift
from app.fitness.training_status import MIN_SERIES_WEEKS
from app.fitness.vdot import race_time_s, mas_kmh
from app.fitness import endurance as en
from app.goals.races import road_goal_key

DISTANCES = (("5k", "5 km", 5.0), ("10k", "10 km", 10.0), ("half", "Half", 21.0975), ("marathon", "Marathon", 42.195))


def _time_s(km: float, mas: float, fraction: float) -> int:
    return round(km / (mas * fraction) * 3600)


def share_today(db: Session, goal: str, today: date | None = None, end: float | None = None) -> dict:
    """Share of MAS sustainable today over the distance of `goal`: app.fitness.endurance.predict, its `predicted` lowered by
    the HR drift of the long runs (`shift`). `end`: share targeted on race day, when set by the runner."""
    today = today or date.today()
    level = current_level(db, today)
    runs = level["fitness"].get("runs") if level else None
    return _share(goal, runs, recent_running(db, today)["weekly_km"], training_history(db, today).get("longest_run_30d_km"), end)


def _share(goal: str, runs: dict | None, weekly_km: float, longest_km: float | None, end: float | None = None) -> dict:
    pred = en.predict(goal, weekly_km, longest_km, end)
    shift = share_shift(goal, runs["drift_pct"]) if runs else 0.0
    drift = [f"HR drift of the long runs {runs['drift_pct']:.0f} %: {shift * 100:.1f} pt"] if shift else []
    return {**pred, "predicted": round(pred["predicted"] + shift, 3), "shift": shift, "drift": drift}


def _speeds(level: dict) -> tuple[float, float, float]:
    runs, mas = level["fitness"].get("runs"), mas_kmh(level["vdot"])
    fast, slow = (mas * runs["mas_high"] / runs["mas"], mas * runs["mas_low"] / runs["mas"]) if runs else (mas, mas)
    return fast, mas, slow


def _times(km: float, speeds: tuple[float, float, float], runs: dict | None, share: dict) -> dict:
    fast, mas, slow = speeds
    fraction = share["predicted"]
    return {"low_s": _time_s(km, fast, fraction if runs else share["max"]), "mid_s": _time_s(km, mas, fraction),
            "high_s": _time_s(km, slow, fraction if runs else share["min"]),
            "fraction": fraction, "share": share, "mas": mas}


def predict_distance(db: Session, goal: str, km: float, level: dict, today: date) -> dict:
    """Time of the day over `km` for a level (app.fitness.level)."""
    runs = level["fitness"].get("runs")
    share = _share(goal, runs, recent_running(db, today)["weekly_km"], training_history(db, today).get("longest_run_30d_km"))
    return _times(km, _speeds(level), runs, share)


def flat_time(db: Session, km: float, level: dict | None, today: date) -> dict | None:
    """Road time of the day over `km`, up to the marathon: {"km", "seconds"}; None without a level. Used for a trail race
    (km-effort) of a runner without a trail result."""
    if not level or not km:
        return None
    km = min(km, DISTANCES[-1][2])
    return {"km": km, "seconds": predict_distance(db, road_goal_key(km), km, level, today)["mid_s"]}


def predict_races(db: Session, today: date | None = None) -> dict:
    """Today's predictions: time, range and predicted share of MAS per distance; `runs`: what the level was read on
    (None: reference race)."""
    today = today or date.today()
    level = current_level(db, today)  # today's level × calibration from the Analysis tab
    if not level:
        return {"available": False}
    fitness, raw_vdot, vdot, runs = level["fitness"], level["raw_vdot"], level["vdot"], level["fitness"].get("runs")
    fast, mas, slow = _speeds(level)
    weekly_km = recent_running(db, today)["weekly_km"]  # last 4 full weeks, like the plan
    longest_km = training_history(db, today).get("longest_run_30d_km")  # as in the plan
    races = []
    for key, label, km in DISTANCES:
        pred = _share(key, runs, weekly_km, longest_km)
        times = _times(km, (fast, mas, slow), runs, pred)
        shift, fraction = pred["shift"], pred["predicted"]
        limited = fraction < pred["end"]
        races.append({
            "key": key, "label": label, "distance_km": km,
            "low_s": times["low_s"], "mid_s": times["mid_s"], "high_s": times["high_s"],
            "pace_s": round(3600 / (mas * fraction), 1),
            "fraction": fraction, "fraction_end": pred["end"], "shift": shift,
            "corrections": [f for f in pred["factors"] if "no limit" not in f] + pred["drift"] if limited else [],
            "factors": pred["factors"],  # all terms of the estimate, for the information bubble
            "equivalent_s": round(race_time_s(vdot, km)) if limited else None,
        })
    return {
        "available": True,
        "date": today.isoformat(),
        "vdot": vdot,
        "raw_vdot": raw_vdot,
        "mas": round(mas, 1), "mas_low": round(slow, 1), "mas_high": round(fast, 1),
        "calibration_pct": level["calibration_pct"],
        "confidence": fitness.get("confidence"),
        "method": fitness.get("method"),
        "reference": fitness.get("race_label"),
        "runs": runs,
        "mas_test": fitness.get("mas_test"),
        "weekly_km": weekly_km,
        "longest_km": longest_km,
        "races": races,
    }


TIMES = ("low_s", "mid_s", "high_s")


def _day_times(level: dict | None, spread: tuple[float, float] | None, drift: float | None, weekly_km: float,
               longest_km: float) -> dict[str, dict] | None:
    """Times of each distance on a past day, by the rule of `predict_races`."""
    if level is None:
        return None
    mas, runs = mas_kmh(level["vdot"]), {"drift_pct": drift} if spread else None
    fast, slow = spread or (1.0, 1.0)
    return {key: _times(km, (mas * fast, mas, mas * slow), runs, _share(key, runs, weekly_km, longest_km))
            for key, _, km in DISTANCES}


def _history(db: Session, weeks: int, today: date) -> dict:
    days = [today - timedelta(weeks=w) for w in range(max(weeks, MIN_SERIES_WEEKS) - 1, -1, -1)]
    read = zip(level_history(db, today, days), level_spread(db, today, tuple(days)), drift_by_day(db, days),
               endurance_by_day(db, days), strict=True)
    times = [_day_times(level, spread, drift, *endurance) for level, spread, drift, endurance in read]
    now = predict_races(db, today)
    if now["available"]:  # exactly the times of the table: a MAS test rounds its range apart
        times[-1] = {r["key"]: r for r in now["races"]}
    return {"dates": [d.isoformat() for d in days],
            "races": [{"key": key, "label": label, "distance_km": km, **{t: [x and x[key][t] for x in times] for t in TIMES}}
                      for key, label, km in DISTANCES]}


def prediction_history(db: Session, weeks: int, today: date | None = None) -> dict:
    """Times of `predict_races` week by week up to today, on the days of the VO2max curve: {"dates", "races": [{"key",
    "label", "distance_km", "low_s", "mid_s", "high_s"}]}, None on a day without a level. Each day is read with the runs known
    then, and the max HR, heat effect and calibration of today: a change of setting moves the whole curve."""
    today = today or date.today()
    return cached(db, ("prediction_history", today, weeks), lambda: _history(db, weeks, today))
