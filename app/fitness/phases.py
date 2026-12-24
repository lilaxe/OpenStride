"""Phases of a done workout with reps (quality, long run with blocks): each planned step (warm-up, every rep, recovery, cool-down) paired
with the watch laps that ran it (workout detail of the Plan tab, app.plan.session_detail).

Planned steps: the workout's export blocks (`fit` of the plan workout), repetitions unrolled, the last
recovery of a repeat skipped. Done: rep k of the plan <-> rep group k of the laps (app.fitness.laps.rep_groups);
the laps before the first rep are the warm-up, those between two reps the recovery, those after the last
rep the cool-down. A step whose laps cover less than SHORT_RATIO of its planned time is "short"; a rep
on pace but cut before REP_SHORT_RATIO of its time and distance too.
"""

from app.fitness.laps import _status, easy_intensities, lap_detection, rep_groups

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


def _rep_steps(blk: dict, rep: int, jog: float | None) -> list[dict]:
    """Work steps of a block with their recoveries, repetitions unrolled and numbered after `rep`."""
    steps: list[dict] = []
    sets, reps = max(1, int(blk.get("sets") or 1)), max(1, int(blk.get("reps") or 1))
    seconds, metres = blk.get("recovery_s"), blk.get("recovery_m")
    if not seconds and metres and jog:
        seconds = metres / 1000 * jog
    for s in range(sets):
        for r in range(reps):
            step = _planned("work", blk.get("label") or "Effort", blk, blk.get("duration_s"), blk.get("distance_m"))
            step["rep"] = rep + s * reps + r + 1
            steps.append(step)
            if r < reps - 1 and (seconds or metres):
                steps.append(_planned("recovery", "Recovery", None, seconds, metres))
        if s < sets - 1 and blk.get("set_recovery_s"):
            steps.append(_planned("recovery", "Recovery between sets", None, blk["set_recovery_s"], None))
    return steps


def planned_steps(blocks: list[dict]) -> list[dict]:
    """Steps of the plan workout in order, repetitions unrolled; work steps numbered ("rep")."""
    steps: list[dict] = []
    easy = easy_intensities(blocks)
    # a recovery set in metres is timed at the slow end of the warm-up pace (long run: of its first easy part)
    jog = next((blk["pace_slow_s"] for blk in blocks or [] if blk.get("intensity") in easy and blk.get("pace_slow_s")), None)
    for blk in blocks or []:
        kind = _easy_kind(blk, easy)
        if kind is None:
            steps += _rep_steps(blk, sum(1 for st in steps if st["type"] == "work"), jog)
        else:
            steps.append(_planned(*kind, blk, blk.get("duration_s"), blk.get("distance_m")))
    return steps


def _easy_kind(blk: dict, easy) -> tuple[str, str] | None:
    """(type, label) of a warm-up, cool-down, recovery or easy block; None for the reps."""
    label = blk.get("label") or ""
    if label in ("Warm-up", "Cool-down"):
        return ("warmup" if label == "Warm-up" else "cooldown"), label
    if blk.get("intensity") not in easy:
        return None
    return ("recovery", "Recovery") if blk.get("intensity") == "recovery" else ("easy", "Easy")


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


def _around(steps: list[dict], first: int, last: int, final: bool) -> int | None:
    """Planned step (first to last, last excluded) of the laps around the reps; after the last done rep (`final`): the
    cool-down, the rest before it."""
    between = [j for j in range(first, last) if steps[j]["type"] != "work"]
    if not between:
        return None
    if final:
        return next((j for j in reversed(between) if steps[j]["type"] == "cooldown"), between[-1])
    return between[0]


def _owners(steps: list[dict], groups: list[list[int]], works: list[int], n_laps: int) -> dict[int, int]:
    """Lap index -> step index: reps in order, the laps around them to the steps around them."""
    groups = groups[:len(works)]
    owner = {i: w for group, w in zip(groups, works, strict=False) for i in group}
    lo = 0  # first lap after the rep before
    for k, group in enumerate([*groups, []]):
        final = k == len(groups)
        hi = n_laps if final else group[0] if group else lo
        # planned steps between work k-1 and work k (or before the first / after the last done rep)
        target = _around(steps, works[k - 1] + 1 if k else 0, len(steps) if final else works[k], final)
        if target is not None:
            for i in range(lo, hi):
                owner.setdefault(i, target)
        lo = group[-1] + 1 if group else lo
    return owner


def _step_status(st: dict, done: dict | None) -> str | None:
    """ok, short, missed (rep without a lap), or the pace status of a rep."""
    if st["type"] == "work":
        status = (_status(done["pace_s"], st["planned"]) or "ok") if done else "missed"
        return "short" if done and status == "ok" and _cut(done, st["planned"]) else status
    if done is None:
        return None
    return "ok" if done["duration_s"] >= SHORT_RATIO * st["planned"]["duration_s"] else "short"


def phases(laps: list[dict], blocks: list[dict]) -> dict | None:
    """{"phases": [planned step + "done" + "status"], "segments": [lap: type, duration, pace]} or None
    (no lap, no planned rep or no rep found in the laps)."""
    steps = planned_steps(blocks)
    groups = rep_groups(laps, lap_detection(blocks)) if laps else []
    works = [i for i, st in enumerate(steps) if st["type"] == "work"]
    if not laps or not works or not any(groups):
        return None
    owner = _owners(steps, groups, works, len(laps))
    out = []
    for j, st in enumerate(steps):
        done = _done([lap for i, lap in enumerate(laps) if owner.get(i) == j])
        out.append({**st, "done": done, "status": _step_status(st, done)})
    segments = [{"type": steps[owner[i]]["type"] if i in owner else "easy", "duration_s": round(lap["duration_s"]),
                 "pace_s": round(lap["duration_s"] * 1000 / lap["distance_m"]) if lap.get("distance_m") else None}
                for i, lap in enumerate(laps)]
    return {"phases": out, "segments": segments}
