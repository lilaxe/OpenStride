"""Tuning tab: description of the registry (app.plan.tuning) with defaults and current values, validation of
the overrides, and the snapshot of the values a plan is computed with (compared with the current ones).

Imports the modules that provide the defaults, so every parameter has one here."""

import json
import math

from app.plan import maintenance as mt
from app.plan import dosing, generator, long_runs, needs, road_goals, volume  # noqa: F401  (they provide the defaults)
from app.plan.periodization import default_quality, quality_table
from app.plan.tuning import (BY_KEY, MAINTENANCE_KEYS, MATRIX_GOALS, MATRIX_KEY, PACES_KEY, PARAMS, PHASES, QUALITY_CATEGORIES, TYPES_KEY, ZONES_KEY, Param,
                             default, fixed_paces, get, maintenance_types, pace_zone)
from app.fitness.vdot import fmt_pace_s
from app.workouts.intensities import INTENSITIES

ZONE_LIMITS = (0.4, 1.3)  # allowed range of a bound (fraction of MAS)
PACE_LIMITS_S = (120, 720)  # 2:00 to 12:00 /km
ZONE_MARGIN = 0.05  # advised range: the default bound +/- this
ZONES_INFO = {
    "key": ZONES_KEY, "label": "Pace zones (% of MAS)",
    "definition": "Range of each intensity, in % of MAS or in min/km: two ways to set the same range.",
    "tips": ["Used for the paces of the workouts",
             "A % follows your MAS; a pace you enter stays fixed",
             "Race paces from a target time follow the target, unless you fix the pace here",
             "The load of a workout follows the %, not a fixed pace"],
    "source": "Daniels, Pfitzinger (zones as % of MAS) [inference]",
}
MATRIX = {
    "key": MATRIX_KEY, "label": "Quality workouts",
    "definition": "Categories of the 1st (Q1) and 2nd (Q2) quality workout, per phase.",
    "tips": ["Q2 empty: one quality workout a week",
             "Single-quality weeks: Q1 only (unless \"alternate with Q2\" is on)",
             "3rd quality workout: drawn from Q1 and Q2",
             "No workout at your level: fartlek or mixed instead; none for your terrain: threshold",
             "Marathon: race-pace workouts of the taper stay",
             "Fitness maintenance (no race): workout types used in turn, a steady one then a fast one"],
    "source": "Daniels, Pfitzinger, McMillan, French plans (Help > Plan > Week training needs) [inference]",
}


def _number(param: Param, raw, label: str, errors: list[str]) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        errors.append(f"{label}: a number is expected")
        return None
    if param.kind == "int" and raw != int(raw):
        errors.append(f"{label}: a whole number is expected")
        return None
    if not param.lo <= raw <= param.hi:
        errors.append(f"{label}: {raw:g} is outside {param.lo:g} to {param.hi:g}")
        return None
    return int(raw) if param.kind == "int" else float(raw)


def clean(overrides: dict | None) -> tuple[dict, list[str]]:
    """Validated overrides without the values equal to the default, and the list of errors (the values
    in error are dropped). A value for a goal that has none is an error."""
    out: dict = {}
    errors: list[str] = []
    for key, raw in (overrides or {}).items():
        if key == MATRIX_KEY:
            if cells := _clean_matrix(raw, errors):
                out[key] = cells
            continue
        if key == ZONES_KEY:
            if zones := _clean_zones(raw, errors):
                out[key] = zones
            continue
        if key == PACES_KEY:
            if paces := _clean_paces(raw, errors):
                out[key] = paces
            continue
        if key == TYPES_KEY:
            if types := _clean_types(raw, errors):
                out[key] = types
            continue
        param = BY_KEY.get(key)
        if param is None:
            errors.append(f"{key}: unknown parameter")
            continue
        if param.goals:
            if not isinstance(raw, dict):
                errors.append(f"{param.label}: one value per goal is expected ({', '.join(param.goals)})")
                continue
            values = {}
            for goal, value in raw.items():
                if goal not in param.goals:
                    errors.append(f"{param.label}: no value for goal {goal}")
                    continue
                number = _number(param, value, f"{param.label} ({goal})", errors)
                if number is not None and number != default(param.key, goal):
                    values[goal] = number
            if values:
                out[key] = values
        else:
            number = _number(param, raw, param.label, errors)
            if number is not None and number != default(param.key):
                out[key] = number
    _check_specific_block(out, errors)
    return out, errors


def _check_specific_block(out: dict, errors: list[str]) -> None:
    """The shortest specific block of a race cannot exceed its longest one."""
    for goal in BY_KEY["specific_weeks_min"].goals:
        shortest, longest = ((out.get(k) or {}).get(goal, default(k, goal)) for k in ("specific_weeks_min", "specific_weeks_max"))
        if shortest > longest:
            errors.append(f"Specific block ({goal}): the shortest ({shortest:g} weeks) is above the longest ({longest:g} weeks)")


def outside_advised(overrides: dict | None) -> list[str]:
    """Labels of the overridden values outside the advised range."""
    out = []
    for key, raw in (overrides or {}).items():
        param = BY_KEY.get(key)
        if param is None:  # the table of categories, zones and fixed paces have no advised range of their own
            continue
        for goal, value in (raw.items() if isinstance(raw, dict) else [(None, raw)]):
            if not param.advised[0] <= value <= param.advised[1]:
                out.append(f"{param.label} ({goal})" if goal else param.label)
    return out


def describe(overrides: dict | None) -> list[dict]:
    """The registry with the default and the current value of each parameter (for the Tuning tab)."""
    rows = []
    for p in PARAMS:
        raw = (overrides or {}).get(p.key)
        if p.goals:
            defaults = {g: default(p.key, g) for g in p.goals}
            values = {g: (raw or {}).get(g, defaults[g]) for g in p.goals}
        else:
            defaults, values = default(p.key), raw if raw is not None else default(p.key)
        rows.append({"key": p.key, "maintenance": p.key in MAINTENANCE_KEYS, "group": p.group, "label": p.label, "kind": p.kind, "unit": p.unit,
                     "min": p.lo, "max": p.hi, "advised": list(p.advised), "definition": p.definition,
                     "higher": p.higher, "lower": p.lower, "source": p.source, "applies": list(p.goals or p.applies), "goals": list(p.goals),
                     "default": defaults, "value": values, "modified": raw is not None})
    return rows


def _clean_matrix(raw, errors: list[str]) -> dict:
    out: dict = {}
    if not isinstance(raw, dict):
        errors.append(f"{MATRIX['label']}: one table per goal is expected")
        return out
    for goal, phases in raw.items():
        if goal not in MATRIX_GOALS or not isinstance(phases, dict):
            errors.append(f"{MATRIX['label']}: unknown goal {goal}")
            continue
        for phase, cell in phases.items():
            label = f"{MATRIX['label']} ({goal}, {phase})"
            ok = (phase in PHASES and isinstance(cell, (list, tuple)) and len(cell) == 2
                  and all(isinstance(c, (list, tuple)) and all(x in QUALITY_CATEGORIES for x in c) for c in cell))
            if not ok:
                errors.append(f"{label}: two lists of categories among {', '.join(QUALITY_CATEGORIES)} are expected")
            elif not cell[0]:
                errors.append(f"{label}: the 1st quality workout needs a category")
            else:
                cell = [[c for c in QUALITY_CATEGORIES if c in cell[0]], [c for c in QUALITY_CATEGORIES if c in cell[1]]]
                if cell != [list(sorted(x, key=QUALITY_CATEGORIES.index)) for x in default_quality(goal, phase)]:
                    out.setdefault(goal, {})[phase] = cell
    return out


def _clean_types(raw, errors: list[str]) -> list[str] | None:
    """Maintenance workout types in the order of the registry; None for the default ones."""
    if not isinstance(raw, (list, tuple)) or not raw or any(t not in mt.TYPES for t in raw):
        errors.append(f"Maintenance workout types: at least one of {', '.join(mt.TYPES)} is expected")
        return None
    types = mt.clean_types(raw)
    return types if types != list(mt.DEFAULT_TYPES) else None


def describe_types(overrides: dict | None) -> dict:
    """Quality workout types of a maintenance plan with the default and the current choice (for the Tuning tab)."""
    chosen = (overrides or {}).get(TYPES_KEY)
    return {"key": TYPES_KEY, "types": [{"key": k, "label": t[0], "hint": t[4]} for k, t in mt.TYPES.items()],
            "default": list(mt.DEFAULT_TYPES), "value": mt.clean_types(chosen), "modified": bool(chosen)}


def describe_matrix(overrides: dict | None) -> dict:
    """The table of the categories per phase with the default and the current cells (for the Tuning tab)."""
    chosen = (overrides or {}).get(MATRIX_KEY) or {}
    default = {g: {p: list(default_quality(g, p)) for p in PHASES} for g in MATRIX_GOALS}
    value = {g: {p: list(chosen.get(g, {}).get(p, default[g][p])) for p in PHASES} for g in MATRIX_GOALS}
    return {**MATRIX, "goals": list(MATRIX_GOALS), "phases": list(PHASES), "categories": list(QUALITY_CATEGORIES),
            "default": default, "value": value, "modified": bool(chosen)}


def default_zone(key: str) -> tuple[float, float]:
    """(lower value, upper value) of an intensity, in fraction of MAS."""
    return tuple(INTENSITIES[key][2])


def zone_keys() -> list[str]:
    """Intensities whose pace is a range of % of MAS."""
    return [k for k, (_, family, _) in INTENSITIES.items() if family == "mas_range"]


def _clean_zones(raw, errors: list[str]) -> dict:
    out: dict = {}
    if not isinstance(raw, dict):
        errors.append(f"{ZONES_INFO['label']}: one range per intensity is expected")
        return out
    keys = zone_keys()
    for key, zone in raw.items():
        label = f"{ZONES_INFO['label']} ({key})"
        if key not in keys:
            errors.append(f"{label}: unknown intensity")
        elif not (isinstance(zone, (list, tuple)) and len(zone) == 2
                  and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in zone)):
            errors.append(f"{label}: two numbers (lower value, upper value) are expected")
        elif not all(ZONE_LIMITS[0] <= v <= ZONE_LIMITS[1] for v in zone):
            errors.append(f"{label}: bounds must be between {ZONE_LIMITS[0]:g} and {ZONE_LIMITS[1]:g} (fraction of MAS)")
        elif zone[0] >= zone[1]:
            errors.append(f"{label}: the lower value must be below the upper value")
        elif tuple(round(v, 4) for v in zone) != tuple(round(v, 4) for v in default_zone(key)):
            out[key] = [round(float(zone[0]), 4), round(float(zone[1]), 4)]
    return out


def _clean_paces(raw, errors: list[str]) -> dict:
    out: dict = {}
    label = "Pace zones (min/km)"
    if not isinstance(raw, dict):
        errors.append(f"{label}: one pace range per intensity is expected")
        return out
    keys = zone_keys()
    for key, pace in raw.items():
        if key not in keys:
            errors.append(f"{label} ({key}): unknown intensity")
        elif not (isinstance(pace, (list, tuple)) and len(pace) == 2
                  and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in pace)):
            errors.append(f"{label} ({key}): two paces (fast, slow) in s/km are expected")
        elif not all(PACE_LIMITS_S[0] <= v <= PACE_LIMITS_S[1] for v in pace):
            errors.append(f"{label} ({key}): paces must be between 2:00 and 12:00 per km")
        elif pace[0] >= pace[1]:
            errors.append(f"{label} ({key}): the fast pace must be below the slow pace")
        else:
            out[key] = [round(float(pace[0])), round(float(pace[1]))]
    return out


def describe_zones(overrides: dict | None, mas: float | None = None) -> dict:
    """The pace zones with the default and the current range (for the Tuning tab). `mas` (km/h): the MAS
    in use, which links the two forms of a zone: a fixed pace is shown with the % of MAS it equals at this
    MAS, and the paces of a % range are computed from it."""
    chosen = (overrides or {}).get(ZONES_KEY) or {}
    fixed = (overrides or {}).get(PACES_KEY) or {}
    rows = []
    for key in zone_keys():
        default = list(default_zone(key))
        value = list(chosen.get(key, default))
        pace = list(fixed[key]) if key in fixed else None
        if pace and mas:  # the % of MAS equal to the fixed pace at the MAS in use
            value = [round(3600 / (mas * pace[1]), 4), round(3600 / (mas * pace[0]), 4)]
        rows.append({"key": key, "label": INTENSITIES[key][0], "default": default, "value": value, "pace": pace,
                     "advised": [round(default[0] - ZONE_MARGIN, 4), round(default[1] + ZONE_MARGIN, 4)]})
    return {**ZONES_INFO, "limits": list(ZONE_LIMITS), "pace_limits": list(PACE_LIMITS_S), "mas": mas, "zones": rows,
            "modified": bool(chosen or fixed)}


def snapshot(goal: str | None, maintenance: bool = False) -> dict:
    """Effective values (override or default) the plan being computed uses for its goal: every parameter
    that applies to the goal, its table of categories (maintenance: its workout types) and the pace zones. Stored with a saved plan, it is
    compared with the current one (snapshot_changes): a later change of the Tuning tab, or of a default in
    the code, is detected."""
    out: dict = {"params": {}}
    for p in PARAMS:
        if (p.key not in MAINTENANCE_KEYS if maintenance else goal not in (p.goals or p.applies or (goal,))):
            continue
        out["params"][p.key] = get(p.key, goal)
    if maintenance:
        out["types"] = mt.clean_types(maintenance_types())
    elif goal in MATRIX_GOALS:
        out["matrix"] = {ph: [list(c) for c in quality_table(goal, ph)] for ph in PHASES}
    out["zones"] = {k: list(pace_zone(k, default_zone(k))) for k in zone_keys()}
    out["paces"] = {k: list(v) for k, v in fixed_paces().items()}
    return out


def _fmt_value(value) -> str:
    return f"{value:g}" if isinstance(value, (int, float)) else str(value)


def _changed(old: dict, new: dict, part: str) -> list[tuple]:
    """(key, value before, value now) of the entries of a part of the snapshot that both hold and that differ."""
    before = old.get(part) or {}
    return [(key, before[key], value) for key, value in (new.get(part) or {}).items()
            if before.get(key) is not None and before[key] != value]


def _params_changes(old: dict, new: dict) -> list[dict]:
    out = []
    for key, before, value in _changed(old, new, "params"):
        p = BY_KEY[key]
        unit = f" {p.unit}" if p.unit and not p.unit.startswith("0 off") else ""
        out.append({"label": p.label, "plan": f"{_fmt_value(before)}{unit}", "current": f"{_fmt_value(value)}{unit}"})
    return out


def _quality_changes(old: dict, new: dict) -> list[dict]:
    """Quality workouts by phase, maintenance types."""
    def cell(c) -> str:
        return f"Q1 {', '.join(c[0]) or 'none'} / Q2 {', '.join(c[1]) or 'none'}"

    def types(keys) -> str:
        return ", ".join(mt.TYPES[t][0] for t in keys if t in mt.TYPES)

    labels = dict(zip(PHASES, ("Base", "Build", "Specific", "Taper"), strict=True))
    out = [{"label": f"{MATRIX['label']}, {labels[phase]}", "plan": cell(before), "current": cell(after)}
           for phase, before, after in _changed(old, new, "matrix")]
    before, after = old.get("types"), new.get("types")
    if before is not None and after is not None and before != after:
        out.append({"label": "Quality workout types", "plan": types(before), "current": types(after)})
    return out


def _pace_changes(old: dict, new: dict) -> list[dict]:
    """Pace zones, paces fixed by the runner."""
    def name(key: str) -> str:
        return INTENSITIES[key][0] if key in INTENSITIES else key

    def zone(z) -> str:
        return f"{z[0] * 100:.0f}-{z[1] * 100:.0f} % MAS"

    def pace(p) -> str:
        return f"{fmt_pace_s(p[0])}-{fmt_pace_s(p[1])} /km" if p else "% of MAS"

    out = [{"label": f"Pace zone, {name(key)}", "plan": zone(before), "current": zone(after)}
           for key, before, after in _changed(old, new, "zones") if [round(v, 4) for v in before] != [round(v, 4) for v in after]]
    if "paces" in old:
        fixed, now = old["paces"] or {}, new.get("paces") or {}
        out += [{"label": f"Fixed pace, {name(key)}", "plan": pace(fixed.get(key)), "current": pace(now.get(key))}
                for key in sorted({*fixed, *now}) if fixed.get(key) != now.get(key)]
    return out


def snapshot_changes(old: dict | None, new: dict) -> list[dict]:
    """Differences between the snapshot a plan was generated with and the current one:
    [{label, plan, current}] in readable form, those of the other preparations of a season (`others`) included."""
    old = old or {}
    out = _params_changes(old, new) + _quality_changes(old, new) + _pace_changes(old, new)
    for key, other in (new.get("others") or {}).items():
        before = (old.get("others") or {}).get(key)
        if before:  # paces are common to all
            out += [c for c in _params_changes(before, other) + _quality_changes(before, other) if c not in out]
    return out


def dumps(overrides: dict | None) -> str:
    return json.dumps(overrides or {}, sort_keys=True)
