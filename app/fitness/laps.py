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

The planned blocks, when known, guide the search (lap_detection): VT1 blocks of a long run are reps too, only
slightly faster than the easy part; an easy part inside a workout followed on the watch is "active" like the
reps; reps of several paces run without recovery between them are cut at their planned lengths; hill reps have no pace
(the way down is often the faster one): told by their climb, else by the planned durations (_timed_reps).
"""

import math
from dataclasses import dataclass, field

EASY_INTENSITIES = {"easy", "easy_low", "aerobic", "recovery"}  # planned blocks that are not reps
NON_EFFORT_LAPS = {"rest", "recovery", "warmup", "cooldown"}
EFFORT_SPEED_RATIO = 1.08  # effort laps: at least 8 % faster than the slow laps
CLOSE_PACE_SHARE = 0.6  # reps close to the easy pace: share of the planned speed gap the laps must show [assumption]
CLOSE_REP_SHARE = 0.5  # and share of the shortest planned rep an effort must cover (one fast km is not a rep) [assumption]
SEVERAL_PACES = 1.05  # planned speeds this far apart: a workout of several paces
WORK_SHARE = (0.7, 1.2)  # distance of the effort laps / planned distance of the reps (lower bound: several paces) [assumption]
MIN_LAP_S = 20  # shorter laps ignored (accidental press)
PACE_TOLERANCE_S = 3  # s/km around the planned range
TIMED_REP_RATIO = 1.6  # rep without a pace: planned duration within this ratio [assumption]
HILL_GRADE = 0.03  # climb (or descent) of a hill rep / its distance, at least [assumption]
SLOW_ZERO_RATIO = 0.05  # km at pace: a slow rep counts less and less, nothing at 5 % slower than the range
AUTO_LAP_M = 1000  # auto lap distance of the watch
AUTO_LAP_TOLERANCE_M = 15  # a lap within this of a multiple of AUTO_LAP_M is an auto lap


@dataclass
class Detection:
    """How the laps of a workout are told apart; the default values suit a run without a planned workout."""

    ratio: float = EFFORT_SPEED_RATIO  # effort laps / slow laps, speed
    min_s: float = MIN_LAP_S  # shorter laps ignored
    min_m: float = 0.0  # shorter efforts ignored
    work_m: float = 0.0  # planned distance of the reps, when their paces are known
    several: bool = False  # reps or easy parts of several paces
    by_speed: bool = False  # steps of the watch not enough: an easy part is "active" too
    chains: list[list[dict]] = field(default_factory=list)  # reps run without recovery between them, if any
    rep_s: list[float] = field(default_factory=list)  # durations of reps without a pace (hills, stairs), if any
    rest_s: list[float] = field(default_factory=list)  # and of their recoveries
    count: int = 0  # number of these reps
    slope: int = 0  # of these reps: 1 uphill, -1 downhill


def easy_intensities(blocks: list[dict]) -> set[str]:
    """Intensities of the workout that are not reps. VT1 ("aerobic") is one of them, unless it is the
    fastest part of a workout that also has an easier one (long run with VT1 blocks)."""
    used = {blk.get("intensity") for blk in blocks or []}
    if "aerobic" in used and used <= EASY_INTENSITIES and used & {"easy", "easy_low"}:
        return EASY_INTENSITIES - {"aerobic"}
    return EASY_INTENSITIES


def _chains(blocks: list[dict], easy: set[str]) -> list[list[dict]]:
    """Planned reps grouped by chain: a new chain starts after a recovery or an easy block."""
    chains: list[list[dict]] = []
    joined = False
    for blk in blocks:
        if blk.get("intensity") in easy:
            joined = False
            continue
        sets, reps = max(1, int(blk.get("sets") or 1)), max(1, int(blk.get("reps") or 1))
        rest, set_rest = blk.get("recovery_s") or blk.get("recovery_m"), blk.get("set_recovery_s")
        for n in range(sets * reps):
            if n:
                joined = not (set_rest if n % reps == 0 else rest)
            if joined:
                chains[-1].append(blk)
            else:
                chains.append([blk])
        joined = True
    return chains


def _timed_only(found: Detection, blocks: list[dict], planned: list[dict], easy) -> bool:
    """Reps set in time without a pace (hills): recognised by their durations; fills `found`."""
    rests = [blk[k] for blk in blocks for k in ("recovery_s", "set_recovery_s") if blk.get(k) and blk.get("intensity") not in easy]
    if not rests or len(planned) < 2 or not all(rep.get("duration_s") and not rep.get("pace_fast_s") for rep in planned):
        return False
    found.rep_s, found.rest_s = sorted({rep["duration_s"] for rep in planned}), rests
    found.count = len(planned)
    found.slope = -1 if (planned[0].get("intensity") or "").startswith("downhill") else 1
    return True


def _speeds(blocks: list[dict], easy, is_easy: bool) -> list[float]:
    """Planned speeds (m/s) of the easy blocks or of the others."""
    return [2000 / (blk["pace_fast_s"] + blk["pace_slow_s"]) for blk in blocks
            if (blk.get("intensity") in easy) == is_easy and blk.get("pace_fast_s") and blk.get("pace_slow_s")]


def lap_detection(blocks: list[dict]) -> Detection:
    """Detection suited to the planned blocks of a workout."""
    easy = easy_intensities(blocks)
    planned = planned_efforts(blocks)
    found = Detection()
    if not planned:
        return found
    shortest = min((_rep_s(rep) for rep in planned if _rep_s(rep)), default=MIN_LAP_S / CLOSE_REP_SHARE)
    found.min_s = min(MIN_LAP_S, CLOSE_REP_SHARE * shortest)
    found.by_speed = any(blk.get("intensity") in easy - {"recovery"}
                         and not (blk.get("label") or "").startswith(("Warm-up", "Cool-down")) for blk in blocks)
    chains = _chains(blocks, easy)
    if any(len(chain) > 1 for chain in chains):
        found.chains = chains
    if _timed_only(found, blocks, planned, easy):
        return found
    slow, fast = _speeds(blocks, easy, True), _speeds(blocks, easy, False)
    if not slow or not fast:
        return found
    found.work_m = 1000 * planned_pace_km(planned)
    found.several = max(max(slow) / min(slow), max(fast) / min(fast)) > SEVERAL_PACES
    ratio = 1 + CLOSE_PACE_SHARE * (min(fast) / max(slow) - 1)
    if 1 < ratio < EFFORT_SPEED_RATIO:
        found.ratio = ratio
        found.min_m = CLOSE_REP_SHARE * 1000 * min(_rep_km(rep) for rep in planned)
    return found


def planned_efforts(blocks: list[dict]) -> list[dict]:
    """Planned reps, repetitions unfolded: [{"label", "distance_m", "duration_s",
    "pace_fast_s", "pace_slow_s"}]."""
    out = []
    easy = easy_intensities(blocks)
    for blk in blocks or []:
        if blk.get("intensity") in easy:
            continue
        for _ in range(max(1, int(blk.get("sets") or 1)) * max(1, int(blk.get("reps") or 1))):
            out.append({k: blk.get(k) for k in ("label", "intensity", "distance_m", "duration_s", "pace_fast_s", "pace_slow_s")})
    return out


def _pace_s(lap: dict) -> float | None:
    return 1000 / lap["speed_ms"] if lap.get("speed_ms") else None


def _structured(laps: list[dict]) -> bool:
    """Laps of a structured workout followed on the watch (steps marked warm-up, recovery...)."""
    return any(lap.get("intensity") in NON_EFFORT_LAPS for lap in laps)


def _speed_threshold(laps: list[dict], how: Detection) -> float | None:
    """Minimum speed of an effort lap among unstructured laps; None for a steady run."""
    timed = sorted((lap for lap in laps if lap.get("speed_ms") and lap["duration_s"] >= how.min_s),
                   key=lambda lap: lap["speed_ms"])
    return _effort_threshold([lap["speed_ms"] for lap in timed], how, [lap.get("distance_m") or 0 for lap in timed])


def effort_flags(laps: list[dict], how: Detection) -> list[bool]:
    """Effort lap or not, for each lap."""
    if _structured(laps) and not how.by_speed:
        return [lap.get("intensity") in ("active", "interval") and lap["duration_s"] >= how.min_s for lap in laps]
    if how.rep_s:
        reps = _timed_reps(laps, how)
        return [i in reps for i in range(len(laps))]
    # all laps count (manual and automatic: a 1000 m rep may fall on an
    # auto lap); very short laps (accidental press) are discarded
    threshold = _speed_threshold(laps, how)
    if threshold is None:
        return [False] * len(laps)
    return [bool(lap.get("speed_ms")) and lap["duration_s"] >= how.min_s and lap["speed_ms"] >= threshold
            for lap in laps]


def _off(seconds: float, planned: list[float]) -> float:
    """Distance of a duration to the closest planned one (0: equal; log of their ratio)."""
    return min(abs(math.log(seconds / p)) for p in planned)


def _climbing_reps(laps: list[dict], how: Detection, by_hand: list[bool], near: float) -> set[int]:
    """Laps of about the planned duration that climb (or go down, for a descent)."""
    def grade_m(lap: dict) -> float:
        return how.slope * ((lap.get("ascent_m") or 0) - (lap.get("descent_m") or 0))

    return {i for i, lap in enumerate(laps) if by_hand[i] and _off(lap["duration_s"], how.rep_s) <= near
            and grade_m(lap) >= HILL_GRADE * (lap.get("distance_m") or 0) > 0}


def _best_start(row: list[int], laps: list[dict], how: Detection) -> tuple[float, int] | None:
    """(gap with the plan, first lap) of the alternation of efforts and recoveries that fits it best."""
    starts = []
    for first in range(min(2, len(row) - 2)):  # the end of the warm-up may be as long as a rep
        offs = [_off(laps[i]["duration_s"], how.rest_s if n % 2 else how.rep_s) for n, i in enumerate(row[first:])]
        missing = abs(len(offs[::2]) - how.count) / how.count  # reps as long as the recoveries: their number decides
        starts.append((sum(offs) / len(offs) + missing, sum(offs) / len(offs), first))
    return min(starts)[1:] if starts else None


def _timed_reps(laps: list[dict], how: Detection) -> set[int]:
    """Laps of the reps without a pace, among laps closed by hand (an automatic lap never cuts a hill rep).
    Altitude known: laps of about the planned duration that climb (or go down, for a descent). Otherwise the laps in a
    row that alternate effort and recovery: the start for which durations and number of reps fit the plan best."""
    near = math.log(TIMED_REP_RATIO)
    by_hand = [lap["duration_s"] >= how.min_s and not _is_auto_lap(lap) for lap in laps]
    if any(lap.get("ascent_m") or lap.get("descent_m") for lap in laps):
        return _climbing_reps(laps, how, by_hand, near)
    rows: list[list[int]] = [[]]
    for i, lap in enumerate(laps):
        if by_hand[i] and _off(lap["duration_s"], how.rep_s + how.rest_s) <= near:
            rows[-1].append(i)
        elif rows[-1]:
            rows.append([])
    out: set[int] = set()
    for row in rows:
        start = _best_start(row, laps, how)
        if start and start[0] <= near / 2:
            out |= {i for i in row[start[1]::2] if _off(laps[i]["duration_s"], how.rep_s) <= near}
    return out


def _is_auto_lap(lap: dict) -> bool:
    """Lap closed by the watch's auto lap: lap trigger "distance" (FIT, TCX file); without a known
    trigger, a distance within AUTO_LAP_TOLERANCE_M of a multiple of AUTO_LAP_M."""
    if lap.get("trigger"):
        return lap["trigger"] == "distance"
    d = lap.get("distance_m") or 0
    n = round(d / AUTO_LAP_M)
    return n >= 1 and abs(d - n * AUTO_LAP_M) <= AUTO_LAP_TOLERANCE_M


def rep_groups(laps: list[dict], how: Detection | None = None) -> list[list[int]]:
    """Indices of the laps of each run rep, in order (empty: rep of a chain without a lap of its own). A lap that follows an auto lap of the current
    rep continues it: in a structured workout, if it is still an effort step ("active"), whatever
    its duration; otherwise if it is an effort lap, or the short remainder (under MIN_LAP_S) at
    effort speed that closes the rep."""
    how = how or Detection()
    flags = effort_flags(laps, how)
    structured = _structured(laps) and not how.by_speed
    threshold = None if structured else _speed_threshold(laps, how)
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
    groups = [g for g in groups if sum(laps[i].get("distance_m") or 0 for i in g) >= how.min_m]
    return _cut_chains(laps, groups, how.chains) if how.chains else groups


def _cut_chains(laps: list[dict], groups: list[list[int]], chains: list[list[dict]]) -> list[list[int]]:
    """Efforts that follow one another without recovery, cut at the planned lengths of their chain: each lap
    goes to the rep that holds its middle (in time if the reps are timed, else in distance)."""
    efforts: list[list[int]] = []
    for g in groups:
        if efforts and efforts[-1][-1] == g[0] - 1:
            efforts[-1] += g
        else:
            efforts.append(list(g))
    if len(chains) == 1 and efforts:  # no recovery in the whole workout: a slower lap inside belongs to it
        efforts = [list(range(efforts[0][0], efforts[-1][-1] + 1))]
    out: list[list[int]] = []
    for k, effort in enumerate(efforts):
        if k >= len(chains):
            out.append(effort)
            continue
        timed = all(rep.get("duration_s") for rep in chains[k])
        ends, at = [], 0.0
        for rep in chains[k]:
            at += rep["duration_s"] if timed else _rep_km(rep) * 1000
            ends.append(at)
        cut: list[list[int]] = [[] for _ in ends]
        at = 0.0
        for i in effort:
            size = laps[i]["duration_s"] if timed else laps[i].get("distance_m") or 0
            middle = at + size / 2
            cut[next((r for r, end in enumerate(ends) if middle < end), len(ends) - 1)].append(i)
            at += size
        out += cut
    return out


def _effort_threshold(speeds: list[float], how: Detection, metres: list[float]) -> float | None:
    """Minimum speed of an effort lap: split into two groups (fast / slow) that maximises
    the gap between groups (one-dimensional Otsu method), kept if the fast ones go at least
    `how.ratio` faster than the slow ones; None otherwise (steady run). With planned reps: only
    the splits whose fast group is not much longer than them (a warm-up faster than the recoveries is not a rep)
    and, for several paces, not much shorter either (the slower reps count too), if there is one (WORK_SHARE)."""
    if len(speeds) < 3:
        return None
    every = list(range(1, len(speeds)))
    asked = every
    if how.work_m:
        low, high = WORK_SHARE[0] * how.work_m if how.several else 0, WORK_SHARE[1] * how.work_m
        asked = [i for i in every if low <= sum(metres[i:]) <= high]
    return _best_split(speeds, asked, how.ratio) or _best_split(speeds, every, how.ratio)  # else: more reps than planned


def _best_split(speeds: list[float], cuts: list[int], ratio: float) -> float | None:
    """Lowest speed of the fast group for the best of the splits `cuts` (Otsu), None under `ratio`."""
    best = None
    for i in cuts:
        slow, fast = speeds[:i], speeds[i:]
        m_slow, m_fast = sum(slow) / len(slow), sum(fast) / len(fast)
        score = len(slow) * len(fast) * (m_fast - m_slow) ** 2
        if best is None or score > best[0]:
            best = (score, m_slow, m_fast, fast[0])
    return best[3] if best and best[2] >= ratio * best[1] else None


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


def compare(laps: list[dict], planned: list[dict], how: Detection | None = None) -> tuple[list[dict], dict]:
    """Annotated laps (pace, effort, paired planned rep and verdict) and summary.

    Every lap of a rep carries its number ("rep"). A one-lap rep carries the planned rep
    ("target") and the verdict ("status"); a rep of several laps carries them on its last lap, in
    "rep_total" with the duration, distance, pace and HR of the whole rep."""
    groups = rep_groups(laps, how)
    out = [{**lap, "pace_s": _pace_s(lap), "effort": False} for lap in laps]
    counts = {"ok": 0, "fast": 0, "slow": 0}
    for k, group in enumerate(groups):
        for i in group:
            out[i]["effort"] = True
        if k >= len(planned) or not group:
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
    done = sum(1 for g in groups if g)
    matched = sum(1 for g in groups[:len(planned)] if g)
    # "paced": planned reps with a pace to hold (none in hill repeats, run by effort)
    paced = sum(1 for rep in planned if rep.get("pace_fast_s") and rep.get("pace_slow_s"))
    summary = {"planned": len(planned), "paced": paced, "done": done, "matched": matched, **counts}
    return out, summary


def _rep_km(rep: dict) -> float:
    """Planned distance of a rep, in km: its distance, or its duration at the middle of the pace range."""
    if rep.get("distance_m"):
        return rep["distance_m"] / 1000
    fast, slow = rep.get("pace_fast_s"), rep.get("pace_slow_s")
    if rep.get("duration_s") and fast and slow:
        return rep["duration_s"] / ((fast + slow) / 2)
    return 0.0


def _rep_s(rep: dict) -> float:
    """Planned duration of a rep: its duration, or its distance at the middle of the pace range."""
    if rep.get("duration_s"):
        return rep["duration_s"]
    fast, slow = rep.get("pace_fast_s"), rep.get("pace_slow_s")
    return rep["distance_m"] / 1000 * (fast + slow) / 2 if rep.get("distance_m") and fast and slow else 0.0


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


def pace_km(laps: list[dict], planned: list[dict], how: Detection | None = None) -> dict:
    """Km run at the planned pace: each run rep paired with a planned rep counts its distance, at
    most the planned distance (a longer rep does not make up for a missing one), in full within
    the range or faster, partly if a little slow (_pace_credit). `pace_delta_s`: pace of the reps (all their time over all their
    distance) minus the planned pace (middle of the ranges), s/km; None without a planned pace."""
    out, _ = compare(laps, planned, how)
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
