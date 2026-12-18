"""Numerical summary of a plan (peak volume, km at marathon pace, longest run, phases).

**Indicative** marathon pace (MP) guide: km at MP over the last 10 weeks of a marathon
prep (race excluded), range of published plans reconstructed week by week
(research notes: marathon pace volume of published plans): Pfitzinger 18/55-18/85 ≈ 45 km whatever
the peak (0.3-0.5 × the peak), Higdon Advanced and Arphysio 3h00 0.7-1.0 × the peak (Arphysio
87 km for 85-90 km), Hansons 1.3-1.4 × the peak (130 km). Bounds: MP_PEAK_RATIO × the peak, bounded
by MP_TARGET_KM (Pfitzinger) and MP_MAX_KM (Hansons). A simple displayed guide, no alert.

5 km / 10 km / half (app.plan.road_goals): km at race pace (workouts, reminders, long-run
finish for the half) over the specific block and the taper, compared with a target according to the
level, **inference** from the notes (10 km ≈ 15-24 km: 3-4 workouts × 5-6 km; half ≈ 30-50 km:
4-6 workouts × 6-9 km, French plans; upper bound RACE_PACE_MAX_RATIO × the target, app
calibration, Pheidi sub-1h20 ≈ 67 km for a guide of 50), indicative guide; recommended prep duration. Keys added only
for these goals (the marathon summary is unchanged).
"""

from app.goals.modes import phase_label
from app.plan.intensity import plan_intensity
from app.plan.road_goals import road_goal

MP_TARGET_KM, MP_MAX_KM = 45, 130
MP_PEAK_RATIO = (0.5, 1.4)  # Pfitzinger 18/55 0,51 ; Hansons 1,32-1,41
RACE_PACE_MAX_RATIO = 1.4
MP_WINDOW_WEEKS = 10
CORE_WEEKS = 8  # "core" of the prep: last load weeks before the taper


def plan_meta(plan: dict) -> dict:
    """Summary of the plan weeks (past weeks included for a saved plan)."""
    every = plan["weeks"]
    # season plan (app.plan.chain): the figures are those of the preparation of the race asked for
    season = plan.get("season_plan")
    weeks = [w for w in every if not season or w.get("part") == season["main"]] or every
    sessions = [(w, s) for w in weeks for d in w["days"] for s in d["sessions"]]
    mp_total = sum(s.get("mp_km", 0) for _, s in sessions)
    mp_last = sum(s.get("mp_km", 0) for w, s in sessions
                  if w.get("weeks_to_race") is not None and w["weeks_to_race"] < MP_WINDOW_WEEKS)
    longs = [s.get("total_km", 0) for _, s in sessions if s["kind"] == "L"]
    loading = [w["target_km"] for w in weeks if w["phase"] not in ("taper",) and not w.get("recovery_week")]
    core = loading[-CORE_WEEKS:]

    phases: list[dict] = []
    for w in every:
        if phases and phases[-1]["phase"] == w["phase"]:
            phases[-1]["to_week"] = w["index"]
        else:
            phases.append({"phase": w["phase"], "label": phase_label(w["phase"]),
                           "from_week": w["index"], "to_week": w["index"]})
    for p in phases:
        p["weeks"] = p["to_week"] - p["from_week"] + 1

    marathon = plan.get("goal") == "marathon" and not plan.get("maintenance")
    trajectory = plan.get("trajectory") or {}
    meta = {
        "peak_km": max((w["target_km"] for w in weeks), default=0),
        "core_km": round(sum(core) / len(core)) if core else None,
        "mp_km_total": round(mp_total),
        "mp_km_last10w": round(mp_last),
        **_mp_meta(round(mp_last), max((w["target_km"] for w in weeks), default=0), marathon),
        "longest_long_run_km": round(max(longs, default=0), 1),
        "taper_weeks": sum(1 for w in weeks if w["phase"] == "taper"),
        "phases": phases,
        "test_races": [
            {"week": w["index"], "date": d["date"], "name": s["name"]}
            for w in weeks for d in w["days"] for s in d["sessions"] if s["kind"] == "T"
        ],
        "adjustments": trajectory.get("adjustments", []),
        "intensity": plan_intensity(plan),
    }
    road = None if plan.get("maintenance") else road_goal(plan.get("goal"))
    if road:
        meta.update(_race_pace_meta(plan, road))
    return meta


def _mp_meta(mp_last: float, peak: float, marathon: bool) -> dict:
    """Indicative MP guide of the last 10 weeks (lower and upper bounds)."""
    if not marathon:
        return {"mp_target_km": None, "mp_max_km": None}
    lo = round(min(MP_TARGET_KM, MP_PEAK_RATIO[0] * peak))
    hi = round(min(MP_MAX_KM, MP_PEAK_RATIO[1] * peak))
    return {"mp_target_km": lo, "mp_max_km": hi}


def _race_pace_meta(plan: dict, road) -> dict:
    """Short road race: km at race pace (specific block + taper, and the whole plan),
    target according to the level, recommended prep duration."""
    weeks = plan["weeks"]
    block = round(sum(w.get("rp_km", 0) for w in weeks if w["phase"] in ("specific", "taper")))
    target = round(road.race_pace_target(plan.get("level_vdot") or plan.get("target_vdot") or plan.get("vdot")))
    lo, default, hi = road.plan_weeks
    return {
        "race_pace_label": road.race_label,
        "race_pace_km": block,
        "race_pace_km_total": round(sum(w.get("rp_km", 0) for w in weeks)),
        "race_pace_target_km": target,
        "race_pace_max_km": round(RACE_PACE_MAX_RATIO * target),
        "prep_weeks": {"min": lo, "default": default, "max": hi, "planned": len(weeks),
                       "short": len(weeks) < lo, "long": len(weeks) > hi},
        "taper_factors": list(road.taper_factors),  # volume of the 2 taper weeks (fraction of the peak)
    }
