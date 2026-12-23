"""Watch laps of a run: effort laps (reps) told from the others, and comparison with planned reps.

Used by the detail of a plan workout (app.plan.session_detail) and by the detail of an activity
(app.fitness.activity_detail). Run reps:
- structured workout followed on the watch: laps marked "active" (the others are warm-up,
  recovery, cool-down);
- otherwise: group of fast laps, if it goes clearly faster
  than that of the slow laps (EFFORT_SPEED_RATIO). A rep longer than the watch's auto lap
  (e.g. 8 min with a lap every 1 km) is split into several laps: consecutive effort laps that
  follow an auto lap form one rep.
Planned and run reps are paired in order; the pace of each rep (all its laps) is compared
with the planned range, within PACE_TOLERANCE_S.
"""

EASY_INTENSITIES = {"easy", "easy_low", "aerobic", "recovery"}  # planned blocks that are not reps
NON_EFFORT_LAPS = {"rest", "recovery", "warmup", "cooldown"}
EFFORT_SPEED_RATIO = 1.08  # effort laps: at least 8 % faster than the slow laps
MIN_LAP_S = 20  # shorter laps ignored (accidental press)
PACE_TOLERANCE_S = 3  # s/km around the planned range
SLOW_ZERO_RATIO = 0.05  # km at pace: a slow rep counts less and less, nothing at 5 % slower than the range
AUTO_LAP_M = 1000  # auto lap distance of the watch
AUTO_LAP_TOLERANCE_M = 15  # a lap within this of a multiple of AUTO_LAP_M is an auto lap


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


def _structured(laps: list[dict]) -> bool:
    """Laps of a structured workout followed on the watch (steps marked warm-up, recovery...)."""
    return any(lap.get("intensity") in NON_EFFORT_LAPS for lap in laps)


def _speed_threshold(laps: list[dict]) -> float | None:
    """Minimum speed of an effort lap among unstructured laps; None for a steady run."""
    return _effort_threshold(sorted(lap["speed_ms"] for lap in laps
                                    if lap.get("speed_ms") and lap["duration_s"] >= MIN_LAP_S))


def effort_flags(laps: list[dict]) -> list[bool]:
    """Effort lap or not, for each lap."""
    if _structured(laps):
        return [lap.get("intensity") in ("active", "interval") and lap["duration_s"] >= MIN_LAP_S for lap in laps]
    # all laps count (manual and automatic: a 1000 m rep may fall on an
    # auto lap); very short laps (accidental press) are discarded
    threshold = _speed_threshold(laps)
    if threshold is None:
        return [False] * len(laps)
    return [bool(lap.get("speed_ms")) and lap["duration_s"] >= MIN_LAP_S and lap["speed_ms"] >= threshold
            for lap in laps]


def _is_auto_lap(lap: dict) -> bool:
    """Lap closed by the watch's auto lap: lap trigger "distance" (FIT, TCX file); without a known
    trigger, a distance within AUTO_LAP_TOLERANCE_M of a multiple of AUTO_LAP_M."""
    if lap.get("trigger"):
        return lap["trigger"] == "distance"
    d = lap.get("distance_m") or 0
    n = round(d / AUTO_LAP_M)
    return n >= 1 and abs(d - n * AUTO_LAP_M) <= AUTO_LAP_TOLERANCE_M


def rep_groups(laps: list[dict]) -> list[list[int]]:
    """Indices of the laps of each run rep, in order. A lap that follows an auto lap of the current
    rep continues it: in a structured workout, if it is still an effort step ("active"), whatever
    its duration; otherwise if it is an effort lap, or the short remainder (under MIN_LAP_S) at
    effort speed that closes the rep."""
    flags = effort_flags(laps)
    structured = _structured(laps)
    threshold = None if structured else _speed_threshold(laps)
    groups: list[list[int]] = []
    for i, lap in enumerate(laps):
        continues = bool(groups) and groups[-1][-1] == i - 1 and _is_auto_lap(laps[i - 1])
        if continues and structured:
            continues = lap.get("intensity") in ("active", "interval")
        elif continues and not flags[i]:
            continues = threshold is not None and bool(lap.get("speed_ms")) and lap["speed_ms"] >= threshold
        if continues:
            groups[-1].append(i)
        elif flags[i]:
            groups.append([i])
    return groups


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


def _rep_total(laps: list[dict]) -> dict:
    """Duration, distance, pace and mean HR (time-weighted) of a rep made of several laps."""
    duration = sum(lap["duration_s"] for lap in laps)
    distance = sum(lap.get("distance_m") or 0 for lap in laps)
    hr_laps = [lap for lap in laps if lap.get("avg_hr")]
    hr_s = sum(lap["duration_s"] for lap in hr_laps)
    return {
        "duration_s": duration,
        "distance_m": distance,
        "pace_s": duration * 1000 / distance if distance else None,
        "avg_hr": round(sum(lap["avg_hr"] * lap["duration_s"] for lap in hr_laps) / hr_s) if hr_s else None,
    }


def compare(laps: list[dict], planned: list[dict]) -> tuple[list[dict], dict]:
    """Annotated laps (pace, effort, paired planned rep and verdict) and summary.

    Every lap of a rep carries its number ("rep"). A one-lap rep carries the planned rep
    ("target") and the verdict ("status"); a rep of several laps carries them on its last lap, in
    "rep_total" with the duration, distance, pace and HR of the whole rep."""
    groups = rep_groups(laps)
    out = [{**lap, "pace_s": _pace_s(lap), "effort": False} for lap in laps]
    counts = {"ok": 0, "fast": 0, "slow": 0}
    for k, group in enumerate(groups):
        for i in group:
            out[i]["effort"] = True
        if k >= len(planned):
            continue
        rep = planned[k]
        for i in group:
            out[i]["rep"] = k + 1
        target = {"pace_fast_s": rep.get("pace_fast_s"), "pace_slow_s": rep.get("pace_slow_s"),
                  "distance_m": rep.get("distance_m"), "duration_s": rep.get("duration_s")}
        if len(group) == 1:
            holder = out[group[0]]
        else:
            holder = _rep_total([laps[i] for i in group])
            out[group[-1]]["rep_total"] = holder
        holder["target"] = target
        holder["status"] = _status(holder["pace_s"], rep)
        if holder["status"]:
            counts[holder["status"]] += 1
    matched = min(len(groups), len(planned))
    # "paced": planned reps with a pace to hold (none in hill repeats, run by effort)
    paced = sum(1 for rep in planned if rep.get("pace_fast_s") and rep.get("pace_slow_s"))
    summary = {"planned": len(planned), "paced": paced, "done": len(groups), "matched": matched, **counts}
    return out, summary


def _rep_km(rep: dict) -> float:
    """Planned distance of a rep, in km: its distance, or its duration at the middle of the pace range."""
    if rep.get("distance_m"):
        return rep["distance_m"] / 1000
    fast, slow = rep.get("pace_fast_s"), rep.get("pace_slow_s")
    if rep.get("duration_s") and fast and slow:
        return rep["duration_s"] / ((fast + slow) / 2)
    return 0.0


def planned_pace_km(planned: list[dict]) -> float:
    """Km planned at pace: the reps of the workout, warm-up, recoveries and cool-down excluded."""
    return sum(_rep_km(rep) for rep in planned)


def _pace_credit(pace: float, rep: dict) -> float:
    """Share of a rep's km counted at pace: 1 within the range (to within PACE_TOLERANCE_S) or
    faster, then decreasing linearly to 0 at SLOW_ZERO_RATIO slower than the slow end."""
    limit = rep["pace_slow_s"] + PACE_TOLERANCE_S
    if pace <= limit:
        return 1.0
    return max(0.0, 1 - (pace - limit) / (SLOW_ZERO_RATIO * rep["pace_slow_s"]))


def pace_km(laps: list[dict], planned: list[dict]) -> dict:
    """Km run at the planned pace: each run rep paired with a planned rep counts its distance, at
    most the planned distance (a longer rep does not make up for a missing one), in full within
    the range or faster, partly if a little slow (_pace_credit). `pace_delta_s`: pace of the reps (all their time over all their
    distance) minus the planned pace (middle of the ranges), s/km; None without a planned pace."""
    out, _ = compare(laps, planned)
    done_km, run_s, run_m, plan_s, plan_m = 0.0, 0.0, 0.0, 0.0, 0.0
    for lap in out:
        rep = lap.get("rep_total") or (lap if "target" in lap else None)
        if rep is None:
            continue
        target = planned[lap["rep"] - 1]
        if rep["status"] is not None:
            done_km += min(rep["distance_m"] / 1000, _rep_km(target)) * _pace_credit(rep["pace_s"], target)
            km = _rep_km(target)
            run_s, run_m = run_s + rep["duration_s"], run_m + rep["distance_m"]
            plan_s += km * (target["pace_fast_s"] + target["pace_slow_s"]) / 2
            plan_m += km * 1000
    delta = round(run_s * 1000 / run_m - plan_s * 1000 / plan_m) if run_m and plan_m else None
    return {"done_km": done_km, "pace_delta_s": delta}
