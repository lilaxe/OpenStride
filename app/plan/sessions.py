"""Plan workouts: choice from the library, built workouts (race-week pace
reminders, test races) and view of a workout in the plan."""

import itertools
import math
import re

from app.fitness.vdot import fmt_pace_s, race_time_s
from app.plan.goal_profile import table_goal
from app.plan.trail_goals import is_trail_goal
from app.plan import dosing
from app.plan.bike import bike_alternative
from app.plan.road_goals import road_goal
from app.workouts.fit_export import fit_blocks
from app.workouts.library import LEVELS, LIBRARY, LIBRARY_BY_ID, MIX_SESSIONS, b, cd, wu
from app.workouts.render import RacePace, fmt_clock, fmt_duration, render_workout
from app.workouts.structures import REPLACED_IDS

# Neighbouring goals added when the library has fewer than POOL_MIN workouts for
# the target goal (e.g. a single VO2max workout for the marathon).
POOL_MIN = 3
# Weekday workout of the marathon specific block: MP km within ± MP_TOLERANCE_KM of the target
MP_TOLERANCE_KM = 2.0
GOAL_FALLBACK = {"5k": ["10k"], "marathon": ["half"]}
# Intensity of the race pace, for pace reminders
RACE_INTENSITY = {"5k": "5k", "10k": "10k", "half": "half", "marathon": "marathon"}

RIEGEL_EXPONENT = 1.06
# Riegel is optimistic for a first marathon, all the more so as the test distance is short:
# predicted marathon time to reach (as a fraction of the target time) to keep the goal; the
# grey zone extends TEST_GREY_BAND beyond (report: half ≤ 1:23 keeps 2h55, 1:23-1:25
# aims for 2h57-2h59, beyond 3h00-3h05).
TEST_KEEP_RATIO = {10.0: 0.96, 21.0975: 0.99}
TEST_GREY_BAND = 0.023
TEST_GREY_TARGET = (1.01, 1.025)
TEST_WARMUP_MIN, TEST_COOLDOWN_MIN = 20, 10


def pool(categories: list[str], goal: str, level: str, phase: str | None = None,
         drawable_only: bool = True, vdot: float | None = None, window_of=None) -> list[dict]:
    """Workouts of the wanted categories for the goal, the level and the phase
    (`phases` field of the workouts; `phase` None = no filter, but empty `phases` = never drawn,
    maintenance plan included); completed by neighbouring goals (GOAL_FALLBACK) if there are
    fewer than POOL_MIN. Library entries, plus the dosed variants of the structures
    (`app.plan.dosing`, around the level `vdot`) which replace the fixed entries they cover
    (`REPLACED_IDS`) in the draw. `drawable_only=False`: all library workouts (manual choice in
    Organise mode)."""
    # trail goal: the library workouts tagged "trail" first, then those of its road reference (trail structures:
    # V2-3.5)
    trail = is_trail_goal(goal)
    goal = table_goal(goal)
    max_level = LEVELS.index(level)
    found: list[dict] = []
    for g in [*(["trail"] if trail else []), goal, *GOAL_FALLBACK.get(goal, [])]:
        found += [
            w for c in categories for w in LIBRARY
            if w["category"] == c and g in w["goals"] and LEVELS.index(w["level"]) <= max_level
            and (not drawable_only or (w.get("phases") != () and w["id"] not in REPLACED_IDS))
            and (phase is None or phase in w.get("phases", (phase,)))
            and w not in found
        ]
        if drawable_only:
            found += dosing.variants(categories, g, level, phase, vdot, window_of)
        if len(found) >= POOL_MIN:
            break
    if not found and "Mixed" not in categories:
        # nothing at this level (e.g. race pace for a beginner): fartlek and mixed workouts
        return pool(["Mixed"], goal, level, phase, window_of=window_of)
    return found


def mp_km(workout: dict) -> float:
    """Km run at marathon pace in a rendered workout (recoveries excluded)."""
    return pace_km(workout, "marathon")


def pace_km(workout: dict, intensity: str) -> float:
    """Km run at an intensity in a rendered workout (recoveries excluded)."""
    total = 0.0
    for blk in workout["blocks"]:
        if blk["intensity"] != intensity:
            continue
        n = (blk.get("reps") or 1) * (blk.get("sets") or 1)
        if blk.get("distance_m"):
            total += blk["distance_m"] * n / 1000
        elif blk.get("pace_fast_s"):
            total += blk.get("duration_s", 0) * n / ((blk["pace_fast_s"] + blk["pace_slow_s"]) / 2)
    return round(total, 1)


def mix_pool(goal: str, category: str) -> list[dict]:
    """"Mix" workouts of the goal (several paces in one workout) that can replace a
    workout of `category`; offered as an alternative, never drawn automatically (library.MIX_SESSIONS)."""
    return [LIBRARY_BY_ID[i] for i, by_goal in MIX_SESSIONS.items() if category in by_goal.get(goal, ())]


def mix_pool_goal(goal: str) -> list[dict]:
    """All the "mix" workouts of the goal, whatever the category they replace."""
    return [LIBRARY_BY_ID[i] for i, by_goal in MIX_SESSIONS.items() if goal in by_goal]


def main_rep(workout: dict) -> tuple | None:
    """Main rep format of a workout: (distance m, duration s) of the rep that carries the
    most volume outside easy running; None for a continuous workout or one without a repeated rep. Two workouts
    of the same format (5 × 1000 m at 5 km pace / 5 × 1000 m at I pace) are too similar for the same
    week (app.plan.generator, 2nd quality workout)."""
    best, best_vol = None, 0.0
    for blk in workout.get("blocks", []):
        if blk.get("intensity") in ("easy", "easy_low", "aerobic", "recovery") or (blk.get("reps") or 1) * (blk.get("sets") or 1) < 2:
            continue
        n = (blk.get("reps") or 1) * (blk.get("sets") or 1)
        vol = n * (blk.get("distance_m") or blk.get("duration_s") or 0)
        if vol > best_vol:
            best, best_vol = (blk.get("distance_m"), blk.get("duration_s")), vol
    return best


LOW_VOLUME_WARMUP_S = {"Warm-up": 600, "Cool-down": 300}  # warm-up / cool-down of a low-volume week


def light_warmup(workout: dict) -> dict:
    """Copy of the workout with a shorter warm-up (10 min) and cool-down (5 min), if they are longer."""
    blocks = [{**blk, "duration_s": min(blk["duration_s"], LOW_VOLUME_WARMUP_S[blk["label"]])}
              if blk.get("label") in LOW_VOLUME_WARMUP_S and blk.get("duration_s") else blk
              for blk in workout["blocks"]]
    return {**workout, "blocks": blocks}


# Margin over the quality budget of a week (`max_km` of Rotation.pick): a workout up to this many km over
# the budget still fits. Without it, a budget a few hundred metres lower (long run +0.5 km, pace
# re-estimated) drops the workout to the next smaller variant, 2-3 km shorter.
BUDGET_TOLERANCE_KM = 1.0
# category alternation only among the workouts within this many km of work of the closest one to its
# target: the volume stays first, the category decides between workouts of a similar size
CATEGORY_KM_TOLERANCE = 1.5
# Workouts are compared on their work (km at the effort intensity, see render_workout's `work_km`), not on
# their total: warm-up / cool-down (15 or 20 min) and recoveries say nothing of the stimulus. The quality
# size of the week (`goal` of Rotation.pick, total km) becomes a work target per category: its share of
# work, the median work / total ratio of the library workouts of the category (VDOT 50). A threshold workout
# runs ~60 % of its km at the effort pace, a speed workout ~20 %.
WORK_SHARE = {"Threshold": 0.58, "VO2max / MAS": 0.39, "Race pace": 0.62, "Mixed": 0.49,
              "Hills": 0.23, "Speed": 0.21}
WORK_SHARE_DEFAULT = 0.45


def work_share(workout: dict) -> float:
    """Share of work of the workout: its own (`work_share` of an atypical library workout, e.g. threshold
    reps on a hilly course in the Hills category), else that of its category (WORK_SHARE)."""
    return workout.get("work_share") or WORK_SHARE.get(workout.get("category", ""), WORK_SHARE_DEFAULT)


def work_target(goal: float, workout: dict) -> float:
    """Km of work wanted from `workout` for a quality size of `goal` km in total."""
    return goal * work_share(workout)


class Rotation:
    """Rotate the workouts of the same pool so as not to repeat the same one every week.

    `prefer`: workout ids to keep if they are still possible (set by the generator for the day being
    built: the workout the stored plan had that day, see build_plan's `previous_quality`). A plan update
    then only changes a workout when it no longer fits, instead of re-ranking the whole pool.

    Pool spanning several categories (a Tuning cell such as "VO2max / MAS + Threshold"): among the
    workouts within CATEGORY_KM_TOLERANCE of the goal volume, the categories alternate, the least
    recently used first, then the structure within it. Ranking on structures alone ran through every
    short MAS format (30/30, 45/45, 200 m, 400 m: the same stimulus) before the first threshold workout.
    `alternate_categories=False`: no category clock (the alternatives, chosen on volume).
    The shortest picks (`shortest=True`: 3rd quality, recovery weeks) do not move the clock either: the
    replay of the past weeks of a continued plan does not draw them, it must find the same clock."""

    def __init__(self, alternate_categories: bool = True):
        self.alternate_categories = alternate_categories
        self.used: dict[str, int] = {}  # per structure (dosed variants) or library id
        self.used_variant: dict[str, int] = {}  # per exact variant (rep length x number of reps)
        self.light = False  # low-volume week: short warm-up / cool-down (set by the generator)
        self.prefer: set[str] = set()
        self.picks = 0  # picks made, clock of `category_last`
        self.category_last: dict[str, int] = {}  # category -> pick number of its last use
        self._undo: list[tuple[str, str | None, int | None, int]] = []  # (workout id, category, previous last use, picks)
        self.unit = "km"  # of `size`, in the texts

    def size(self, workout: dict) -> float:
        """What a rendered workout takes of the week's budget: its km (a trail plan replaces it by the km-effort)."""
        return workout["total_km"]

    @staticmethod
    def key(workout: dict) -> str:
        """Usage key: the structure of a dosed variant (rotation on structures, not on sizes), else the id."""
        return workout.get("structure") or workout["id"]

    def unuse(self, workout: dict) -> None:
        """Cancel the usage of a workout finally not placed."""
        self.used[self.key(workout)] -= 1
        self.used_variant[workout["id"]] -= 1
        if self._undo and self._undo[-1][0] == workout["id"]:
            _, category, previous, self.picks = self._undo.pop()
            if previous is None:
                self.category_last.pop(category, None)
            else:
                self.category_last[category] = previous

    def _rank(self, w: dict, gap: float) -> tuple:
        """Least used structure, then (km gap within the km) the least used variant, then the closest."""
        return (self.used.get(self.key(w), 0), int(gap), self.used_variant.get(w["id"], 0), gap)

    def _category_rank(self, w: dict) -> int:
        """Least recently used category first (-1: never used)."""
        return self.category_last.get(w.get("category"), -1)

    def pick(self, candidates: list[dict], vdot: float, goal: float = 0.0, *, shortest: bool = False,
             metric: str = "work_km", race_pace: RacePace | None = None,
             race_intensity: str | None = None, max_over: float | None = None,
             max_km: float | None = None) -> dict | None:
        """The least used, then the closest to its work target (`goal` km in total, see work_target)
        in km of work; `metric` = "mp_km"
        (or "rp_km": km at the `race_intensity` intensity): first the workouts whose km at
        marathon (race) pace are within MP_TOLERANCE_KM of `goal` (or the closest if
        none), usage only deciding between them; `max_over`: first discards those that
        exceed `goal` by more than `max_over` km (if any remain); `shortest`: the shortest
        (recovery week); `max_km`: only workouts of at most `max_km` (+ BUDGET_TOLERANCE_KM) km in
        total (the shortest if none), quality budget of the week. A workout of `prefer` that passes
        these filters is taken first."""
        if not candidates:
            return None
        rendered = [render_workout(light_warmup(w) if self.light else w, vdot, race_pace) for w in candidates]
        rules = []
        if max_km is not None:
            rendered = ([w for w in rendered if self.size(w) <= max_km + BUDGET_TOLERANCE_KM]
                        or [min(rendered, key=self.size)])
            rules.append(f"quality budget of the week: at most {max_km:.1f} {self.unit}")
        # km at race (marathon) pace, or km of work
        paced = {"mp_km": "marathon", "rp_km": race_intensity}.get(metric)
        by_pace = metric in ("mp_km", "rp_km")
        kept = [w for w in rendered if w["id"] in self.prefer]
        if by_pace and max_over is not None:
            kept = [w for w in kept if pace_km(w, paced) <= goal + max_over]
        if kept:
            best, rule = kept[0], "kept from the previous version of the plan (still fits)"
        elif shortest:
            best = min(rendered, key=lambda w: (self.size(w), self.used.get(self.key(w), 0)))
            rule = "shortest workout of the pool (3rd quality or recovery week)"
        elif by_pace:
            best, rule = self._closest_at_pace(rendered, paced, goal, max_over)
        else:
            best, rule = self._closest_work(rendered, goal, rules)
        rules.append(rule)
        target = None if shortest or not goal else goal if by_pace else work_target(goal, best)
        best["selection"] = selection(best, "total_km" if shortest else metric, target, rules, race_intensity)
        # how the week's quality volume leads to this target (workout detail bubble)
        if max_km is not None:
            best["selection"]["budget_km"] = round(max_km, 1)
        if target is not None and metric == "work_km":
            best["selection"].update(size_km=round(goal, 1), share=work_share(best), category=best.get("category"))
        self._record(best, shortest)
        return best

    def _closest_at_pace(self, rendered: list[dict], intensity: str | None, goal: float,
                         max_over: float | None) -> tuple[dict, str]:
        """Least used workout among those whose km at `intensity` are the closest to `goal`, and the rule shown."""
        if max_over is not None:
            # first the workouts run at this pace (pool completed by a neighbouring goal,
            # e.g. 10 km workouts for a 5 km, without km at 5 km pace)
            rendered = [w for w in rendered if pace_km(w, intensity) > 0] or rendered
            rendered = [w for w in rendered if pace_km(w, intensity) <= goal + max_over] or rendered
        gaps = {w["id"]: abs(pace_km(w, intensity) - goal) for w in rendered}
        limit = max(min(gaps.values()), MP_TOLERANCE_KM)
        close = [w for w in rendered if gaps[w["id"]] <= limit]
        return (min(close, key=lambda w: self._rank(w, gaps[w["id"]])),
                f"least used structure among those within {limit:g} km of the target")

    def _closest_work(self, rendered: list[dict], goal: float, rules: list[str]) -> tuple[dict, str]:
        """Least used workout, then the closest to its work target, and the rule shown; a category rule is added to `rules`."""
        gaps = {w["id"]: abs(w["work_km"] - work_target(goal, w)) for w in rendered}
        rule = "least used structure first, then the closest to the target"
        if not self.alternate_categories or len({w.get("category") for w in rendered}) <= 1:
            return min(rendered, key=lambda w: self._rank(w, gaps[w["id"]])), rule
        limit = min(gaps.values()) + CATEGORY_KM_TOLERANCE
        close = [w for w in rendered if gaps[w["id"]] <= limit]
        rules.append(f"category used least recently, among those within {CATEGORY_KM_TOLERANCE:g} km of the closest")
        return min(close, key=lambda w: (self._category_rank(w), *self._rank(w, gaps[w["id"]]))), rule

    def _record(self, best: dict, shortest: bool) -> None:
        """Workout taken: its structure, its variant and its category count as used."""
        self.used[self.key(best)] = self.used.get(self.key(best), 0) + 1
        self.used_variant[best["id"]] = self.used_variant.get(best["id"], 0) + 1
        if self.alternate_categories and not shortest:
            category = best.get("category")
            self._undo = [*self._undo[-7:], (best["id"], category, self.category_last.get(category), self.picks)]
            self.picks += 1
            self.category_last[category] = self.picks


METRIC_LABELS = {"total_km": "Total km", "work_km": "Work km", "mp_km": "Km at marathon pace", "rp_km": "Km at race pace"}


def selection(workout: dict, metric: str, target: float | None, rules: list[str],
              race_intensity: str | None = None) -> dict:
    """Why a workout was picked (workout detail): the metric compared, its value, the target, the rules."""
    if metric in ("mp_km", "rp_km"):
        value = pace_km(workout, race_intensity if metric == "rp_km" else "marathon")
    else:
        value = workout[metric]
    return {"metric": METRIC_LABELS.get(metric, metric), "value": round(value, 1),
            "target": None if target is None else round(target, 1), "rules": list(rules)}


def known_id(workout_id: str | None) -> bool:
    """A library workout or a dosed variant ("thr-time:4x480", app.plan.dosing)."""
    return bool(workout_id) and (workout_id in LIBRARY_BY_ID or dosing.workout_from_id(workout_id) is not None)


def by_id(workout_id: str, vdot: float, race_pace: RacePace | None = None) -> dict:
    """Rendered workout of a library id or of a dosed variant id."""
    workout = LIBRARY_BY_ID.get(workout_id) or dosing.workout_from_id(workout_id, vdot)
    return render_workout(workout, vdot, race_pace)


def race_reminder(goal: str, km_at_pace: float, easy_min: int, vdot: float,
                  race_pace: RacePace | None = None) -> dict:
    """Race-week race-pace reminder: easy run, a few km at race
    pace (split per km except for the marathon), strides. No VO2max."""
    intensity = RACE_INTENSITY.get(goal, "marathon")
    if intensity == "marathon":
        pace = b("marathon", m=km_at_pace * 1000, label="Marathon pace")
    else:
        pace = b(intensity, reps=max(round(km_at_pace), 1), m=1000, rec=120, label="Race pace")
    workout = {
        "id": "race-reminder", "name": f"Race pace reminder ({km_at_pace:g} km)", "category": "Race pace",
        "goals": [goal], "level": "beginner",
        "description": "Race week: keep the race pace in mind without fatigue (no VO2max "
                       "in the last 7 days).",
        "benefits": ["Pace reference", "Freshness"], "when": "Race week.", "source": "Bosquet 2007; French practice",
        "blocks": [b("easy", s=easy_min * 60, label="Easy run"), pace,
                   b("repetition", reps=4, s=20, rec=60, kind="walk", label="Strides"),
                   b("easy", s=5 * 60, label="Cool-down")],
        "custom": False,
    }
    return render_workout(workout, vdot, race_pace)


def _num(x: float, digits: int = 2) -> str:
    """Short number: 21.1; 1.06."""
    return f"{round(x, digits):g}"


def test_interpretation(test: dict, race_km: float, target_s: float | None, goal: str | None = None) -> str:
    """Reading of a test race: thresholds computed from the target time (Riegel, corrected for the
    marathon; as is up to the half, where it is well calibrated: Vickers & Vertosick 2016)."""
    d = test["distance_km"]
    if not target_s:
        return ("Use this race time as the new pace reference (Calendar tab): it "
                "replaces the older race times.")
    road = road_goal(goal)
    if road:
        factor = (race_km / d) ** RIEGEL_EXPONENT
        keep_s = target_s * road.test_keep_ratio / factor
        grey_s = keep_s * (1 + road.test_grey_band)
        hi = target_s * (1 + road.test_grey_band)
        return (
            f"Guides for the goal {fmt_clock(target_s)} (Riegel, exponent {_num(RIEGEL_EXPONENT)}, well calibrated "
            f"up to the half): ≤ {fmt_clock(keep_s)} → goal kept; between {fmt_clock(keep_s)} and "
            f"{fmt_clock(grey_s)} → ambitious goal: aim for {fmt_clock(target_s)}-{fmt_clock(hi)} and realign the "
            f"paces; beyond → aim for the time predicted by Riegel ({_num(race_km, 1)} km = race time × "
            f"{_num(factor)}) and recompute all paces. The race time then replaces the older ones as the "
            f"pace reference."
        )
    keep = TEST_KEEP_RATIO.get(d, 0.98)
    factor = (race_km / d) ** RIEGEL_EXPONENT
    keep_s = target_s * keep / factor
    grey_s = target_s * (keep + TEST_GREY_BAND) / factor
    lo, hi = (target_s * r for r in TEST_GREY_TARGET)
    return (
        f"Guides for the goal {fmt_clock(target_s)} (Riegel, exponent {_num(RIEGEL_EXPONENT)}, corrected because "
        f"optimistic for a first marathon): ≤ {fmt_clock(keep_s)} → goal kept; between "
        f"{fmt_clock(keep_s)} and {fmt_clock(grey_s)} → aim for {fmt_clock(lo)}-{fmt_clock(hi)} and realign the "
        f"paces; beyond → aim for the time predicted by Riegel + 2-3 % and recompute all paces. "
        f"The race time then replaces the older ones as the pace reference."
    )


def test_session(test: dict, race_km: float, target_s: float | None, vdot: float, goal: str | None = None) -> dict:
    """Test race (validation milestone): warm-up, all-out race, cool-down."""
    d = test["distance_km"]
    warm = render_workout({"id": "x", "blocks": [b("easy", s=TEST_WARMUP_MIN * 60), b("easy", s=TEST_COOLDOWN_MIN * 60)]}, vdot)
    race_s = race_time_s(vdot, d)
    total_km = round(d + warm["total_km"], 1)
    total_s = round(race_s + warm["total_s"])
    steps = [
        {"label": "Warm-up", "text": f"{TEST_WARMUP_MIN}' Base endur. + 3 strides", "note": None},
        {"label": None, "text": f"{_num(d, 1)} km all out, as a race if possible "
                                f"(level ≈ {fmt_clock(race_s)} @{fmt_pace_s(race_s / d)})", "note": None},
        {"label": "Cool-down", "text": f"{TEST_COOLDOWN_MIN}' Base endur.", "note": None},
    ]
    equivalent = {"blocks": [wu(TEST_WARMUP_MIN), b("10k" if d <= 10.5 else "half", m=round(d * 1000)), cd(TEST_COOLDOWN_MIN)]}
    return {
        "kind": "T", "id": f"test-{test['key']}", "name": test["name"], "category": "Test race",
        "total_km": total_km, "total_s": total_s,
        "total_text": f"≈ {fmt_duration(round(total_s / 60) * 60)} · {total_km:.1f} km",
        "description": test_interpretation(test, race_km, target_s, goal), "steps": steps, "mp_km": 0.0,
        "test_distance_km": d,
        "load_b": round(dosing.load_index(equivalent, vdot), 1),
        "load_b_quality": round(dosing.load_index(equivalent, vdot, quality_only=True), 1),
    }


WARMUP_LABELS = {"Warm-up": "Warm-up", "Cool-down": "Cool-down"}


def _text(item: dict) -> str:
    return item["base"] + (f", r {item['rec']}" if item["rec"] else "")


def _collapse(items: list[dict]) -> list[dict]:
    """Group repeated sequences: "10 × (1'30 10K / 1'30 Base endur.)". Items: {base, rec
    (attached recovery), is_rec (recovery block), group}. A last repetition without its
    final recovery counts (end-of-pattern recovery written once: "2 × (…), r 3'")."""
    out, i = [], 0
    while i < len(items):
        best = None  # (items consumed, period, repetitions, recovery between patterns)
        for p in range(1, 11):
            pat = items[i:i + p]
            if len(pat) < p:
                break
            k = 1
            while items[i + k * p:i + (k + 1) * p] == pat:
                k += 1
            used, between = k * p, None
            rest = items[i + used:]
            if k >= 1 and len(rest) == p - 1 and p > 1 and pat[-1]["is_rec"] and rest == pat[:-1]:
                k, used, between = k + 1, used + p - 1, pat[-1]["base"].removesuffix(" recup")
                pat = pat[:-1]
            elif k >= 1 and len(rest) == p and pat[-1]["rec"] and rest[:-1] == pat[:-1] and (
                    rest[-1]["base"] == pat[-1]["base"] and not rest[-1]["rec"]):
                k, used, between = k + 1, used + p, pat[-1]["rec"]
                pat = [*pat[:-1], {**pat[-1], "rec": None}]
            if k > 1 and (best is None or used > best[0]):
                best = (used, pat, k, between)
        if best:
            used, pat, k, between = best
            pat = _attach_recoveries(pat)  # "(500 m 10K, r 1' / 400 m 5K, r 1' / …)"
            inner = _text(pat[0]) if len(pat) == 1 else "(" + " / ".join(_text(x) for x in pat) + ")"
            if len(pat) == 1 and pat[0].get("group"):
                inner = f"[{inner}]"
            out.append({"base": f"{k} × {inner}", "rec": between, "is_rec": False, "group": True})
            i += used
        else:
            out.append(items[i])
            i += 1
    return out


def _attach_recoveries(items: list[dict]) -> list[dict]:
    """Recovery alone attached to the effort before it: "500 m 10K, r 1'". Effort already
    followed by its recovery ("3 × 1 km 5K, r 2'"): an identical recovery is omitted, a different one stays separate."""
    out = []
    for item in items:
        prev = out[-1] if out else None
        if item["is_rec"] and prev and not prev["is_rec"] and not prev["rec"]:
            r = item["base"].removesuffix(" recup")
            if ", r " not in prev["base"]:
                out[-1] = {**prev, "rec": r}
                continue
            if prev["base"].endswith(f", r {r}"):
                continue
        out.append(item)
    return out


_PACE = re.compile(r"(\S+) @(\d+:\d\d-\d+:\d\d)")


def _first_paces_only(texts: list[str]) -> list[str]:
    """Pace written at the first occurrence of each intensity only (10K @3:26-3:35 then 10K)."""
    seen: set[str] = set()

    def strip(m: re.Match) -> str:
        if m.group(1) in seen:
            return m.group(1)
        seen.add(m.group(1))
        return m.group(0)

    return [_PACE.sub(strip, t) for t in texts]


def _chained(items: list[dict]) -> list[str]:
    """One line per repeated group; reps that do not repeat (pyramid, Michigan) chained on one line."""
    lines: list[str] = []
    for group, run in itertools.groupby(items, key=lambda item: bool(item["group"])):
        texts = [_text(item) for item in run]
        lines += texts if group else [" → ".join(texts)]
    return lines


def steps(workout: dict) -> list[dict]:
    """Steps of a plan workout in short notation (20' Base endur. @4:26-4:46, 10 × 400 m 5K, r 1'):
    label kept for the warm-up and cool-down only, repeated blocks grouped."""
    blocks = workout["blocks"]
    if not all("short" in blk for blk in blocks):  # workout already seen (old plan): full text
        return [{"label": blk.get("label"), "text": blk["text"], "note": blk.get("note")} for blk in blocks]
    head = blocks[:1] if blocks and blocks[0].get("label") in WARMUP_LABELS else []
    tail = blocks[-1:] if len(blocks) > 1 and blocks[-1].get("label") in WARMUP_LABELS else []
    body = blocks[len(head):len(blocks) - len(tail)]
    items = [{"base": blk["short"], "rec": None, "is_rec": blk["intensity"] == "recovery", "group": False}
             for blk in body]
    lines = _chained(_collapse(_attach_recoveries(_collapse(items))))
    labels = [WARMUP_LABELS[b["label"]] for b in head] + [None] * len(lines) + [WARMUP_LABELS[b["label"]] for b in tail]
    texts = _first_paces_only([b["short"] for b in head] + lines + [b["short"] for b in tail])
    out = [{"label": lab, "text": t, "note": None} for lab, t in zip(labels, texts, strict=True)]
    note = next((blk["note"] for blk in body if blk.get("note")), None)
    if note and len(out) > 1 + len(tail):
        out[-1 - len(tail)]["note"] = note
    return out


RECOVERY_NAMES = {"jog": "Recovery (jog)", "walk": "Recovery (walk)", "static": "Recovery (standing)"}


def _step(kind: str, title: str, seconds: float, metres: float, blk: dict | None = None) -> dict:
    """One step of the workout flow: time, estimated distance, and for an effort its intensity and pace."""
    node = {"type": kind, "title": title, "time_s": round(seconds), "km": round(metres / 1000, 2)}
    if blk is not None and blk.get("pace_fast_s") and blk["intensity"] != "recovery":
        node["pace"] = [blk["pace_fast_s"], blk["pace_slow_s"]]
    if blk is not None and blk.get("intensity_label"):
        node["intensity"] = blk["intensity_label"]
    return node


def flow(workout: dict) -> list[dict] | None:
    """Rendered workout as a flow of steps (workout detail, as on a watch): warm-up, efforts, recoveries,
    cool-down; reps and sets as `repeat` nodes ({"times", "children"}), the last recovery of a repeat
    skipped. None for a workout rendered before the flow existed (old plan)."""
    out: list[dict] = []
    for blk in workout.get("blocks", []):
        if "rep_s" not in blk and not blk.get("rpe"):
            return None
        label = blk.get("label")
        if label in WARMUP_LABELS:
            out.append(_step("warmup" if label == "Warm-up" else "cooldown", label, blk["total_s"], blk["total_m"], blk))
            continue
        if blk["intensity"] == "recovery":
            name = RECOVERY_NAMES.get(blk.get("recovery_kind") or "jog", "Recovery")
            out.append(_step("recovery", name, blk["total_s"], blk["total_m"]))
            continue
        if blk["intensity"] == "easy" or blk.get("rpe"):
            out.append(_step("easy", blk.get("intensity_label") or "Easy", blk["total_s"], blk["total_m"], blk))
            continue
        sets, reps = max(1, int(blk.get("sets") or 1)), max(1, int(blk.get("reps") or 1))
        work = _step("work", blk.get("intensity_label") or label or "Effort", blk["rep_s"], blk["rep_m"], blk)
        node = work
        if reps > 1:
            children = [work]
            if blk.get("rec_s") or blk.get("rec_m"):
                rec = RECOVERY_NAMES.get(blk.get("recovery_kind") or "jog", "Recovery")
                children.append(_step("recovery", rec, blk["rec_s"], blk["rec_m"]))
            node = {"type": "repeat", "times": reps, "children": children}
        if sets > 1:
            children = [node]
            if blk.get("set_rec_s"):
                children.append(_step("recovery", "Recovery between sets (jog)", blk["set_rec_s"], blk["set_rec_m"]))
            node = {"type": "repeat", "times": sets, "children": children}
        out.append(node)
    return out


def session_view(kind: str, workout: dict, vdot: float, race_intensity: str | None = None) -> dict:
    """Running workout, with its road bike equivalent; `race_intensity`: adds the km at
    race pace (`rp_km`, short road races)."""
    view = {
        "kind": kind,
        "id": workout["id"],
        "name": workout["name"],
        "category": workout["category"],
        "total_text": workout["total_text"],
        "total_km": workout["total_km"],
        "work_km": workout.get("work_km", 0.0),
        "total_s": workout["total_s"],
        "mp_km": mp_km(workout),
        "description": workout["description"],
        "steps": steps(workout),
        "flow": flow(workout),
        "bike": bike_alternative(workout, vdot, endurance_only=kind in ("E", "L")),
        "fit": fit_blocks(workout),
    }
    view["load_b"] = round(dosing.load_index(workout, vdot), 1)  # load index B, min-eq
    view["load_b_quality"] = round(dosing.load_index(workout, vdot, quality_only=True), 1)
    if workout.get("structure"):
        view["structure"] = workout["structure"]  # dosed variant (app.plan.dosing)
    if workout.get("work_share"):
        view["work_share"] = workout["work_share"]  # atypical share of work (alternatives sized on it)
    if workout.get("selection"):
        view["selection"] = workout["selection"]  # why it was picked (Rotation.pick)
    if race_intensity:
        view["rp_km"] = pace_km(workout, race_intensity)
    return view


def bike_view(workout: dict, vdot: float) -> dict:
    """Easy run replaced by cycling; the running version remains offered as an alternative."""
    bike = bike_alternative(workout, vdot, endurance_only=True)
    return {
        "kind": "V",
        "id": f"bike-{workout['id']}",
        "name": bike["name"],
        "total_text": bike["total_text"],
        "total_km": 0,
        "total_s": bike["total_s"],
        "description": "Endurance ride instead of the easy run: same aerobic stimulus, without impact.",
        "steps": bike["steps"],
        "run": {"name": workout["name"], "total_text": workout["total_text"], "steps": steps(workout)},
    }


def _easy_minutes(km: float, vdot: float, max_km: float | None = None, min_minutes: int = 20) -> int:
    """Duration (multiple of 5 min) of an easy run of `km`; without exceeding `max_km` (rounded down)."""
    base = render_workout(LIBRARY_BY_ID["easy-45"], vdot)
    pace_s = base["total_s"] / max(base["total_km"], 0.1)
    minutes = max(round(km * pace_s / 60 / 5) * 5, min_minutes)
    if max_km is not None:
        while minutes > min_minutes and minutes * 60 / pace_s > max_km:
            minutes -= 5
    return minutes


def strides_run(max_km: float, vdot: float) -> dict:
    """Easy run + strides, easy run shortened if needed to fit within `max_km`."""
    src = LIBRARY_BY_ID["easy-strides"]
    strides_km = render_workout({**src, "blocks": src["blocks"][1:]}, vdot)["total_km"]
    full = src["blocks"][0]["duration_s"] // 60
    minutes = min(_easy_minutes(max(max_km - strides_km, 0), vdot, max_km - strides_km), full)
    return render_workout({**src, "blocks": [{**src["blocks"][0], "duration_s": minutes * 60}, *src["blocks"][1:]]}, vdot)


# Easy runs by function (see app.plan.easy_runs), by feel (RPE): endurance pace varies too much
# from one runner to another (MAS 21: "theoretical" base endurance at 15 km/h, rarely run that way). The distance
# is given, the time estimated from the % MAS range of the associated intensity.
# (RPE, estimation intensity, description, blocks added after the easy run)
EASY_ROLES = {
    "recovery": ("1-2", "recovery",
                 "Very easy and short, the day after a hard workout: restarts circulation without adding "
                 "load. By feel, even if it means walking on the hills.", []),
    "assimilation": ("1-2", "easy_low",
                     "Easy, by feel: absorbs the load of the neighbouring workouts without adding fatigue.", []),
    "development": ("3-4", "easy",
                    "Longer, away from quality workouts: develops aerobic endurance. Comfortable "
                    "breathing, conversation possible.", []),
    "strides": ("1-2", "easy_low",
                "Easy run and a few short, relaxed strides: maintains the stride without metabolic "
                "cost, the day before a quality workout.",
                [b("repetition", reps=6, s=20, rec=60, kind="walk", label="Strides")]),
}
EASY_KM_STEP = 0.5  # easy-run distance rounded to the half kilometre


def role_easy_run(role: str, km: float, vdot: float, max_km: float | None = None, min_minutes: int = 20,
                  after_quality: bool = False, context: str | None = None) -> dict:
    """Easy run of a given function, by feel (RPE), adjusted to `km` (to the half kilometre, at least
    `min_minutes` estimated, without exceeding `max_km`). `after_quality`: day after a quality workout
    (very easy start). `context`: place in the week, at the start of the description."""
    rpe, intensity, description, extra_blocks = EASY_ROLES[role]
    if after_quality and role == "assimilation":
        description = ("Very easy, the day after a quality workout: absorbs the workout without adding "
                       "fatigue. First kilometres as a warm-up, even slower.")
    if context:
        description = f"{context}. {description}"
    pace_s = render_workout({"id": "x", "blocks": [b(intensity, m=1000, rpe=rpe)]}, vdot)["total_s"]
    extra_km = render_workout({"id": "x", "blocks": extra_blocks}, vdot)["total_km"] if extra_blocks else 0.0
    step = EASY_KM_STEP
    min_km = math.ceil(min_minutes * 60 / pace_s / step) * step
    run_km = max(round(max(km - extra_km, 0.0) / step) * step, min_km)
    if max_km is not None:
        while run_km - step >= min_km and run_km + extra_km > max_km + 1e-6:
            run_km -= step
    dist = f"{run_km:g} km"
    name = f"Easy run RPE {rpe}" + (" + strides" if extra_blocks else "")
    blocks = [b(intensity, m=run_km * 1000, rpe=rpe, label="Easy run"), *extra_blocks]
    workout = {"id": f"easy-{role}", "name": name, "category": "Endurance",
               "description": f"{description} {dist} by feel (RPE {rpe} out of 10).", "blocks": blocks}
    return render_workout(workout, vdot)


def week_totals(days_sessions) -> dict:
    """Planned km and time of a week (time rounded to 5 min); `days_sessions` = lists
    of workouts, one per day. Other sports (app.plan.other_sports) are shown, not counted."""
    sessions = [s for day in days_sessions for s in day if s["kind"] != "O"]
    return {
        "planned_km": round(sum(s.get("total_km", 0) for s in sessions)),
        "planned_time": fmt_duration(round(sum(s.get("total_s", 0) for s in sessions) / 300) * 300),
    }
