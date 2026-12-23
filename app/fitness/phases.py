"""Phases of a done quality workout: each planned step (warm-up, every rep, recovery, cool-down) paired
with the watch laps that ran it (workout detail of the Plan tab, app.plan.session_detail).

Planned steps: the workout's export blocks (`fit` of the plan workout), repetitions unrolled, the last
recovery of a repeat skipped. Done: rep k of the plan <-> rep group k of the laps (app.fitness.laps.rep_groups);
the laps before the first rep are the warm-up, those between two reps the recovery, those after the last
rep the cool-down. A step whose laps cover less than SHORT_RATIO of its planned time is "short"; a rep
on pace but cut before REP_SHORT_RATIO of its time and distance too.
"""

from app.fitness.laps import EASY_INTENSITIES, _status, rep_groups

SHORT_RATIO = 0.5  # warm-up / recovery / cool-down: "short" below this share of the planned time
REP_SHORT_RATIO = 0.9  # rep: "short" below this share of its planned time and distance


def _cut(done: dict, planned: dict) -> bool:
    """Rep stopped early: under REP_SHORT_RATIO of both its planned duration and distance."""
    short_t = planned["duration_s"] and done["duration_s"] < REP_SHORT_RATIO * planned["duration_s"]
    short_d = not planned.get("distance_m") or done["distance_m"] < REP_SHORT_RATIO * planned["distance_m"]
    return bool(short_t and short_d)


def _mid(fast: float | None, slow: float | None) -> float | None:
    return (fast + slow) / 2 if fast and slow else None


def _planned(kind: str, label: str, blk: dict | None, seconds: float | None, metres: float | None) -> dict:
    """Planned step: duration, distance (estimated at the middle of the pace range when timed), pace range."""
    pace = _mid(blk.get("pace_fast_s"), blk.get("pace_slow_s")) if blk else None
    if seconds is None and metres and pace:
        seconds = metres / 1000 * pace
    if metres is None and seconds and pace:
        metres = seconds / pace * 1000
    out = {"type": kind, "label": label, "planned": {"duration_s": round(seconds or 0), "distance_m": round(metres) if metres else None}}
    if blk and pace and kind != "recovery":
        out["planned"].update(pace_fast_s=blk["pace_fast_s"], pace_slow_s=blk["pace_slow_s"])
    return out


def planned_steps(blocks: list[dict]) -> list[dict]:
    """Steps of the plan workout in order, repetitions unrolled; work steps numbered ("rep")."""
    steps: list[dict] = []
    rep = 0
    # a recovery set in metres is timed at the slow end of the warm-up pace
    jog = next((blk["pace_slow_s"] for blk in blocks or [] if blk.get("label") == "Warm-up" and blk.get("pace_slow_s")), None)
    for blk in blocks or []:
        label = blk.get("label") or ""
        if label in ("Warm-up", "Cool-down"):
            steps.append(_planned("warmup" if label == "Warm-up" else "cooldown", label, blk,
                                  blk.get("duration_s"), blk.get("distance_m")))
            continue
        if blk.get("intensity") in EASY_INTENSITIES:
            kind = "recovery" if blk.get("intensity") == "recovery" else "easy"
            steps.append(_planned(kind, "Recovery" if kind == "recovery" else "Easy", blk,
                                  blk.get("duration_s"), blk.get("distance_m")))
            continue
        sets, reps = max(1, int(blk.get("sets") or 1)), max(1, int(blk.get("reps") or 1))
        for s in range(sets):
            for r in range(reps):
                rep += 1
                step = _planned("work", label or "Effort", blk, blk.get("duration_s"), blk.get("distance_m"))
                step["rep"] = rep
                steps.append(step)
                if r < reps - 1 and (blk.get("recovery_s") or blk.get("recovery_m")):
                    seconds, metres = blk.get("recovery_s"), blk.get("recovery_m")
                    if not seconds and metres and jog:
                        seconds = metres / 1000 * jog
                    steps.append(_planned("recovery", "Recovery", None, seconds, metres))
            if s < sets - 1 and blk.get("set_recovery_s"):
                steps.append(_planned("recovery", "Recovery between sets", None, blk["set_recovery_s"], None))
    return steps


def _done(laps: list[dict]) -> dict | None:
    """Duration, distance, pace and mean HR (time-weighted) of a run of laps."""
    if not laps:
        return None
    duration = sum(lap["duration_s"] for lap in laps)
    distance = sum(lap.get("distance_m") or 0 for lap in laps)
    hr = [lap for lap in laps if lap.get("avg_hr")]
    hr_s = sum(lap["duration_s"] for lap in hr)
    return {"duration_s": round(duration), "distance_m": round(distance),
            "pace_s": round(duration * 1000 / distance) if distance else None,
            "avg_hr": round(sum(lap["avg_hr"] * lap["duration_s"] for lap in hr) / hr_s) if hr_s else None}


def phases(laps: list[dict], blocks: list[dict]) -> dict | None:
    """{"phases": [planned step + "done" + "status"], "segments": [lap: type, duration, pace]} or None
    (no lap, no planned rep or no rep found in the laps)."""
    steps = planned_steps(blocks)
    groups = rep_groups(laps) if laps else []
    works = [i for i, st in enumerate(steps) if st["type"] == "work"]
    if not laps or not works or not groups:
        return None
    # lap index -> phase index: reps in order, the laps around them to the steps around them
    owner: dict[int, int] = {}
    for k, w in enumerate(works):
        if k < len(groups):
            for i in groups[k]:
                owner[i] = w
    bounds = [-1] + [g[-1] for g in groups[:len(works)]]  # last lap of each rep (-1: before the first)
    starts = [g[0] for g in groups[:len(works)]] + [len(laps)]
    for k in range(len(bounds)):
        lo, hi = bounds[k] + 1, starts[k] if k < len(starts) else len(laps)
        # planned steps between work k-1 and work k (or before the first / after the last done rep)
        first = works[k - 1] + 1 if k > 0 else 0
        last = works[k] if k < len(works) and k < len(groups) else len(steps)
        between = [j for j in range(first, last) if steps[j]["type"] != "work"]
        if not between:
            continue
        if k == len(bounds) - 1:  # after the last done rep: cool-down (last step), the rest before it
            target = next((j for j in reversed(between) if steps[j]["type"] == "cooldown"), between[-1])
        else:
            target = between[0]
        for i in range(lo, hi):
            owner.setdefault(i, target)
    out = []
    for j, st in enumerate(steps):
        done = _done([lap for i, lap in enumerate(laps) if owner.get(i) == j])
        if st["type"] == "work":
            status = (_status(done["pace_s"], st["planned"]) or "ok") if done else "missed"
            if done and status == "ok" and _cut(done, st["planned"]):
                status = "short"
        elif done is None:
            status = None
        else:
            status = "ok" if done["duration_s"] >= SHORT_RATIO * st["planned"]["duration_s"] else "short"
        out.append({**st, "done": done, "status": status})
    segments = [{"type": steps[owner[i]]["type"] if i in owner else "easy", "duration_s": round(lap["duration_s"]),
                 "pace_s": round(lap["duration_s"] * 1000 / lap["distance_m"]) if lap.get("distance_m") else None}
                for i, lap in enumerate(laps)]
    return {"phases": out, "segments": segments}
