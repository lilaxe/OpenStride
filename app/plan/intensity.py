"""Intensity distribution of a plan: planned km per pace family, week by week.

Families (paces of app.workouts.intensities, from slowest to fastest):
- easy: base endurance, recoveries, warm-ups, easy runs, easy long run
  (the rest of the week's planned volume);
- race: pace of the goal race (marathon, half marathon, 10 km or 5 km pace; for the marathon also
  MP − 6 s/km (Hansons "strength") and fartlek by feel, estimated at MP);
- threshold: sub-threshold, threshold, and the paces between easy and race that are not the goal
  (marathon pace in a half marathon plan, half marathon pace in a 10 km plan...);
- speed: the paces faster than the goal's race pace, VO2max, R repetitions, % MAS, Yasso, hills.

Km of a library quality workout: work blocks (recoveries excluded),
given distance or duration at the estimation pace of the week's quality VDOT. Km at marathon
pace and at race pace: values already carried by the workout (`mp_km`, `rp_km`), exact
also for long runs and workouts built by the generator (reminders, D-12).
Test race: its distance, as speed up to 10 km, as threshold beyond. A simple reading of the plan,
with no effect on its construction.

Reading guides (marathon): share of MAS held at the target-time pace, and marathon
pace relative to threshold pace (threshold = THRESHOLD_PCT_MAS of the target MAS).
"""

from app.fitness.vdot import race_time_s, mas_kmh
from app.plan.dosing import workout_from_id
from app.plan.sessions import RACE_INTENSITY
from app.plan import tuning
from app.workouts.intensities import THRESHOLD_PCT_MAS, estimation_pace_s
from app.workouts.library import LIBRARY_BY_ID

GROUPS = ("easy", "race", "threshold", "speed")
# Family of each pace when it is not the goal's race pace (see _group)
GROUP_OF = {
    "marathon": "threshold", "mp_strength": "threshold", "fartlek": "threshold",
    "subthreshold": "threshold", "half": "threshold", "threshold": "threshold",
    "10k": "speed", "5k": "speed", "1500": "speed", "interval": "speed", "repetition": "speed",
    "mas": "speed", "yasso": "speed", "hill": "speed",
}
MARATHON_PACES = ("marathon", "mp_strength", "fartlek")
TEST_SPEED_MAX_KM = 10.5  # test race up to 10 km: speed; beyond: threshold
MARATHON_KM = 42.195


def _block_km(block: dict, vdot: float) -> float:
    n = max(1, int(block.get("reps") or 1)) * max(1, int(block.get("sets") or 1))
    if block.get("distance_m"):
        return block["distance_m"] * n / 1000
    seconds = block.get("duration_s") or 0
    if not seconds:
        return 0.0
    return seconds * n / estimation_pace_s(vdot, block["intensity"], block.get("pct_mas"))


def _group(intensity: str, goal: str | None) -> str | None:
    """Family of a pace in the plan of `goal`: the goal's own race pace is always "race"."""
    race = RACE_INTENSITY.get(goal or "")
    if race and (intensity == race or (race == "marathon" and intensity in MARATHON_PACES)):
        return "race"
    return GROUP_OF.get(intensity)


def session_km(session: dict, vdot: float, goal: str | None) -> dict[str, float]:
    """Km per non-endurance family of a plan workout."""
    out = dict.fromkeys(GROUPS[1:], 0.0)
    kind = session.get("kind")
    if kind == "T":
        d = session.get("test_distance_km") or 0
        out["speed" if d <= TEST_SPEED_MAX_KM else "threshold"] += d
        return out
    out[_group("marathon", goal)] += session.get("mp_km") or 0
    workout = (LIBRARY_BY_ID.get(session.get("id")) or workout_from_id(session.get("id"))) if kind == "Q" else None
    if workout:
        for blk in workout["blocks"]:
            group = _group(blk["intensity"], goal)
            if group and blk["intensity"] != "marathon":  # marathon pace: already in mp_km
                out[group] += _block_km(blk, vdot)
    elif session.get("rp_km"):
        race = RACE_INTENSITY.get(goal or "")
        if race and race != "marathon":
            out["race"] += session["rp_km"]
    return out


def plan_intensity(plan: dict) -> dict:
    """Km per family and per week, totals, shares of volume, reading guides (marathon)."""
    goal = plan.get("goal")
    weeks, totals = [], dict.fromkeys(GROUPS, 0.0)
    for w in plan["weeks"]:
        vdot = w.get("quality_vdot") or plan.get("vdot")
        week = dict.fromkeys(GROUPS[1:], 0.0)
        # dates of the workouts behind each family (chart: a click on a bar opens the week / the workout);
        # endurance: the long runs
        dates: dict[str, list[str]] = {g: [] for g in GROUPS}
        for d in w["days"]:
            for s in d["sessions"]:
                if s.get("kind") == "L":
                    dates["easy"].append(d["date"])
                for g, km in session_km(s, vdot, goal).items():
                    week[g] += km
                    if km > 0 and d["date"] not in dates[g]:
                        dates[g].append(d["date"])
        planned = w.get("planned_km") or 0
        week["easy"] = max(planned - sum(week.values()), 0.0)
        row = {"index": w["index"], **{g: round(week[g], 1) for g in GROUPS}, "dates": dates}
        weeks.append(row)
        for g in GROUPS:
            totals[g] += week[g]
    total_km = sum(totals.values())
    groups = [{"key": g, "km": round(totals[g]), "pct": round(100 * totals[g] / total_km, 1) if total_km else 0.0}
              for g in GROUPS]
    return {"total_km": round(total_km), "groups": groups, "weeks": weeks, **_marathon_marks(plan)}


def _marathon_marks(plan: dict) -> dict:
    """Marathon pace of the target level (otherwise current) in % of its MAS and of its threshold speed:
    target-time pace and target MAS when there is one."""
    vdot = plan.get("target_vdot") or plan.get("vdot")
    if plan.get("goal") != "marathon" or plan.get("maintenance") or not vdot:
        return {}
    pace = plan.get("target_pace_s") or race_time_s(vdot, MARATHON_KM) / MARATHON_KM
    speed = 3600 / pace
    mas = mas_kmh(vdot)
    threshold = mas * sum(tuning.pace_zone("threshold", THRESHOLD_PCT_MAS)) / 2
    return {"mp_kmh": round(speed, 1), "mp_mas": round(mas, 1), "mp_from_target": bool(plan.get("target_vdot")),
            "mp_pct_mas": round(100 * speed / mas), "mp_pct_threshold": round(100 * speed / threshold)}
