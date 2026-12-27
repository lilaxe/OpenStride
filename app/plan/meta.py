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
from app.plan import effort as ef
from app.plan.intensity import plan_intensity
from app.plan.road_goals import road_goal
from app.plan.trail_goals import is_trail_goal

MP_TARGET_KM, MP_MAX_KM = 45, 130
MP_PEAK_RATIO = (0.5, 1.4)  # Pfitzinger 18/55 0,51 ; Hansons 1,32-1,41
RACE_PACE_MAX_RATIO = 1.4
MP_WINDOW_WEEKS = 10
CORE_WEEKS = 8  # "core" of the prep: last load weeks before the taper


def _phase_spans(weeks: list[dict]) -> list[dict]:
    """Phases of the plan with their first and last week."""
    phases: list[dict] = []
    for w in weeks:
        if phases and phases[-1]["phase"] == w["phase"]:
            phases[-1]["to_week"] = w["index"]
        else:
            phases.append({"phase": w["phase"], "label": phase_label(w["phase"]),
                           "from_week": w["index"], "to_week": w["index"]})
    for p in phases:
        p["weeks"] = p["to_week"] - p["from_week"] + 1
    return phases


def _volume_meta(plan: dict, weeks: list[dict], dated: list[tuple]) -> dict:
    """Highest and usual weekly volume, km at marathon pace."""
    core = [w["target_km"] for w in weeks if w["phase"] != "taper" and not w.get("recovery_week")][-CORE_WEEKS:]
    peak = max((w["target_km"] for w in weeks), default=0)
    mp_last = round(sum(s.get("mp_km", 0) for w, _, s in dated
                        if w.get("weeks_to_race") is not None and w["weeks_to_race"] < MP_WINDOW_WEEKS))
    return {
        "peak_km": peak,
        "core_km": round(sum(core) / len(core)) if core else None,
        "mp_km_total": round(sum(s.get("mp_km", 0) for _, _, s in dated)),
        "mp_km_last10w": mp_last,
        **_mp_meta(mp_last, peak, plan.get("goal") == "marathon" and not plan.get("maintenance")),
    }


def race_weeks(plan: dict) -> list[dict]:
    """Weeks devoted to the selected race. A finish-only race has no preparation of its own."""
    season = plan.get("season_plan")
    if not season:
        return plan["weeks"]
    return [w for w in plan["weeks"] if w.get("part") == season["main"]]


def plan_meta(plan: dict) -> dict:
    """Summary of the plan weeks (past weeks included for a saved plan)."""
    every = plan["weeks"]
    # season plan (app.plan.chain): the figures are those of the preparation of the race asked for
    weeks = race_weeks(plan) or every
    dated = [(w, d, s) for w in weeks for d in w["days"] for s in d["sessions"]]
    longs = [s for _, _, s in dated if s["kind"] == "L"]
    # These are inputs from generation. Rebuilding the summary cannot recover them from workouts.
    meta = {
        **{k: v for k, v in (plan.get("meta") or {}).items() if k in ("terrain", "recent_gain_per_km")},
        **_volume_meta(plan, weeks, dated),
        "longest_long_run_km": round(max((s.get("total_km", 0) for s in longs), default=0), 1),
        "taper_weeks": sum(1 for w in weeks if w["phase"] == "taper"),
        "phases": _phase_spans(every),
        "test_races": [{"week": w["index"], "date": d["date"], "name": s["name"]} for w, d, s in dated if s["kind"] == "T"],
        "adjustments": (plan.get("trajectory") or {}).get("adjustments", []),
        "intensity": plan_intensity(plan),
    }
    if is_trail_goal(plan.get("goal") or ""):  # peak_km and core_km are in km-effort, like the targets of the weeks
        longest = max(longs, key=ef.session_effort, default={})
        meta.update(volume_unit="km-effort", longest_effort_km=round(ef.session_effort(longest), 1),
                    longest_effort_run={"km": longest.get("total_km"), "gain_m": longest.get("gain_m")})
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
