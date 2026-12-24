"""Quality workouts of each week of a plan: which workout, how long, whether a 2nd or a 3rd one fits (app.plan.generator).
"""

from app.plan import (
    dosing,
    load_channels as lc,
    maintenance as mt,
    needs,
    pace_ramp,
    sessions as ss,
    terrain as pt,
    trail_content as tc,
    tuning,
)
from app.plan.periodization import BASE, DEVELOPMENT, MAINTENANCE, SPECIFIC, TAPER, quality_table, specific_start
from app.plan.road_goals import RoadGoal
from app.plan.trail_goals import is_trail_goal
from app.season.frames import WeekFrame
from app.workouts.library import SHORT_MAS
from app.workouts.render import RacePace

QUALITY_MIN_KM = 9.0  # a quality workout is rarely shorter (warm-up included)
# Below this weekly volume, a single quality workout: the 2nd becomes an easy run again (80/20).
Q2_MIN_WEEKLY_KM = 35
QUALITY_SHARE = 0.2  # target share of volume per quality workout (warm-up included)
# Marathon, specific block: km at marathon pace targeted in the weekday workout (Q1), from the
# 1st to the last load week (8 km to 12 km: 8 km tempo, 4 × 3 km, 6 × 2 km), Hansons
# tempos of 5 to 8 mi. With the MP long runs, the total of the last 10 weeks stays
# within the range of published plans (~1.2 × the peak; Arphysio 3h00 ≈ 1.0, Hansons 1.3-1.4,
# Pfitzinger 0.3-0.5: research notes: marathon pace volume of published plans).
MP_MIDWEEK_KM = (8, 12)
MP_TAPER_MIDWEEK_KM = 12  # 1st taper week (D-20 to D-14)
# Low volume: the weekday MP workout does not exceed ~30 % of the week, warm-up and
# cool-down (~5 km) included; at least MP_MIDWEEK_MIN_KM at MP (3 × 2 km).
MP_MIDWEEK_SHARE, MP_MIDWEEK_OVERHEAD_KM, MP_MIDWEEK_MIN_KM = 0.3, 5.0, 6.0
# Marathon: a single MP workout per week. The week the long run contains MP
# (one in two in the specific block, McMillan), the weekday workout is a threshold one and the 2nd quality
# becomes an easy run again (Pfitzinger: threshold + MP long run; the other week, MP workout + threshold + easy
# long run). Total MP over the last 10 weeks ~110-130 km (see meta.MP_TARGET_KM).
# Budget of the quality workouts of a load week (warm-up included): the volume minus
# the long run and a minimal easy run per template easy run (requested frequency held), at most
# QUALITY_MAX_SHARE of volume (Pfitzinger, Daniels: ~30-40 % of volume in the key workouts).
QUALITY_MAX_SHARE = 0.4
# Specific block, gap to close (pace_ramp dose): share of volume allowed to the quality workouts
# raised by this value at the maximum dose, so that the 2nd race-pace workout is not cut short.
QUALITY_DOSE_EXTRA_SHARE = 0.1
# Short road races: race-pace workout at most 1 km above the targeted km (low volume)
RP_MAX_OVER_KM = 1.0
TAPER_LAST_MP_SESSION = "mp-40min"  # week D-13 to D-7: last long MP workout (D-12)
# 3rd quality workout ("3 quality workouts" setting): minimum week volume (as a multiple
# of the 2nd quality threshold) and extra share of quality volume (QUALITY_MAX_SHARE + this one)
Q3_MIN_WEEKLY_FACTOR = 1.15
Q3_EXTRA_SHARE = 0.08  # quality budget widened to keep room for the 3rd
# Marathon and half: speed is maintained until the taper. In the specific block, a 2nd quality
# workout in SPECIFIC_SPEED_EVERY is a MAS workout instead of threshold (French plans: "a MAS workout every
# 15 days in the specific phase"; Daniels: I/R every ~2 weeks; Pfitzinger: VO2max
# 5 × 1000-1200 m until the taper; L'Equipe 3h00 plan: MAS until D-10).
SPEED_GOALS = ("marathon", "half")
SPEED_CATEGORIES = ["VO2max / MAS"]
# Week with a single quality workout (setting, recovery week, low volume, 3 runs): 0 = the workout is drawn
# from the Q1 categories of the phase only (the Tuning table is followed as shown); 1 = it alternates with
# the Q2 family (French 3-workout plans: base / build Q1 + Q2 categories, specific block race pace one
# week in two, base fallback of the marathon / half on hill sprints / strides).
SINGLE_QUALITY_ALTERNATE = 0
SPECIFIC_SPEED_EVERY = 2
# 10 km: short MAS reps all weeks until this position of build + specific, every other week until the next, then none
SHORT_MAS_FULL_UNTIL, SHORT_MAS_NONE_FROM = 0.35, 0.7
# 10 km: same MAS / threshold alternation in the specific block (road_goals.QUALITY_10K; without it, the
# rotation always takes the least used category: MAS every week, no more threshold)
SPECIFIC_ALTERNATE_GOALS = (*SPEED_GOALS, "10k")
# Preps (not maintenance): the 2nd quality workout may exceed the rest of the week's budget by at most
# Q2_OVER_KM, taken from the easy runs (otherwise it is always the shortest of the pool, e.g. the same
# 4 × 4 min every week; long MAS workouts are ~5 km of effort and 12-13 km in total, the difference
# coming from the warm-up and recoveries).
Q2_OVER_KM = 2.0


def _steady(categories: list[str]) -> list[str]:
    """Categories without the speed ones (SPEED_CATEGORIES), all of them if nothing else remains."""
    return [c for c in categories if c not in SPEED_CATEGORIES] or list(categories)


def _volume_bounded_mp(km: float, target: float) -> float:
    return max(min(km, MP_MIDWEEK_SHARE * target - MP_MIDWEEK_OVERHEAD_KM), MP_MIDWEEK_MIN_KM)


class WeekSessions:
    """Choice of the quality workouts of a week (rotation shared by the whole plan).

    Short road race (`road`): in the specific block, the weekday workout is a race-pace
    workout whose km at that pace rise from the start to the end of the block (bounds according to the level
    `level_vdot`, at most a share of volume); a week with a single quality (setting, template,
    recovery week, low volume) draws from the Q1 categories only, unless `single_quality_alternate`
    (then base / build alternate between the two workout families of the phase, and the specific
    block has race pace one week in two, the last load week included); test race week: lightest workout, no 2nd quality; week whose
    long run finishes at race pace (`long_race_pace_weeks`, half): it counts as a
    quality workout, no 2nd quality and weekday workout at threshold; half: last dated
    race-pace workout at D-10.

    Marathon: week whose long run contains MP (`long_mp_weeks`): weekday workout
    at threshold, no 2nd quality (a single MP workout per week).
    Load week: quality workouts within the week's budget (`budget`, see
    QUALITY_MAX_SHARE), the 2nd becomes an easy run again if it does not allow it."""

    def __init__(self, goal: str, level: str, frames: list[WeekFrame], race_pace: RacePace | None,
                 road: RoadGoal | None = None, level_vdot: float | None = None, template: dict | None = None,
                 long_race_pace_weeks: set[int] | None = None, long_mp_weeks: set[int] | None = None):
        self.goal, self.level, self.race_pace = goal, level, race_pace
        self.road, self.level_vdot = road, level_vdot
        self.long_rp = long_race_pace_weeks or set()
        self.long_mp = long_mp_weeks or set()
        self.day_means = None  # means of the day being filled (app.plan.terrain); None: no terrain constraint
        self.terrain_profile = None  # terrain profile of the plan (local climbs, app.plan.terrain)
        self.week_km = 0.0  # volume of the week being built
        self.mp_scale = 1.0  # MP km scaled to the plan volume (see MP_REF_PEAK_KM)
        self.rp_dose = 0.0  # race-pace dose according to the gap to close (see app.plan.pace_ramp)
        self.rotation = ss.Rotation()
        if is_trail_goal(goal):
            self.rotation.size = lambda w: pt.workout_effort(w, self.day_means, self.terrain_profile)
            self.rotation.unit = "km-effort"
        self.set_template(template)
        self.spec_q2 = 0  # 2nd workouts of the specific block already chosen (MAS / threshold alternation)
        self.dev_q1 = 0  # 1st build workouts already chosen (race pace one in N)
        self.frames = frames
        self.big_descent = lc.big_descent_weeks(goal, frames) if is_trail_goal(goal) else set()
        self.last_descent: int | None = None  # trail: week of the last descent session (app.plan.trail_content)
        self.spec_start = specific_start(frames)
        self.last_build = max((f.index for f in frames if f.taper_step is None), default=0)

    def set_template(self, template: dict | None) -> None:
        """Settings that depend on the number of runs of the week (template); called each
        week when the number of workouts changes during the plan (`runs_changes`)."""
        road = self.road
        self.has_q2 = "Q2" in (template or {}).values()
        # 2nd quality thresholds: those of the short road race (low volume possible), otherwise the marathon's
        runs = len(template or {})
        low = bool(road and road.low_runs_two_quality(runs))  # short road race with 3 runs
        self.q2_min_km = road.q2_min_weekly_km if low else tuning.get("q2_min_weekly_km")
        self.q_min_km = road.quality_min_km if low else QUALITY_MIN_KM
        self.q_share = road.quality_share(runs, tuning.get("quality_share")) if road else tuning.get("quality_share")
        self.rp_share = road.race_pace_share_for(runs) if road else 0.0
        self.n_extra = 0  # 3rd quality this week: one more place kept in the budget

    def size(self, workout: dict | None) -> float:
        """Km a quality workout takes in the week: its km, in a trail plan its km-effort with the means of the day."""
        return self.rotation.size(workout) if workout else 0.0

    def _pool(self, categories: list[str], phase: str | None, frame: WeekFrame | None = None,
              slot: str = "Q1") -> list[dict]:
        if phase == MAINTENANCE and categories and categories[0] in mt.TYPES:  # chosen types (app.plan.maintenance)
            found = mt.pool(categories, self.goal, self.level, self.week_km)
            return (pt.keep_allowed(found, self.day_means, self.terrain_profile)
                    or mt.pool(["threshold"], self.goal, self.level, self.week_km))
        found = ss.pool(categories, self.goal, self.level, None if phase == MAINTENANCE else phase,
                        window_of=self._dose_window(phase, frame))
        # workouts the day's means and local climbs allow (V2-4.2, V2-4.7); none: threshold instead
        allowed = pt.keep_allowed(found, self.day_means, self.terrain_profile)
        if found and not allowed and categories != ["Threshold"]:  # threshold of the phase, else of any phase
            return self._pool(["Threshold"], phase, frame, slot) or ss.pool(["Threshold"], self.goal, self.level)
        if is_trail_goal(self.goal) and phase != MAINTENANCE:  # trail structures of the phase / slot (app.plan.trail_content)
            allowed = tc.filter_hills(allowed, tc.hills_domains(self.goal, frame, slot, self.big_descent, self.last_descent))
        if self._long_reps_only(phase, frame):
            return [w for w in allowed if w["id"] not in SHORT_MAS and w.get("domain") != "mas_short"] or allowed
        return allowed

    def _dose_window(self, phase: str | None, frame: WeekFrame | None):
        """Doses allowed this week per structure; None: all (maintenance; test and taper weeks keep their lightest workout)."""
        if frame is None or phase == MAINTENANCE or frame.test or frame.taper_step is not None:
            return None
        progress, factor = needs.week_progress(frame, self.frames), needs.dose_factor(frame)
        return lambda structure: needs.dose_window(structure, self.level, progress, factor)

    def _long_reps_only(self, phase: str | None, frame: WeekFrame | None) -> bool:
        """Short MAS in base, long repetitions afterwards (400 m then 1000 m)."""
        if phase not in (DEVELOPMENT, SPECIFIC):
            return False
        return self.goal in SPEED_GOALS or (self.goal == "10k" and frame is not None and not self._short_mas_allowed(frame))

    def _short_mas_allowed(self, frame: WeekFrame) -> bool:
        """10 km: short MAS reps fade out as the race gets closer (speed is developed early, race
        pace takes over): all weeks in the first part of build + specific, every other week in the
        middle, none at the end (SHORT_MAS_FULL_UNTIL / SHORT_MAS_NONE_FROM)."""
        span = [f.index for f in self.frames if f.phase in (DEVELOPMENT, SPECIFIC) and f.taper_step is None]
        if len(span) < 2 or frame.index not in span:
            return True
        position = (frame.index - span[0]) / (span[-1] - span[0])
        if position < SHORT_MAS_FULL_UNTIL:
            return True
        return position < SHORT_MAS_NONE_FROM and frame.index % 2 == 0

    def _midweek_mp_km(self, g: int, target: float) -> float:
        """MP km targeted in the weekday workout of the specific block (marathon), bounded by the
        week's volume."""
        lo, hi = MP_MIDWEEK_KM
        span = max(self.last_build - self.spec_start, 1)
        km = lo + (hi - lo) * min(max((g - self.spec_start) / span, 0.0), 1.0)
        return _volume_bounded_mp(km * self.mp_scale, target)

    def _race_pace_km(self, g: int, target: float) -> float:
        """Race-pace km targeted in the specific workout of week `g` (short road
        race), bounded by the week's volume."""
        lo, hi = self.road.race_pace_session_km(self.level_vdot)
        lo = pace_ramp.raised_lo(lo, hi, self.rp_dose)  # gap to close: start of block raised
        span = max(self.last_build - self.spec_start, 1)
        km = lo + (hi - lo) * min(max((g - self.spec_start) / span, 0.0), 1.0)
        return max(min(km, self.rp_share * target), self.road.race_pace_min_km)

    def _rp_pick(self, cands: list[dict], q_vdot: float, km: float, cap: float | None = None) -> dict | None:
        """Race-pace workout closest to `km` (without exceeding it by more than
        RP_MAX_OVER_KM if possible: low volume; at most `cap` km in total)."""
        return self.rotation.pick(cands, q_vdot, km, metric="rp_km", race_pace=self.race_pace,
                                  race_intensity=self.road.race_intensity, max_over=RP_MAX_OVER_KM, max_km=cap)

    def single_quality(self, f: WeekFrame, target: float) -> bool:
        """Week without a 2nd quality workout (template, recovery week, low volume)."""
        return not self.has_q2 or f.recovery or target < self.q2_min_km

    def taper_quality(self, q_vdot: float, target: float = 0.0) -> dict | None:
        """Last quality workout (D-12): 40 min at MP for the marathon; half (D-10): half-pace
        workout at the start-of-block volume; otherwise the lightest specific workout."""
        if self.goal == "marathon":
            return ss.by_id(TAPER_LAST_MP_SESSION, q_vdot, self.race_pace)
        if self.road and self.road.taper_race_pace:
            lo, _ = self.road.race_pace_session_km(self.level_vdot)
            km = max(min(lo, self.rp_share * target), self.road.race_pace_min_km)
            return self._rp_pick(self._pool(quality_table(self.goal, TAPER)[0], TAPER), q_vdot, km)
        return self.rotation.pick(self._pool(quality_table(self.goal, TAPER)[0], "taper"), q_vdot, shortest=True,
                                  race_pace=self.race_pace)

    def has_two_quality(self, f: WeekFrame, quality: tuple, target: float, budget: float | None) -> bool:
        """The week will have a 2nd quality workout (template, week, volume and budget)."""
        if not self.has_q2 or f.recovery or f.test or f.index in self.long_rp or not quality[1]:
            return False
        if self.goal == "marathon" and f.index in self.long_mp:
            return False
        return target >= self.q2_min_km and (budget is None or budget >= 2 * self.q_min_km)

    def q1(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float,
           budget: float | None = None, free: float | None = None) -> dict | None:
        """Weekday quality workout; `budget`: quality km of the week (a place kept
        for the 2nd workout if there is one); `free`: km left by the long run and the
        minimal easy runs."""
        cap = budget
        if budget is not None and self.has_two_quality(f, quality, target, budget):
            cap = budget - self.q_min_km * (1 + self.n_extra)
            if f.phase == BASE and self.goal in SPEED_GOALS and free is not None:
                # marathon / half in base: the 2nd workout is an easy run with hill sprints or
                # strides, the kept place is taken from the free km (short MAS in 1st)
                cap = max(cap, min(budget, free - self.q_min_km))
        w = self._q1(f, quality, target, q_vdot, cap)
        if (w and f.phase == BASE and self.goal in SPEED_GOALS
                and (f.recovery or f.test or (cap is not None and self.size(w) > cap + ss.BUDGET_TOLERANCE_KM))):
            # recovery week or low volume (no MAS workout fits): the shortest workout of the Q1
            # categories; with the alternation setting, hill sprints / strides of the Q2 family
            fallback = quality[1] if self.alternate() and quality[1] else quality[0]
            self.rotation.unuse(w)
            w = self.rotation.pick(self._pool(fallback, f.phase, f), q_vdot, shortest=True,
                                   race_pace=self.race_pace)
        return w

    @staticmethod
    def alternate() -> bool:
        """Single-quality weeks alternate with the Q2 family (setting, see SINGLE_QUALITY_ALTERNATE)."""
        return bool(tuning.get("single_quality_alternate"))

    def _q1(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float, cap: float | None) -> dict | None:
        marathon = self.goal == "marathon"
        categories = quality[0]
        if self.road and f.phase in (BASE, DEVELOPMENT) and self.single_quality(f, target) and self.alternate():
            categories = list(dict.fromkeys([*quality[0], *quality[1]]))
        cands = dosing.within_weekly_cap(self._pool(categories, f.phase, f), target, q_vdot)
        light = f.recovery or f.taper_step is not None
        if quality[1] and self._race_pace_in_long(f):
            # the long run carries the week's race pace: weekday workout at threshold
            # (Q2 family without its speed part, see SPECIFIC_SPEED_EVERY)
            return self.rotation.pick(self._pool(_steady(quality[1]), f.phase, f), q_vdot, target * self.q_share,
                                      shortest=light, race_pace=self.race_pace, max_km=cap)
        if marathon and f.taper_step is not None:
            return self.rotation.pick(cands, q_vdot, _volume_bounded_mp(MP_TAPER_MIDWEEK_KM * self.mp_scale, target),
                                      metric="mp_km", race_pace=self.race_pace)
        if light or f.test:
            # taper of the shorter distances, recovery or test race week: lightest workout of the pool
            return self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        if marathon and f.phase == SPECIFIC:
            return self.rotation.pick(cands, q_vdot, self._midweek_mp_km(f.index, target), metric="mp_km",
                                      race_pace=self.race_pace, max_km=cap)
        if self.road and (f.phase == SPECIFIC or (f.phase == DEVELOPMENT and "Race pace" in quality[0])):
            w = self._road_race_pace(f, quality, cands, target, q_vdot, cap)
            if w or f.phase == SPECIFIC:
                return w
        share = self.q_share * (mt.dose(self.frames, f.index) if f.phase == MAINTENANCE else 1.0)
        return self.rotation.pick(cands, q_vdot, target * share, race_pace=self.race_pace, max_km=cap)

    def _race_pace_in_long(self, f: WeekFrame) -> bool:
        """The long run of the week has km at race pace."""
        return ((self.goal == "marathon" and f.index in self.long_mp)
                or bool(self.road and f.phase == SPECIFIC and f.index in self.long_rp))

    def _road_race_pace(self, f: WeekFrame, quality: tuple, cands: list[dict], target: float, q_vdot: float,
                        cap: float | None) -> dict | None:
        """Race-pace workout of a short road race: development, then specific block."""
        if f.phase == DEVELOPMENT:
            return self._development_race_pace(q_vdot, target, cap)
        if self.single_quality(f, target) and self.alternate() and (self.last_build - f.index) % 2 == 1 and quality[1]:
            # a single quality: race pace one week in two (the last load week
            # included), the other family of the phase in between (French 3-workout plans)
            return self.rotation.pick(self._pool(quality[1], f.phase, f), q_vdot, target * self.q_share,
                                      race_pace=self.race_pace, max_km=cap)
        return self._rp_pick(cands, q_vdot, self._race_pace_km(f.index, target), cap)

    def _development_race_pace(self, q_vdot: float, target: float, cap: float | None) -> dict | None:
        """Build load week (5 / 10 km; half if the gap to close is large): one
        in `development_race_pace_every` (see pace_ramp.development_every), race-pace
        workout at the start-of-block volume (road_goals, not raised: short blocks); None otherwise."""
        every = pace_ramp.development_every(self.road.development_race_pace_every, self.rp_dose)
        if not every:
            return None
        self.dev_q1 += 1
        if self.dev_q1 % every:
            return None
        lo, _ = self.road.race_pace_session_km(self.level_vdot)
        km = max(min(lo, self.rp_share * target), self.road.race_pace_min_km)
        # race-pace workouts drawn from the specific block pool (the library reserves them for that block)
        return self._rp_pick(self._pool(quality_table(self.goal, SPECIFIC)[0], SPECIFIC), q_vdot, km, cap)

    def q3(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float,
           budget: float | None, free: float | None, used_km: float,
           used: list[dict | None]) -> tuple[str, dict] | None:
        """(type, workout) of the 3rd quality workout (setting), or None if the volume or the budget
        does not allow it (it becomes an easy run again). Drawn from the Q1 and Q2 categories of the
        phase, preferably a category the week does not have yet; `used_km` / `used`: quality km and
        workouts already placed (no two workouts of the same format); `free`: km left for qualities by
        the long run and a minimal easy run per remaining easy run."""
        if f.taper_step is not None or f.race_week or not self.has_two_quality(f, quality, target, budget):
            return None
        if target < Q3_MIN_WEEKLY_FACTOR * self.q2_min_km:
            return None
        both = list(dict.fromkeys([*quality[0], *quality[1]]))
        taken = {w.get("category") for w in used if w}
        cands = self._pool(both, f.phase, f)
        cands = [w for w in cands if w.get("category") not in taken] or cands
        shapes = {shape for w in used if w and (shape := ss.main_rep(w))}
        cands = [w for w in cands if ss.main_rep(w) not in shapes] or cands
        # the shortest of the family (hills, speed, fartlek...): the two other qualities have
        # already taken the budget; the week's volume is kept, the easy runs get shorter
        w = self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        if w and free is not None and used_km + self.size(w) > free:
            self.rotation.unuse(w)  # no room for it this week: an easy run
            return None
        return ("Q", w) if w else None

    def _no_q2(self, f: WeekFrame, quality: tuple, target: float, budget: float | None) -> bool:
        """No 2nd quality workout this week (recovery, test race, race pace in the long run, low volume or budget)."""
        if f.recovery or f.test or f.index in self.long_rp or not quality[1] or target < self.q2_min_km:
            return True
        if not self.has_q2 or (self.goal == "marathon" and f.index in self.long_mp):
            return True
        return budget is not None and not self.has_two_quality(f, quality, target, budget)

    def _q2_categories(self, f: WeekFrame, families: list[str]) -> list[str]:
        """Specific block with speed and steady categories in Q2 (Tuning table): speed 1 in N, steady in between;
        a Q2 cell without speed (or speed only) is followed as it is."""
        speed = [c for c in families if c in SPEED_CATEGORIES]
        if (f.phase != SPECIFIC or f.taper_step is not None or self.goal not in SPECIFIC_ALTERNATE_GOALS
                or not speed or len(speed) == len(families)):
            return families
        turn = self.spec_q2 % int(tuning.get("specific_speed_every"))
        self.spec_q2 += 1
        return _steady(families) if turn else speed

    def q2(self, f: WeekFrame, quality: tuple, target: float, q_vdot: float,
           budget: float | None = None, q1_km: float = 0.0, free: float | None = None,
           q1: dict | None = None) -> tuple[str, dict] | None:
        """(type, workout) of the 2nd quality workout, or None (also in a test race week,
        or if the quality budget does not allow it: it becomes an easy run again). `q1`: 1st workout
        of the week; a workout with the same rep format is discarded if others remain."""
        if self._no_q2(f, quality, target, budget):
            return None
        cands = dosing.within_weekly_cap(self._pool(self._q2_categories(f, quality[1]), f.phase, f, slot="Q2"), target, q_vdot)
        if q1 and (shape := ss.main_rep(q1)):
            # no two workouts of the same format in the week (5 × 1000 m at 5 km pace then at I pace)
            cands = [w for w in cands if ss.main_rep(w) != shape] or cands
        if f.taper_step is not None:
            w = self.rotation.pick(cands, q_vdot, shortest=True, race_pace=self.race_pace)
        else:
            cap = None if budget is None else max(budget - q1_km - self.q_min_km * self.n_extra, self.q_min_km)
            if cap is not None and free is not None and f.phase != MAINTENANCE:
                cap = max(cap, min(cap + Q2_OVER_KM, free - q1_km))
            w = self.rotation.pick(cands, q_vdot, target * self.q_share, race_pace=self.race_pace, max_km=cap)
        if w and w.get("domain") == tc.DESCENT:
            self.last_descent = f.index
        return ("Q", w) if w else None


tuning.provide({
    "quality_share": QUALITY_SHARE,
    "quality_max_share": QUALITY_MAX_SHARE,
    "q2_min_weekly_km": Q2_MIN_WEEKLY_KM,
    "specific_speed_every": SPECIFIC_SPEED_EVERY,
    "single_quality_alternate": SINGLE_QUALITY_ALTERNATE,
})
