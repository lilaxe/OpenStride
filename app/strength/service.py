"""Strength suggestions from the muscles selected on the body chart, the available
equipment and the level: ranked exercises, generated workout and relevant template workouts."""

from app.strength import french_search, vertical
from app.strength.library import (
    EQUIPMENT,
    EXERCISES,
    LEVELS,
    MUSCLE_ZONE,
    MUSCLES,
    PLYOMETRICS,
    SESSIONS,
    ZONES,
)

_BY_ID = {e["id"]: e for e in EXERCISES}

# Generated workout: number of exercises per muscle according to the number of chosen muscles,
# capped to stay within a 20-40 min workout.
GENERATED_MAX_EXERCISES = 8


def _available(ex: dict, equipment: set[str], level: str) -> bool:
    """Exercise feasible with the available equipment and at the chosen level."""
    has_gear = any(g == "none" or g in equipment for g in ex["equipment"])
    return has_gear and LEVELS.index(ex["level"]) <= LEVELS.index(level)


def _score(ex: dict, muscles: set[str]) -> int:
    """2 points per targeted primary muscle, 1 per secondary muscle."""
    return 2 * len(muscles & set(ex["primary"])) + len(muscles & set(ex["secondary"]))


def zone_of(ex: dict) -> str:
    """Zone of an exercise (icon): plyometrics, otherwise that of the majority of its primary muscles."""
    if ex["id"] in PLYOMETRICS:
        return "plyo"
    zones = [MUSCLE_ZONE[m] for m in ex["primary"]]
    # on a tie, the first listed primary muscle (the most used) decides
    return max(dict.fromkeys(zones), key=lambda z: (zones.count(z), -zones.index(z)), default="full")


def _exercise_view(ex: dict, dose: str | None = None) -> dict:
    """Exercise in the interface format (labels of muscles and equipment, zone)."""
    zone = zone_of(ex)
    return {
        **ex,
        "zone": zone,
        "zone_label": ZONES[zone],
        "dose": dose or ex["dose"],
        "equiv_m": vertical.dose_equiv_m(ex["id"], dose or ex["dose"]),
        "primary_labels": [MUSCLES[m][0] for m in ex["primary"]],
        "secondary_labels": [MUSCLES[m][0] for m in ex["secondary"]],
        "equipment_labels": [EQUIPMENT[g] for g in ex["equipment"]],
    }


def _generated_session(muscles: list[str], candidates: list[dict], gear: set[str]) -> dict | None:
    """1 exercise per muscle (2 if 1 to 3 muscles chosen), favouring those that
    cover several; never the same exercise twice. `candidates` is already sorted
    by score: the sort by level below is stable and keeps it at equal level."""
    per_muscle = 2 if len(muscles) <= 3 else 1
    # strength before jumps; then the most demanding accessible exercise (the chosen level is
    # a ceiling); then the one using the declared equipment rather than body weight
    candidates = sorted(
        candidates,
        key=lambda e: (
            e["id"] in PLYOMETRICS,
            -LEVELS.index(e["level"]),
            not any(g in gear for g in e["equipment"]),
        ),
    )
    chosen: list[dict] = []
    for m in muscles:
        # counts the exercises chosen for THIS muscle, not those that touch it indirectly
        families = {e["family"] for e in chosen}
        picked = 0
        for e in candidates:
            if picked >= per_muscle:
                break
            if m in e["primary"] and e["family"] not in families:
                chosen.append(e)
                families.add(e["family"])
                picked += 1
    chosen = chosen[:GENERATED_MAX_EXERCISES]
    if not chosen:
        return None
    rounds = 3 if len(chosen) <= 5 else 2
    return {
        "name": "Custom workout",
        "format": f"Circuit: {rounds} rounds, 30 s transition between exercises, 2 min between rounds. "
                  "Warm-up: 5-10 min of easy running or mobility.",
        "exercises": [_exercise_view(e) for e in chosen],
    }


def _session_view(session: dict, muscles: set[str], equipment: set[str], level: str) -> dict:
    """Strength template workout in the interface format."""
    exercises = [_BY_ID[i] for i, _ in session["items"]]
    covered = muscles & {m for e in exercises for m in e["primary"]}
    # main equipment (first listed) of the exercises not feasible with the declared equipment
    missing = sorted({
        e["equipment"][0] for e in exercises
        if not any(x == "none" or x in equipment for x in e["equipment"])
    })
    return {
        "id": session["id"],
        "name": session["name"],
        "zone": session["zone"],
        "zone_label": ZONES[session["zone"]],
        "duration_min": session["duration_min"],
        "level": session["level"],
        "description": session["description"],
        "when": session["when"],
        "format": session["format"],
        "covered": [MUSCLES[m][0] for m in sorted(covered)],
        "coverage": len(covered),
        "level_ok": LEVELS.index(session["level"]) <= LEVELS.index(level),
        "missing_keys": missing,
        "missing_gear": [EQUIPMENT[g] for g in missing],
        "exercises": [_exercise_view(_BY_ID[i], dose) for i, dose in session["items"]],
        "equiv_m": sum(vertical.dose_equiv_m(i, dose) for i, dose in session["items"]),  # body weight only
    }


def exercises() -> list[dict]:
    """Every exercise of the library, zone after zone, with the French words of its search: menu of the 3D body in motion."""
    views = [{**_exercise_view(e), "french": french_search.words(e)} for e in EXERCISES]
    return sorted(views, key=lambda e: list(ZONES).index(e["zone"]))


def suggest(muscles: list[str], equipment: list[str], level: str) -> dict:
    """Exercises, generated workout and template workouts for the given muscles, equipment and level."""
    muscles = [m for m in muscles if m in MUSCLES]
    selected = set(muscles)
    gear = {g for g in equipment if g in EQUIPMENT}
    level = level if level in LEVELS else LEVELS[-1]

    candidates = sorted(
        (e for e in EXERCISES if _available(e, gear, level) and _score(e, selected)),
        key=lambda e: (-_score(e, selected), LEVELS.index(e["level"])),
    )
    sessions = [_session_view(s, selected, gear, level) for s in SESSIONS]
    if selected:
        sessions = sorted((s for s in sessions if s["coverage"]),
                          key=lambda s: (-s["coverage"], not s["level_ok"], bool(s["missing_gear"])))

    return {
        "selected": [{"key": m, "label": MUSCLES[m][0]} for m in muscles],
        "exercises": [_exercise_view(e) for e in candidates],
        "generated": _generated_session(muscles, candidates, gear) if selected else None,
        "sessions": sessions,
    }


def catalog() -> dict:
    """Muscles of the body chart, equipment and levels offered in the Strength tab."""
    return {
        "muscles": [{"key": k, "label": label, "view": view} for k, (label, view) in MUSCLES.items()],
        "equipment": [{"key": k, "label": label} for k, label in EQUIPMENT.items()],
        "levels": LEVELS,
        "exercise_count": len(EXERCISES),
        "climbing": vertical.converter(),
        "counts": {m: sum(m in e["primary"] for e in EXERCISES) for m in MUSCLES},
    }
