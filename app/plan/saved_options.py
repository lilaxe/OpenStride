"""Generation options of the upcoming weeks of a saved plan (Plan tab, "Update" panel): quality workouts, weekly cap, runs
per week, target time, strength. What they are, what an update changes, and how its version says it."""

from datetime import date, timedelta

from app.fitness.copying import fast_copy
from app.plan.goal_profile import MAINTENANCE, PROFILES
from app.plan.placement import STRENGTH_PER_WEEK
from app.plan.week_layout import parse_days


# --- Generation options and tuning: the upcoming weeks regenerated -------------------------------
# Three kinds of update (Plan tab, "Update" panel): from the completed runs (preview_update / apply_update
# with the stored settings), with other generation options (quality workouts, weekly cap, runs per week),
# with the current tuning. Past weeks and the days already passed of the current week never change.
QUALITY_LABELS = {-2: "0", -1: "1", 0: "2", 1: "3"}


def current_monday(today: date) -> str:
    return (today - timedelta(days=today.weekday())).isoformat()


def _runs_now(params: dict, plan: dict, monday: str) -> int:
    """Runs per week of the week of `monday` (last change from that week or before, else the plan's)."""
    changes = [c for c in params.get("runs_changes") or [] if c["from"] <= monday]
    return int(changes[-1]["runs"] if changes else params.get("runs_per_week") or plan.get("runs_per_week") or 4)


def options_state(params: dict, plan: dict, today: date) -> dict:
    """Generation options of the upcoming weeks, as the Update panel shows them."""
    profile = PROFILES.get(plan.get("goal"), MAINTENANCE)  # plan without a race: maintenance rules
    return {"quality_delta": int(params.get("quality_delta") or 0), "max_week_km": params.get("max_week_km"),
            "runs": _runs_now(params, plan, current_monday(today)), "max_runs": profile.max_runs,
            "other_races": params.get("other_races") is not False, "strength": params.get("strength") is not False,
            "target_s": params.get("target_s"),
            "strength_per_week": int(params.get("strength_per_week") or STRENGTH_PER_WEEK),
            # trail: always a long run; maintenance on Auto: when the volume leaves room for it
            "long_run": params.get("long_run") is not False}


def _put(params: dict, key: str, value) -> None:
    """Setting stored, or removed when it is back to nothing."""
    if value:
        params[key] = value
    else:
        params.pop(key, None)


def _with_cap(p: dict, plan: dict, cap: float | None, today: date) -> None:
    """Weekly cap; volume of a maintenance plan: it climbs to the new one from the week in progress."""
    if plan.get("maintenance") and (cap or None) != p.get("max_week_km"):
        weeks = [w for w in plan["weeks"] if w["monday"] <= current_monday(today)] or plan["weeks"][:1]
        load = next((w for w in reversed(weeks) if not w["recovery_week"]), weeks[-1])
        p["maintenance_from"] = {**(p.get("maintenance_from") or {}), "week": weeks[-1]["index"] - 1, "km": load["target_km"]}
    _put(p, "max_week_km", float(cap) if cap else None)


def with_runs(changes: list[dict], params: dict, plan: dict, monday: str, runs: int) -> list[dict]:
    """Changes of the runs per week with `runs` from `monday` on: later ones replaced, none kept that changes nothing."""
    kept = [c for c in changes if c["from"] < monday]
    before = kept[-1]["runs"] if kept else params.get("runs_per_week") or plan.get("runs_per_week")
    return kept + ([{"from": monday, "runs": int(runs)}] if int(runs) != before else [])


def _with_strength(p: dict, per_week: int) -> None:
    n = p["strength_per_week"] = int(per_week)
    if p.get("strength_days"):  # fewer sessions than chosen days: the first ones are kept
        p["strength_days"] = ",".join(str(d) for d in parse_days(p["strength_days"])[:n])


def with_options(params: dict, plan: dict, options: dict, today: date) -> dict:
    """Copy of the settings with the generation options of `options` (missing key: unchanged; runs per
    week: from the current week, later changes replaced)."""
    p = fast_copy(params)
    for key in ("other_races", "strength"):  # races of the preparation period placed, strength of the upcoming weeks
        if key in options:
            p[key] = bool(options[key])
    if options.get("strength_per_week"):
        _with_strength(p, options["strength_per_week"])
    if "quality_delta" in options:
        _put(p, "quality_delta", max(-2, min(1, int(options["quality_delta"] or 0))))
    if "target_s" in options:  # 0: none (that of the race in Calendar, if it has one)
        _put(p, "target_s", int(options["target_s"] or 0))
    if options.get("long_run"):
        p.pop("long_run", None)  # back to the usual rule
    elif "long_run" in options:
        p["long_run"] = False
    if "max_week_km" in options:
        _with_cap(p, plan, options["max_week_km"], today)
    if options.get("runs"):
        _put(p, "runs_changes", with_runs(p.get("runs_changes") or [], p, plan, current_monday(today), options["runs"]))
    return p


def options_label(before: dict, after: dict) -> str:
    """What changed among the generation options, for the version summary."""
    clock = lambda s: str(timedelta(seconds=s)) if s else "none"  # noqa: E731
    parts = []
    if before["quality_delta"] != after["quality_delta"]:
        parts.append(f"quality workouts {QUALITY_LABELS[before['quality_delta']]} → {QUALITY_LABELS[after['quality_delta']]}")
    if before["max_week_km"] != after["max_week_km"]:
        fmt = lambda v: f"{v:g} km" if v else "none"  # noqa: E731
        parts.append(f"weekly cap {fmt(before['max_week_km'])} → {fmt(after['max_week_km'])}")
    if before["target_s"] != after["target_s"]:
        parts.append(f"target time {clock(before['target_s'])} → {clock(after['target_s'])}")
    if before["runs"] != after["runs"]:
        parts.append(f"runs per week {before['runs']} → {after['runs']}")
    if before["other_races"] != after["other_races"]:
        parts.append("other races " + ("taken into account" if after["other_races"] else "ignored"))
    if before["long_run"] != after["long_run"]:
        parts.append("long run " + ("on" if after["long_run"] else "off"))
    if before["strength"] != after["strength"]:
        parts.append("strength " + ("on" if after["strength"] else "off"))
    if after["strength"] and before["strength_per_week"] != after["strength_per_week"]:
        parts.append(f"strength {before['strength_per_week']} → {after['strength_per_week']} a week")
    return f"Generation options ({', '.join(parts)})" if parts else "Generation options"
