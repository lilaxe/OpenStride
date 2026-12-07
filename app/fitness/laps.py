"""Watch laps of a run: effort laps (reps) told from the others, and comparison with planned reps.

Used by the detail of a plan workout (app.plan.session_detail) and by the detail of an activity
(app.fitness.activity_detail). Run reps:
- structured workout followed on the watch: laps marked "active" (the others are warm-up,
  recovery, cool-down);
- otherwise: group of fast laps, if it goes clearly faster
  than that of the slow laps (EFFORT_SPEED_RATIO).
Planned and run reps are paired in order; the pace of each lap is compared
with the planned range, within PACE_TOLERANCE_S.
"""

EASY_INTENSITIES = {"easy", "easy_low", "aerobic", "recovery"}  # planned blocks that are not reps
NON_EFFORT_LAPS = {"rest", "recovery", "warmup", "cooldown"}
EFFORT_SPEED_RATIO = 1.08  # effort laps: at least 8 % faster than the slow laps
MIN_LAP_S = 20  # shorter laps ignored (accidental press)
PACE_TOLERANCE_S = 3  # s/km around the planned range


def planned_efforts(blocks: list[dict]) -> list[dict]:
    """Planned reps, repetitions unfolded: [{"label", "distance_m", "duration_s",
    "pace_fast_s", "pace_slow_s"}]."""
    out = []
    for blk in blocks or []:
        if blk.get("intensity") in EASY_INTENSITIES:
            continue
        for _ in range(max(1, int(blk.get("sets") or 1)) * max(1, int(blk.get("reps") or 1))):
            out.append({k: blk.get(k) for k in ("label", "intensity", "distance_m", "duration_s", "pace_fast_s", "pace_slow_s")})
    return out


def _pace_s(lap: dict) -> float | None:
    return 1000 / lap["speed_ms"] if lap.get("speed_ms") else None


def effort_flags(laps: list[dict]) -> list[bool]:
    """Effort lap or not, for each lap."""
    structured = any(lap.get("intensity") in NON_EFFORT_LAPS for lap in laps)
    if structured:
        return [lap.get("intensity") in ("active", "interval") and lap["duration_s"] >= MIN_LAP_S for lap in laps]
    # all laps count (manual and automatic: a 1000 m rep may fall on an
    # auto lap); very short laps (accidental press) are discarded
    candidates = [True] * len(laps)
    speeds = sorted(lap["speed_ms"] for lap, c in zip(laps, candidates, strict=True)
                    if c and lap.get("speed_ms") and lap["duration_s"] >= MIN_LAP_S)
    threshold = _effort_threshold(speeds)
    if threshold is None:
        return [False] * len(laps)
    return [c and bool(lap.get("speed_ms")) and lap["duration_s"] >= MIN_LAP_S and lap["speed_ms"] >= threshold
            for lap, c in zip(laps, candidates, strict=True)]


def _effort_threshold(speeds: list[float]) -> float | None:
    """Minimum speed of an effort lap: split into two groups (fast / slow) that maximises
    the gap between groups (one-dimensional Otsu method), kept if the fast ones go at least
    EFFORT_SPEED_RATIO faster than the slow ones; None otherwise (steady run)."""
    if len(speeds) < 3:
        return None
    best = None
    for i in range(1, len(speeds)):
        slow, fast = speeds[:i], speeds[i:]
        m_slow, m_fast = sum(slow) / len(slow), sum(fast) / len(fast)
        score = len(slow) * len(fast) * (m_fast - m_slow) ** 2
        if best is None or score > best[0]:
            best = (score, m_slow, m_fast, fast[0])
    _, m_slow, m_fast, cut = best
    return cut if m_fast >= EFFORT_SPEED_RATIO * m_slow else None


def _status(pace: float | None, rep: dict) -> str | None:
    """"ok", "fast" or "slow" relative to the planned range; None without a planned pace."""
    fast, slow = rep.get("pace_fast_s"), rep.get("pace_slow_s")
    if pace is None or not fast or not slow:
        return None
    if pace < fast - PACE_TOLERANCE_S:
        return "fast"
    if pace > slow + PACE_TOLERANCE_S:
        return "slow"
    return "ok"


def compare(laps: list[dict], planned: list[dict]) -> tuple[list[dict], dict]:
    """Annotated laps (pace, effort, paired planned rep and verdict) and summary."""
    flags = effort_flags(laps)
    out, k = [], 0
    counts = {"ok": 0, "fast": 0, "slow": 0}
    for lap, effort in zip(laps, flags, strict=True):
        item = {**lap, "pace_s": _pace_s(lap), "effort": effort}
        if effort and k < len(planned):
            rep = planned[k]
            item["rep"] = k + 1
            item["target"] = {"pace_fast_s": rep.get("pace_fast_s"), "pace_slow_s": rep.get("pace_slow_s"),
                              "distance_m": rep.get("distance_m"), "duration_s": rep.get("duration_s")}
            item["status"] = _status(item["pace_s"], rep)
            if item["status"]:
                counts[item["status"]] += 1
            k += 1
        out.append(item)
    summary = {"planned": len(planned), "done": sum(flags), "matched": k, **counts}
    return out, summary
