"""Facts given to the local AI coach: the coach analysis reduced to aggregates, without activity names, places nor tracks."""

from datetime import date, timedelta

from app.fitness.vdot import fmt_pace, fmt_pace_range
from app.goals.modes import DEFAULT_MODE_KEY, MODES, prep_phase
from app.season.frames import governing_event

LOAD_LABELS = {
    "rolling_km": "km_run_last_7_days",
    "ratio": "acute_to_chronic_load_ratio",
    "monotony": "monotony_index",
    "ramp_pct": "km_increase_vs_previous_week_pct",
}


def build_facts(coach: dict) -> dict:
    """Aggregates of the coach analysis, block by block; a block without data is left out."""
    summary = coach.get("summary", {})
    mode = MODES.get(coach.get("goal", {}).get("mode"), MODES[DEFAULT_MODE_KEY])
    events = coach.get("goal", {}).get("upcoming_events", [])
    return {
        "mode": {"name": mode.label, "guidance": mode.guidance},
        "races": [_race(e) for e in events],
        "period_weeks": coach.get("weeks"),
        "strengths": summary.get("strengths", []),
        "weaknesses": summary.get("weaknesses", []),
        **_intensity(coach.get("distribution", {})),
        **({"training_week": coach["training_week"]} if mode.key == "training_comment" and coach.get("training_week") else {}),
        **_governing_race(events, mode),
        **_gaps(coach, mode),
        **_paces(coach.get("training_paces", {})),
        **_half_projection(coach.get("half_projection")),
        **_level(coach),
        **_evolution(coach.get("evolution", {})),
        **_load(coach.get("training_load_history") or []),
        # Heat / pace slope deliberately not passed on: the small model misread it
        # ("pace decreased by 1.42 degree per km"). The useful finding is already in strengths/weaknesses.
        **_recovery(coach.get("readiness", {})),
        **_proposed(coach.get("suggestions", {})),
        # "Suggestions with bike" setting: the coach suggests cycling, or does not mention it
        "bike_allowed": bool(coach.get("bike_suggestions")),
    }


def _race(e: dict) -> dict:
    return {
        "name": e["name"],
        "date": e["event_date"],
        "days_left": e["days_left"],
        "distance_km": e["distance_km"],
        "target": e["target"],
        "priority": e.get("priority"),
        "kind": e.get("kind"),
        **({"elevation_gain_m": e["elevation_gain_m"]} if e.get("elevation_gain_m") else {}),
    }


def _intensity(dist: dict) -> dict:
    if not dist.get("available"):
        return {}
    return {"intensity_distribution_pct": {"easy_z1_z2": dist["easy_pct"], "moderate_z3": dist["moderate_pct"],
                                           "hard_z4_z5": dist["hard_pct"]}}


def _governing_race(events: list[dict], mode) -> dict:
    """Race governing this week (next A race, or a B race in its race week): the preparation is read against it."""
    today = date.fromisoformat(events[0]["event_date"]) - timedelta(days=events[0]["days_left"]) if events else None
    gov = governing_event(events, today) if events else None
    event = next((e for e in events if gov and e["id"] == gov.id), None)
    out = {}
    if event:
        out["governing_race"] = {"name": event["name"], "priority": event.get("priority"),
                                 "date": event["event_date"], "days_left": event["days_left"]}
    if mode.key == "race_prep":
        out["phase"] = prep_phase(event["days_left"]) if event else "no race defined"
    return out


def _gaps(coach: dict, mode) -> dict:
    """Days since the last quality workouts. Outside the modes that value intensity (return from injury), these gaps
    are not a shortcoming: they are not shown to the model."""
    names = {"threshold": "days_since_threshold_workout"}
    return {names.get(g["kind"], "days_since_speed_workout"): g["days_since"]
            for g in (coach.get("gaps", []) if mode.flag_intensity_gaps else [])}


def _paces(paces: dict) -> dict:
    if not paces.get("available"):
        return {}
    return {"mas_km_h": paces["mas"], "paces_min_km": {p["label"]: fmt_pace_range(p) for p in paces["paces"].values()}}


def _half_projection(proj: dict | None) -> dict:
    if not proj:
        return {}
    h, rem = divmod(int(proj["predicted_seconds"]), 3600)
    return {"half_marathon_projection": {
        "time": f"{h}h{rem // 60:02d}",
        "pace_min_km": fmt_pace(proj["predicted_pace_min_km"]),
        "basis": f"{proj['source_distance_km']} km run on {proj['source_date']}",
    }}


def _level(coach: dict) -> dict:
    out = {}
    status, vo2 = coach.get("training_status", {}), coach.get("vo2max", {})
    if status.get("available"):
        out["training_status"] = {"status": status["label"], "explanation": status["description"]}
    if vo2.get("available"):
        out["estimated_vo2max"] = {"value": vo2["current"], "change_4_weeks": vo2["delta"]}
    return out


def _evolution(evolution: dict) -> dict:
    """Ready-made sentences, one per date: the small model mixed up the dates of a list of nested records. Only
    source for comparing with several months ago."""
    if not evolution.get("available"):
        return {}
    out = {p["period"]: _evolution_sentence(p) for p in evolution["points"]}
    if evolution.get("vs_12_months"):
        out["summary"] = _evolution_summary(evolution["vs_12_months"])
    return {"one_year_evolution": out}


def _load(history: list[dict]) -> dict:
    load = history[-1] if history else None
    if not load:
        return {}
    out = {label: load[k] for k, label in LOAD_LABELS.items() if load.get(k) is not None}
    # incomplete current week: the volume increase is read on the last completed week
    done = [w for w in history if not w.get("current")]
    if done and done[-1].get("ramp_pct") is not None:
        out[LOAD_LABELS["ramp_pct"]] = done[-1]["ramp_pct"]
    return {"load": out}


def _recovery(readiness: dict) -> dict:
    if not readiness.get("available"):
        return {}
    return {"todays_recovery": {
        "score_out_of_100": readiness["score"],
        "level": readiness["label"],
        "advice": readiness["advice"],
        "signals": {c["label"]: f"{c['value']}, {c['note']}" for c in readiness["components"]},
    }}


def _proposed(suggestions: dict) -> dict:
    if not suggestions.get("available"):
        return {}
    return {"proposed_workouts": [
        {"title": s["title"], "reason": s["why"], "duration_min": s["duration_min"],
         **({"bike_alternative": s["bike"]} if s.get("bike") else {})}
        for s in suggestions["sessions"]
    ]}


def _evolution_sentence(p: dict) -> str:
    """Record of one date in one sentence (volume, easy runs, VO2max)."""
    parts = [f"{p['km_per_week']} km per week ({p['runs']} runs over 4 weeks)"]
    f = p.get("easy_runs")
    parts.append(
        f"easy runs at {f['median_pace_min_km']} min/km for an HR of {f['median_hr_bpm']} bpm ({f['count']} easy runs)"
        if f else "not enough easy runs for a reference pace"
    )
    if p.get("vo2max") is not None:
        parts.append(f"estimated VO2max {p['vo2max']}")
    return "; ".join(parts)


def _evolution_summary(d: dict) -> str:
    """Differences today vs 12 months ago, in plain words."""
    def signed(v, unit):
        return f"{'+' if v > 0 else ''}{v} {unit}"
    out = []
    if "km_per_week" in d:
        out.append(f"volume {signed(d['km_per_week'], 'km per week')}")
    if "easy_pace_s_km" in d:
        v = d["easy_pace_s_km"]
        pace = f"{abs(v)} s/km {'faster' if v < 0 else 'slower'}" if v else "same pace"
        out.append(f"easy runs {pace}, HR {signed(d['easy_hr_bpm'], 'bpm')}")
    if "vo2max" in d:
        out.append(f"VO2max {signed(d['vo2max'], '')}".rstrip())
    text = "Today compared with 12 months ago: " + ", ".join(out) + "."
    if d.get("easy_run_reading"):
        text += f" Reading: {d['easy_run_reading']}."
    return text
