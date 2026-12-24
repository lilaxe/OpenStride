"""Alternatives of a quality workout or a long run (Plan tab, workout detail: "Alternatives").

Each quality workout and long run of a prep (base, build, specific block; neither in a recovery
week, nor during the taper or the race week, nor in a maintenance plan) carries up to MAX_ALTERNATIVES
workouts the athlete can swap it for, of a similar size and the same dominant stimulus:
- quality: a fartlek / mixed workout (library.MIX_SESSIONS for the category; failing that, the goal's
  mixed workouts) and other structures of the same category (other rep length, other pace pattern:
  5 x 2000 m <-> 10 x 1000 m <-> 3 x 10 min), each compared with the work target of the planned workout (km of
  work, warm-up, cool-down and recoveries excluded): one target for the day, whatever the workout chosen;
- long run: the same distance in other formats (steady, progressive, VT1 blocks, threshold blocks,
  brisk finish; app.plan.long_runs.alternative_variants).

Each alternative carries `swap`, the schedule change that puts it in place of the planned workout
(app.plan.overrides: `workout_id` for a quality workout, `long_variant` for a long run). After a swap
the day's workout keeps the list, the planned workout taking the place of the chosen one (`original`),
so that swapping back restores the plan.

Two rotations (one per kind of alternative) vary the proposals from week to week; they are chosen on
work volume, never on the category clock of the plan's own draw (app.plan.sessions.Rotation).
"""

from app.plan import long_runs as lr
from app.plan import sessions as ss
from app.plan import terrain as pt
from app.workouts.library import MIX_SESSIONS
from app.workouts.render import RacePace, render_workout

MAX_ALTERNATIVES = 3
VARIANT_ALTERNATIVES = 2  # other structures of the category, after the fartlek / mixed workout
LONG_LABELS = {"easy": "Steady", "progressive_aerobic": "Progressive", "aerobic_blocks": "VT1 blocks",
               "threshold_blocks": "Threshold blocks", "fast_finish": "Brisk finish"}
VARIANT_KM_TOLERANCE = 1.5  # other structures: within this many km of work of their target


def entry(kind: str, workout: dict, label: str, swap: dict, target_km: float, rules: list[str],
          metric: str = "work_km") -> dict:
    """Alternative as shown in the workout detail (no FIT export nor bike version: swap it first);
    `selection`: its `metric` against `target_km`, and the rules that chose it."""
    return {"kind": kind, "id": workout["id"], "name": workout["name"], "category": workout.get("category", ""),
            "label": label, "total_text": workout["total_text"], "total_km": workout["total_km"],
            "work_km": workout.get("work_km", 0.0),
            "total_s": workout["total_s"], "description": workout.get("description", ""),
            "steps": ss.steps(workout), "flow": ss.flow(workout), "swap": swap,
            "selection": ss.selection(workout, metric, target_km, rules)}


def original_entry(view: dict) -> dict:
    """The planned workout, offered back as an alternative after a swap (swap = restore the plan)."""
    return {**{k: view.get(k) for k in ("kind", "id", "name", "category", "total_text", "total_km", "work_km",
                                         "total_s", "description", "steps", "flow", "selection")},
            "label": "Planned", "original": True, "swap": None}


def after_swap(base: dict | None, chosen: dict) -> None:
    """`chosen` replaces `base` on its day: it carries the alternatives of `base`, `base` instead of itself."""
    if not base or not base.get("alternatives") or base["kind"] != chosen["kind"]:
        return
    others = [a for a in base["alternatives"] if a["id"] != chosen["id"]]
    chosen["alternatives"] = [original_entry(base), *others][:MAX_ALTERNATIVES]


class Alternatives:
    """Alternatives of the workouts of one plan (rotations kept across its weeks)."""

    def __init__(self, goal: str, level: str):
        self.goal, self.level = goal, level
        self.mix_rotation = ss.Rotation(alternate_categories=False)
        self.variant_rotation = ss.Rotation(alternate_categories=False)
        self._km: dict[tuple, float] = {}  # (workout id, vdot, race pace) -> rendered km of work
        self.day_means = None  # means of the day of the workout (app.plan.terrain); None: no constraint
        self.terrain_profile = None  # terrain profile of the plan (local climbs)

    def quality(self, view: dict, phase: str, vdot: float, race_pace: RacePace | None) -> list[dict]:
        """Fartlek / mixed workout, then other structures of the category, for a quality workout."""
        out: list[dict] = []
        # the target of the day's slot; without one (recovery week, race pace workout), the work of the planned workout
        share = ss.work_share(view)
        planned = view.get("selection") or {}
        goal_km = planned.get("size_km") or view.get("work_km", 0.0) / share or view["total_km"]
        target_km = planned["target"] if planned.get("size_km") and planned.get("target") else goal_km * share

        def same_target(workouts: list[dict]) -> list[dict]:
            return [{**w, "work_share": share} for w in workouts]  # a fartlek is not given a target of its own

        category = view.get("category", "")
        mixes = ss.mix_pool(self.goal, category) or ss.mix_pool_goal(self.goal)
        mixes = pt.keep_allowed([w for w in mixes if w["id"] != view["id"]], self.day_means, self.terrain_profile)
        mix = self.mix_rotation.pick(same_target(mixes), vdot, goal_km, race_pace=race_pace)
        if mix:
            out.append(entry("Q", mix, "Fartlek / mixed", {"kind": "Q", "workout_id": mix["id"]},
                             target_km,
                             ["same dominant stimulus as the planned workout, several paces",
                              "least used of these, then the closest to the target"]))
        taken = {view.get("structure") or view["id"]}
        cands = same_target(self._variants(category, phase, vdot))
        for _ in range(VARIANT_ALTERNATIVES):
            left = [w for w in cands if ss.Rotation.key(w) not in taken and w["id"] not in taken]
            left = self._near(left, vdot, goal_km, race_pace)
            w = self.variant_rotation.pick(left, vdot, goal_km, race_pace=race_pace)
            if not w:
                break
            taken.add(ss.Rotation.key(w))
            out.append(entry("Q", w, "Variant", {"kind": "Q", "workout_id": w["id"]}, target_km,
                             [f"same category ({category}), other structure",
                              f"within {VARIANT_KM_TOLERANCE:g} km of the target",
                              "least used structure, then the closest"]))
        return out[:MAX_ALTERNATIVES]

    def _variants(self, category: str, phase: str, vdot: float) -> list[dict]:
        """Workouts of the category for the phase; all prep phases if the phase offers a single structure."""
        if not category:
            return []
        for p in (phase, None):
            cands = pt.keep_allowed([w for w in ss.pool([category], self.goal, self.level, p, vdot=vdot)
                                     if w["id"] not in MIX_SESSIONS], self.day_means, self.terrain_profile)
            if len({ss.Rotation.key(w) for w in cands}) > 2:
                break
        return cands

    def long_run(self, view: dict, vdot: float, q_vdot: float, race_pace: RacePace | None) -> list[dict]:
        """The same distance in other formats, for a long run (none for a trail one: set by its km and its D+, easy)."""
        km = view["total_km"]
        if km < lr.VARIETY_MIN_KM or view.get("trail_hours"):
            return []
        current = (view.get("long_spec") or {}).get("variant", "easy")
        out: list[dict] = []
        for variant in lr.alternative_variants(self.goal, self.level):
            if variant == current:
                continue
            w = lr.render_variant(self.goal, lr.variant_run(self.goal, km, variant, self.level), vdot, q_vdot, race_pace)
            if w is None:
                continue
            out.append(entry("L", w, LONG_LABELS.get(variant, "Other format"), {"kind": "L", "long_variant": variant}, km,
                             ["same distance as the planned long run, other format"], metric="total_km"))
            if len(out) == MAX_ALTERNATIVES:
                break
        return out


    def _near(self, cands: list[dict], vdot: float, goal_km: float, race_pace: RacePace | None) -> list[dict]:
        """Per structure, its variant closest to its work target (size `goal_km`), kept if within
        VARIANT_KM_TOLERANCE km of work of it."""
        pace = (race_pace.intensity, race_pace.pace_s) if race_pace else None
        best: dict[str, tuple[float, dict]] = {}
        for w in cands:
            k = (w["id"], vdot, pace)
            if k not in self._km:
                self._km[k] = render_workout(w, vdot, race_pace)["work_km"]
            gap = abs(self._km[k] - ss.work_target(goal_km, w))
            key = ss.Rotation.key(w)
            if key not in best or gap < best[key][0]:
                best[key] = (gap, w)
        return [w for g, w in best.values() if g <= VARIANT_KM_TOLERANCE]
