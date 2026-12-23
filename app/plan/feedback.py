"""Perceived effort of workouts (RPE) and plan intensity slider.

Session RPE (Foster 2001, modified Borg CR-10 scale): perceived effort from 1 (very easy) to
10 (maximal), recorded after the workout. Perceived load = RPE × minutes. It is compared with the
"expected" load for the type of workout planned that day (easy run ~3, long run ~4, quality ~7,
test race ~9): a ratio clearly above 1 says that the workouts cost more than planned
(fatigue, plan too ambitious), clearly below that there is some margin.

Monday suggestion (past week, the one before to confirm an increase):
- pain reported -> -2 (and cautious week);
- ratio >= 1.35 -> -2; >= 1.15 -> -1;
- less than 60 % of planned workouts completed -> -1;
- average recovery of the week (HRV, sleep, resting HR) < 45 -> -1;
- otherwise, ratio <= 0.85 with >= 90 % of workouts completed two weeks in a row -> +1;
- otherwise, negative slider and ratio <= 1.05 -> back one notch towards 0.
Decreases add up (bounded at -2), the increase is one notch. The slider remains a choice of
the user: the suggestion only applies if they accept it (see app.plan.generator.ADJUST_EFFECTS).

Provisional suggestion: without a usable past week (plan starting, fewer than 2 workouts
rated), the current week serves as the basis from 2 rated workouts. The decreases of the past week
(pain, missed workouts, low recovery) remain the priority; then the same decreases on the
current week. A single (incomplete) easy week only raises up to +1
(PROVISIONAL_MAX_LEVEL), flagged as "to confirm at the end of the week".
"""

from datetime import date, timedelta

RPE_RANGE = (1, 10)
EXPECTED_RPE = {"E": 3, "V": 3, "L": 4, "Q": 7, "T": 9}
EXPECTED_RPE_LONG_PACE = 5  # long run with marathon / race pace
EXPECTED_RPE_REST = 3  # run done on a day without a planned workout
LONG_DEMANDING = {"threshold_blocks", "race_blocks", "fast_finish"}  # long run with demanding blocks
# easy run according to its function (app.plan.easy_runs): top of the announced RPE range (1-2 / 3-4)
EXPECTED_RPE_EASY_ROLE = {"recovery": 2, "assimilation": 2, "development": 4, "strides": 2}
RATIO_HARD, RATIO_VERY_HARD, RATIO_EASY, RATIO_BACK = 1.15, 1.35, 0.85, 1.05
MIN_COMPLETION, EASY_COMPLETION = 0.6, 0.9
READINESS_LOW = 45
PROVISIONAL_MAX_LEVEL = 1  # increase on the current week alone: never up to +2 (Ambitious)
MIN_RATED = 2  # below this, no verdict on perceived effort


def expected_rpe(day: dict) -> int:
    """Expected RPE for the running workout planned that day."""
    for s in day.get("sessions", []):
        kind = s.get("kind")
        if kind == "L" and (s.get("mp_km") or s.get("rp_km")
                            or (s.get("long_spec") or {}).get("variant") in LONG_DEMANDING):
            return EXPECTED_RPE_LONG_PACE
        if kind == "E" and s.get("role") in EXPECTED_RPE_EASY_ROLE:
            return EXPECTED_RPE_EASY_ROLE[s["role"]]
        if kind in ("Q", "L", "T", "E"):
            return EXPECTED_RPE[kind]
    return EXPECTED_RPE_REST


def _planned_run(day: dict) -> bool:
    return any(s.get("kind") in ("E", "Q", "L", "T") for s in day.get("sessions", []))


def week_stats(week: dict, readiness: dict[str, int], today: date) -> dict:
    """Perceived effort of a plan week (past days and same day): average RPE, perceived vs expected
    load, completed workouts, pain, average recovery."""
    actual = expected = 0.0
    rpes, expected_rpes, planned, done_planned, pain, scores = [], [], 0, 0, False, []
    for day in week["days"]:
        if day["date"] > today.isoformat():
            continue
        runs = [r for r in day.get("done", []) if r.get("sport") == "run"]
        if _planned_run(day) and day["date"] < today.isoformat():
            planned += 1
            done_planned += 1 if runs else 0
        exp = expected_rpe(day)
        for r in runs:
            pain = pain or bool(r.get("pain"))
            if r.get("rpe"):
                minutes = (r.get("moving_time_s") or 0) / 60
                actual += r["rpe"] * minutes
                expected += exp * minutes
                rpes.append(r["rpe"])
                expected_rpes.append(exp)
        if day["date"] in readiness:
            scores.append(readiness[day["date"]])
    return {
        "monday": week["monday"],
        "rated": len(rpes),
        "rpe_avg": round(sum(rpes) / len(rpes), 1) if rpes else None,
        # average expected RPE for the rated workouts (same sample as rpe_avg)
        "rpe_expected": round(sum(expected_rpes) / len(expected_rpes), 1) if expected_rpes else None,
        "load": round(actual),
        "load_expected": round(expected),
        "ratio": round(actual / expected, 2) if expected and len(rpes) >= MIN_RATED else None,
        "planned": planned,
        "done": done_planned,
        "completion": round(done_planned / planned, 2) if planned else None,
        "pain": pain,
        "readiness": round(sum(scores) / len(scores)) if scores else None,
    }


def _fr(x: float) -> str:
    """Short number: 1.0 -> "1", 2.5 -> "2.5"."""
    return f"{x:g}"


def _rpe_gap(w: dict) -> str:
    """"RPE 2 vs ~3" (average RPE vs expected), or empty string without a rated workout."""
    if w["rpe_avg"] is None or w["rpe_expected"] is None:
        return ""
    return f"RPE {_fr(w['rpe_avg'])} vs ~{_fr(w['rpe_expected'])}"


def _with_gap(text: str, w: dict) -> str:
    gap = _rpe_gap(w)
    return f"{text} ({gap})" if gap else text


def _downs(w: dict) -> tuple[int, list[str]]:
    """Decreases suggested by a week: pain, workouts too hard, missed workouts,
    low recovery. Return (notches to remove, reasons)."""
    down, reasons = 0, []
    ratio = w["ratio"]
    if w["pain"]:
        down, reasons = -2, ["pain reported"]
    if ratio is not None and ratio >= RATIO_VERY_HARD:
        down = min(down - 2, -2) if down else -2
        reasons.append(_with_gap("much harder than planned", w))
    elif ratio is not None and ratio >= RATIO_HARD:
        down -= 1
        reasons.append(_with_gap("harder than planned", w))
    if w["completion"] is not None and w["planned"] >= 2 and w["completion"] < MIN_COMPLETION:
        down -= 1
        reasons.append(f"{w['done']}/{w['planned']} workouts done")
    if w["readiness"] is not None and w["readiness"] < READINESS_LOW:
        down -= 1
        reasons.append(f"low recovery ({w['readiness']}/100)")
    return down, reasons


def _lowered(level: int, down: int) -> int:
    return max(-2, min(level, level + max(down, -2)))


def _easy(w: dict | None, in_progress: bool = False) -> bool:
    """Week clearly easier than planned, workouts completed, without pain. Current week:
    no planned workout passed yet (completion None) does not block."""
    if not w or w["ratio"] is None or w["ratio"] > RATIO_EASY or w["pain"]:
        return False
    if w["completion"] is None:
        return in_progress
    return w["completion"] >= EASY_COMPLETION


def _provisional(current: dict, level: int) -> dict:
    """Suggestion from the current week (no usable past week)."""
    base = {"provisional": True}
    down, reasons = _downs(current)
    if down:
        new = _lowered(level, down)
        return {**base, "level": new, "delta": new - level, "reasons": reasons}
    if _easy(current, in_progress=True):
        new = max(level, min(PROVISIONAL_MAX_LEVEL, level + 1))
        text = ("easier than planned, to confirm by Sunday" if new != level
                else "easier than planned: a full easy week is needed to go up")
        return {**base, "level": new, "delta": new - level, "reasons": [_with_gap(text, current)]}
    if level < 0 and current["ratio"] <= RATIO_BACK:
        return {**base, "level": level + 1, "delta": 1, "reasons": [_with_gap(
            "well absorbed: one notch back towards normal", current)]}
    return {**base, "level": level, "delta": 0,
            "reasons": [_with_gap("in line with the plan", current)]}


def suggestion(last: dict | None, before: dict | None, level: int, current: dict | None = None) -> dict:
    """Suggested slider after week `last` (and `before` to confirm an increase). Without
    a usable past week, provisional suggestion from the current week `current`."""
    if (not last or last["rated"] < MIN_RATED) and current and current["ratio"] is not None:
        # past week with few ratings: its signals without RPE (pain, missed workouts, recovery)
        # still count, before any perceived effort of the current week
        down, reasons = _downs(last) if last else (0, [])
        if down:
            new = _lowered(level, down)
            return {"level": new, "delta": new - level, "reasons": reasons}
        return _provisional(current, level)
    if not last:
        return {"level": level, "delta": 0, "reasons": [
            "no finished week yet: rate 2 workouts for a first suggestion"]}
    down, reasons = _downs(last)
    if down:
        new = _lowered(level, down)
        return {"level": new, "delta": new - level, "reasons": reasons}
    ratio = last["ratio"]
    if _easy(last) and _easy(before):
        new = min(2, level + 1)
        return {"level": new, "delta": new - level, "reasons": [_with_gap(
            "two easier weeks, all workouts done", last)]}
    if level < 0 and (ratio is None or ratio <= RATIO_BACK) and (last["completion"] or 0) >= EASY_COMPLETION:
        return {"level": level + 1, "delta": 1, "reasons": ["well absorbed: one notch back towards normal"]}
    if _easy(last):
        return {"level": level, "delta": 0, "reasons": [_with_gap(
            "easier than planned: one more such week to go up", last)]}
    if last["rated"] < MIN_RATED:
        return {"level": level, "delta": 0,
                "reasons": ["rate your workouts (RPE 1-10) to adjust the plan"]}
    return {"level": level, "delta": 0, "reasons": [_with_gap("in line with the plan", last)]}


TYPICAL_EXPECTED_RPE = 4.0  # average of a usual week, before any workout is rated


def rpe_ranges(last: dict | None, current: dict | None) -> dict:
    """Average RPE of a week that moves the slider, for the expected RPE of the week the suggestion reads (past week,
    else the current one, else a usual week). Approximate: the suggestion weighs each workout by its duration."""
    week = next((w for w in (last, current) if w and w["rated"] >= MIN_RATED and w["rpe_expected"]), None)
    expected = week["rpe_expected"] if week else TYPICAL_EXPECTED_RPE
    return {"expected": expected, "typical": week is None, "very_hard": round(expected * RATIO_VERY_HARD, 1),
            "hard": round(expected * RATIO_HARD, 1), "easy": round(expected * RATIO_EASY, 1),
            "min_completion_pct": round(MIN_COMPLETION * 100), "easy_completion_pct": round(EASY_COMPLETION * 100),
            "readiness_low": READINESS_LOW}


def review(plan: dict, readiness_history: list[dict], level: int, today: date) -> dict:
    """Perceived effort summary: current week, past week, slider suggestion."""
    readiness = {h["date"]: h["score"] for h in readiness_history if h.get("score") is not None}
    monday = (today - timedelta(days=today.weekday())).isoformat()
    weeks = {w["monday"]: w for w in plan["weeks"]}
    prev = (date.fromisoformat(monday) - timedelta(weeks=1)).isoformat()
    prev2 = (date.fromisoformat(monday) - timedelta(weeks=2)).isoformat()
    stats = {k: week_stats(weeks[k], readiness, today) for k in (monday, prev, prev2) if k in weeks}
    return {
        "level": level,
        "current": stats.get(monday),
        "last": stats.get(prev),
        "suggestion": suggestion(stats.get(prev), stats.get(prev2), level, stats.get(monday)),
        "ranges": rpe_ranges(stats.get(prev), stats.get(monday)),
    }
