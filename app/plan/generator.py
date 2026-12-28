"""Preparation plan towards a race, week by week.

Assembles separate building blocks:
- skeleton (phases proportional to the duration, recovery weeks, taper, test races):
  app.plan.periodization ;
- weekly volume (peak according to ambition and history, ramp, adaptation): app.plan.volume;
- volumes and long runs of the whole prep, limits of a week: app.plan.trajectory;
- quality workouts of each week: app.plan.week_sessions; dated workouts, test races: app.plan.race_calendar;
- long runs (safe distance, marathon pace): app.plan.long_runs;
- quality workouts, pace reminders, test races: app.plan.sessions (library
  app.workouts.library, paces recomputed via app.workouts.render);
- strength and cycling: app.plan.placement; numerical summary: app.plan.meta.

5 km / 10 km / half: their own rules (duration, peak according to level and number of runs,
long runs, progressive race-pace workouts, taper, last days, test
races) come from one table per goal, app.plan.road_goals; the marathon keeps the
constants of this module and of the modules above.

Without a race (`race=None`), fitness maintenance plan: 4-week cycle at stable
volume (3 normal + 1 recovery, aligned on the calendar), the chosen workout types in turn
and a long run when the volume allows it (app.plan.maintenance). `maintenance_focus` (app.plan.maintenance_focus)
steers it towards what is missing: the quality type not trained recently first, a single
quality per week if easy volume is lacking.

Frozen trajectory: a plan towards a race returns its `trajectory` (volumes and long runs
planned for the whole prep). A saved plan (app.plan.saved) keeps it and passes it back at
each recomputation: the planned progression is held, only a downward adaptation is
possible (volume.adapt_volumes, long-run safety rule). An unsaved plan
is recomputed at each opening from recent volume.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.fitness.vdot import compute_vdot, race_time_s, mas_kmh
from app.plan import effort as ef
from app.plan import interruption as ir
from app.plan import season_dose as sd
from app.plan import season_races as sr
from app.plan import terrain as pt
from app.plan import maintenance as mt
from app.plan import urban
from app.plan.alternatives import Alternatives
from app.fitness import endurance as en
from app.plan import pace_ramp
from app.plan import sessions as ss
from app.plan.meta import plan_meta
from app.plan.periodization import (
    BASE,
    DEVELOPMENT,
    MAINTENANCE,
    SPECIFIC,
    quality_table,
    specific_start,
)
from app.season.frames import WeekFrame, race_week_stub
from app.season.model import SeasonRace
from app.plan import tuning
from app.plan import load_channels as lc
from app.plan import trail_content as tc
from app.plan import trail_long as tl
from app.plan.trail_goals import TRAIL_GOALS, easy_kmh, is_trail_goal
from app.plan.goal_profile import plan_profile
from app.plan.road_goals import road_goal
from app.plan.volume import MIN_START_KM
from app.plan import easy_runs as er
from app.plan.week_layout import adjacent_hard, custom_template
from app.plan.race_calendar import RaceCalendar
from app.plan.trajectory import (
    LOW_WEEK_KM,
    MIN_EASY_KM,
    easy_floor_km,
    easy_share_without_long,
    forced_recovery,
    long_runs_and_volumes,
    volume_trajectory,
    without_long,
)
from app.plan.week_sessions import QUALITY_DOSE_EXTRA_SHARE, QUALITY_MIN_KM, WeekSessions
from app.workouts.intensities import estimation_pace_s
from app.workouts.render import RacePace
from app.plan.build_week import (
    WeekCarry,
    WeekWork,
    drop_quality_slots,
    fill_easy_runs,
    week_record,
    adjust_effect,
)
from app.plan.build_sessions import SessionPlacement
from app.plan.build_overlays import WeekOverlays

MARATHON_KM = 42.195

# Running days according to the number of runs per week: Q1 / Q2 = quality, L = long,
# E = easy run (T = test race, instead of the long run). 7 runs: short road races
# only (road_goals.max_runs); the marathon stops at 6.
WEEK_TEMPLATES = {
    2: {2: "Q1", 6: "L"},
    3: {1: "Q1", 3: "E", 6: "L"},
    4: {1: "Q1", 2: "E", 4: "Q2", 6: "L"},
    5: {0: "E", 1: "Q1", 3: "Q2", 4: "E", 6: "L"},
    6: {0: "E", 1: "Q1", 2: "E", 3: "Q2", 5: "E", 6: "L"},
    7: {0: "E", 1: "Q1", 2: "E", 3: "Q2", 4: "E", 5: "E", 6: "L"},
}
# Short road races with 3 runs: quality, 2nd quality, long run (road_goals.two_quality_low_runs)
ROAD_TEMPLATE_3 = {1: "Q1", 3: "Q2", 6: "L"}
EASY_NO_LONG_MIN = 80  # week without a long run: longest easy run (min), so that it does not become one
MAINTENANCE_WEEKS = 4
# Tuning parameters replaced by the road goal table in a week with 3 runs and 2 qualities (road_goals:
# q2_min_weekly_km, quality_share_low_runs, quality_max_share_low_runs): listed in the plan when tuned
LOW_RUNS_ROAD_KEYS = ("q2_min_weekly_km", "quality_share", "quality_max_share")


# Road goals the plan picker offers (a trail goal comes from its race: app.plan.service.race_goal)
PLAN_GOALS = ("5k", "10k", "half", "marathon")


def training_weeks(first_monday: date, race_date: date) -> int:
    """Calendar prep weeks: those whose Thursday falls before the race (or on the same
    day). Race at the start of the week (Monday to Wednesday): the week containing it has
    almost no training days left, the previous one plays the role of race
    week (volume, pace reminders); the race week is added afterwards."""
    return max(1, (race_date - (first_monday + timedelta(days=3))).days // 7 + 1)


def _realigned_sources(shift_weeks: list[str] | None, first_monday: date, offset: int,
                       frames: list[WeekFrame], volumes: list[float | None]) -> dict[int, int]:
    """Realignment: week -> week whose content it takes over (cumulative if several). A trajectory computed again (other
    race distance) has no past weeks: the first one with a volume keeps its own content."""
    src_of: dict[int, int] = {}
    first = next((g for g, v in enumerate(volumes) if v is not None), 0)
    for m in shift_weeks or []:
        g0 = (date.fromisoformat(m) - first_monday).days // 7 + offset
        k = max(g0, first + 1)
        while 0 < k < len(frames) and not (frames[k].recovery or frames[k].taper_step is not None
                                            or frames[k].test or frames[k].race_week):
            src_of[k] = max(src_of.get(k, k) - 1, first)
            k += 1
    return src_of


def _echo_settings(plan: dict, *, adjust: int, week_adjust: dict | None, recovery_weeks: dict | None,
                   quality_delta: int, shift_weeks: list[str] | None, runs_changes: list[dict]) -> None:
    """Settings of the plan echoed in its payload when set (absent: default value)."""
    if adjust:
        plan["adjust"] = int(adjust)  # intensity slider (absent: 0)
    if week_adjust:
        plan["week_adjust"] = dict(week_adjust)  # slider per week (absent: that of the plan)
    if recovery_weeks:
        plan["recovery_weeks"] = dict(recovery_weeks)  # moved recovery weeks (absent: structure)
    if quality_delta:
        plan["quality_delta"] = int(quality_delta)  # fewer qualities (absent: 0)
    if shift_weeks:
        plan["shift_weeks"] = list(shift_weeks)  # realignments after missed workouts
    if runs_changes:
        plan["runs_changes"] = runs_changes  # number of workouts changed during the plan (absent: none)


@dataclass(kw_only=True)
class _PlanBuild(SessionPlacement, WeekOverlays):
    """Build of a plan: the inputs of `build_plan` (documented there) as fields, the stages of the build as methods."""

    today: date
    race: dict | None
    goal: str
    level: str
    runs_per_week: int
    start_km: float
    vdot: float
    strength: bool = True
    strength_per_week: int | None = None  # 1 to 3; None: placement.STRENGTH_PER_WEEK
    strength_days: list[int] | None = None  # days chosen (0 = Monday)
    target_vdot: float | None = None
    bike_easy: bool = False
    quality_start_vdot: float | None = None
    hours_per_week: float | None = None
    week_offset: int = 0
    prior_km: float | None = None
    longest_recent_run_km: float | None = None
    trajectory: dict | None = None
    test_races: bool = True
    target_s: float | None = None
    capacity_km: float | None = None
    start_km_min: float | None = None
    maintenance_focus: dict | None = None
    adjust: int = 0
    runs_changes: list[dict] | None = None
    week_adjust: dict[str, int] | None = None
    recovery_weeks: dict[str, bool] | None = None
    quality_delta: int = 0
    shift_weeks: list[str] | None = None
    maintenance_weeks: int | None = None
    maintenance_km: float | None = None
    maintenance_from: dict | None = None  # {"week": index, "km": volume}: week the climb to the volume starts from
    transition: bool = False  # recovery week between two races of a season (app.plan.chain): volume and runs as given
    long_run: bool | None = None  # False: no long run (an easy run instead); None: maintenance, only if it fits the volume
    long_day: int | None = None
    quality_days: list[int] | None = None
    easy_days: list[int] | None = None
    endurance_now: float | None = None
    race_fraction: float | None = None
    q3_day: int | None = None
    max_week_km: float | None = None
    quality_shift: float = 0.0
    previous_quality: dict[str, dict] | None = None
    season_races: list[dict] | None = None
    terrain_profile: dict | None = None
    recent_gain_per_km: float | None = None  # trail, terrain not filled in: D+ per km of the recent runs (app.plan.urban)
    effort_start: dict | None = None  # trail: start_km, prior_km, capacity_km, longest_recent_run_km in km-effort
    interruption: dict | None = None  # declared break (app.plan.interruption)
    prior_training: dict | None = None  # training done before the break (interruption.prior_training)

    def __post_init__(self) -> None:
        """Frames, volumes, long runs and workout picker of the whole preparation (before the weeks)."""
        self._setup_goal()
        self._setup_template()
        self._setup_volumes()
        self._setup_tests()
        self._setup_long_runs()
        self._setup_trail()
        self._setup_quality()
        self.wk = {"profile": self.profiles[0] if self.profiles else self.week_profile(0)}  # settings of the current week
        self.week_extra_easy = [0]  # easy runs added to the template this week (2nd quality removed by the slider)
        self._replay_past_weeks()
        self.calendar = RaceCalendar.build(self.frames, self.road, self.first_monday, self.offset, tuple(self.side), self.no_long)
        self.last = len(self.frames) - 1
        self.src_of = _realigned_sources(self.shift_weeks, self.first_monday, self.offset, self.frames, self.volumes)
        self.g_now = [0]  # week being built (for sizing the strides)
        self.q_load_history: list[float] = []  # load of the quality workouts of past weeks (softened long run)
        self.n_taper = sum(1 for fr in self.frames if fr.taper_step is not None)

    def _setup_goal(self) -> None:
        """Goal and its rules, race, ambition level, weeks to prepare."""
        self.maintenance = self.race is None
        self.trail = is_trail_goal(self.goal)
        if self.trail:  # the volume of a trail plan is in km-effort (app.plan.effort)
            for key, value in (self.effort_start or {}).items():
                setattr(self, key, value)
        self.road = None if self.maintenance else road_goal(self.goal)  # 5 km / 10 km / half: own rules
        self.profile = plan_profile(self.goal, self.maintenance)  # rules of the goal (app.plan.goal_profile)
        self.race_date = None if self.maintenance else date.fromisoformat(self.race["event_date"])
        self.race_km = (self.race or {}).get("distance_km") or (MARATHON_KM if self.goal == "marathon" else None)
        # ambition level (volume and workout guides, published plan tables): target time
        # read as a classic race equivalence (vdot.RACE_PCT_MAS), otherwise current race level
        self.ambition_vdot = compute_vdot(self.race_km, self.target_s) if self.target_vdot and self.target_s and self.race_km else self.target_vdot
        self.level_vdot = self.ambition_vdot or self.quality_start_vdot or self.vdot
        self.first_monday = self.today - timedelta(days=self.today.weekday())
        self.offset = self.week_offset
        if self.maintenance:
            # cycle of `maintenance_weeks` weeks; saved plan: `week_offset` weeks already
            # elapsed, the rest only (recovery weeks aligned on the start of the cycle)
            self.n_train = max(int(self.maintenance_weeks or MAINTENANCE_WEEKS), 1)
            self.n_cal = max(self.n_train - self.offset, 0)
            if self.maintenance_km:
                self.start_km = self.maintenance_km  # cycle volume frozen at save time
        else:
            self.n_cal = (self.race_date - self.first_monday).days // 7 + 1
            self.n_train = min(training_weeks(self.first_monday, self.race_date), self.n_cal)

    def _setup_template(self) -> None:
        """Runs of a week, maintenance cycle, starting volume."""
        self.no_long = self.long_run is False and not is_trail_goal(self.goal)  # a trail is prepared by its long efforts
        if self.no_long:
            self.test_races = False  # a test race takes the place of a long run
        self.cycle = self._maintenance_cycle() if self.maintenance and not self.transition else None
        self.start_km = (self.cycle["start"] if self.cycle
                         else max(self.start_km, self.start_km_min or 0, MIN_START_KM))
        self.template = self.template_for_runs(self.runs_per_week)
        self.q3_day_choice = self.q3_day  # `q3_day` then serves as the day kept each week
        self.runs = len(self.template)
        self.q_share = self.profile.quality_share(self.runs, tuning.get("quality_share"))
        # number of workouts per week: that of the plan, changed from a Monday (`runs_changes`)
        self.changes = sorted((c for c in self.runs_changes or [] if not self.transition), key=lambda c: c["from"])

    def _setup_volumes(self) -> None:
        """Frames and volumes of the weeks: trajectory, recovery weeks moved, season races, return after a break."""
        self.frames, self.traj, self.volumes, self.store = volume_trajectory(
            maintenance=self.maintenance, goal=self.goal, race=self.race, road=self.road, first_monday=self.first_monday, offset=self.offset,
            n_train=self.n_train, start_km=self.start_km, maintenance_km=self.maintenance_km, test_races=self.test_races,
            trajectory=self.trajectory, level_vdot=self.level_vdot, runs=self.runs, ambition_vdot=self.ambition_vdot,
            endurance_now=self.endurance_now, race_fraction=self.race_fraction, max_week_km=self.max_week_km, prior_km=self.prior_km,
            capacity_km=self.capacity_km, longest_recent_run_km=self.longest_recent_run_km, target_vdot=self.target_vdot, cycle=self.cycle)
        self.frames, self.volumes, self.recovery_scale = forced_recovery(
            self.frames, self.volumes, self.recovery_weeks, self.first_monday, self.offset, self.max_week_km)
        self._setup_season()
        self._apply_return_ramp()

    def _setup_tests(self) -> None:
        """Target time, test races, B / C races of the season."""
        self.spec_start = specific_start(self.frames)
        if not self.target_s and self.target_vdot and self.race_km:
            self.target_s = race_time_s(self.target_vdot, self.race_km)
        self.tests = {f.test["key"]: ss.test_session(f.test, self.race_km, self.target_s, self.quality_start_vdot or self.vdot, self.goal)
                 for f in self.frames if f.test and self.race_km}
        self.race_intensity = self.road.race_intensity if self.road else None
        self.side_views = {s.race.date: sr.race_session(s, self.race_km, self.target_s, self.quality_start_vdot or self.vdot,
                                                        self.goal) for s in self.side}

    def _setup_long_runs(self) -> None:
        """Alternatives, settings of each week, long runs of the whole preparation."""
        self.alternatives = Alternatives(self.goal, self.level)
        self.profiles = [self.week_profile(g) for g in range(len(self.frames))]
        self.frames, self.volumes, self.kms, self.long_plan, self.mp_scale = long_runs_and_volumes(
            self.frames, self.volumes, self.traj, self.store, self.profiles, maintenance=self.maintenance, goal=self.goal, level=self.level, road=self.road,
            level_vdot=self.level_vdot, vdot=self.vdot, runs=self.runs, template=self.template, q_share=self.q_share, offset=self.offset,
            spec_start=self.spec_start, longest_recent_run_km=self.longest_recent_run_km, max_week_km=self.max_week_km,
            scale=self.recovery_scale, cycle=bool(self.cycle), trail_runs=self._trail_runs if self.trail else None,
            return_caps=self._return_caps if self.interruption and not self.maintenance else None)

    def _setup_quality(self) -> None:
        """Picker of the quality workouts, pace ramp, race pace, maintenance types."""
        self.picker = WeekSessions(self.goal, self.level, self.frames, None, self.road, self.level_vdot, self.template,
                               {g for g, run in enumerate(self.long_plan) if run and run.rp_km},
                               {g for g, run in enumerate(self.long_plan) if run and run.mp_km})
        self.picker.mp_scale = self.mp_scale
        self.picker.terrain_profile = self.alternatives.terrain_profile = self.terrain_profile
        # gap between the target VDOT and the plausible VDOT on race day (upcoming load
        # weeks): bounded quality pace ramp, race-pace dose (app.plan.pace_ramp)
        self.ramp_start = self.quality_start_vdot or self.vdot
        self.ramp = None
        if self.target_vdot and not self.maintenance:
            self.ramp = {"start_vdot": round(self.ramp_start, 1), "target_vdot": round(self.target_vdot, 1),
                    **pace_ramp.race_pace_dose(self.ramp_start, self.target_vdot, max(self.picker.last_build - self.offset + 1, 0))}
            if self.road:
                self.picker.rp_dose = self.ramp["dose"]
        self.focus = self.maintenance_focus if self.maintenance else None
        if self.focus and self.focus.get("single_quality"):
            self.picker.has_q2 = False  # insufficient easy volume: the 2nd quality becomes an easy run again
        # Race pace (blocks at the goal's race intensity): pace of the target time (rounded
        # down to the second) from the specific block; before, the week's quality MAS × share of MAS
        # sustainable, rising from today's (`endurance_now`) to the end one (app.fitness.endurance),
        # never faster than the target pace.
        self.race_key = None if self.maintenance else ss.RACE_INTENSITY.get(self.goal)
        self.target_pace = int(self.target_s / self.race_km) if self.target_vdot and self.target_s and self.race_km else None
        self.types = mt.clean_types(tuning.maintenance_types())
        self.single_focus = bool(self.focus and self.focus.get("single_quality"))  # maintenance: 2nd quality cut (insufficient easy volume)
        if self.maintenance:  # types of each week in turn; the cycle starts with the one missing lately
            two = [2 if self._two_types(g) else 1 for g in range(len(self.frames))]
            self.type_weeks = mt.schedule(self.frames, mt.rotation(self.types, self.cycle["first"] if self.cycle else None), two)

    def _setup_season(self) -> None:
        """Season side races and doses (`side`, `doses`, `mini_weeks`), applied to the frames and volumes."""
        macrocycle = (SeasonRace.from_event({"name": "", **self.race, "priority": "A",
                                             "kind": "trail" if is_trail_goal(self.goal) else "road"}).macrocycle_weeks
                      if self.race else None)
        self.side = sr.side_races(self.season_races, self.frames, self.first_monday, self.offset, self.race_date,
                                  macrocycle)
        # maintenance dose of the B races of the other family (app.plan.season_dose)
        self.doses = sd.plan_doses(self.season_races, self.goal, self.frames, self.first_monday, self.offset,
                                   self.race_date)
        self.mini_weeks = {s.week for s in self.side if s.tapered}
        if self.side:  # B / C races of the season (app.plan.season_races)
            self.frames, self.volumes, mini = sr.apply_to_frames(self.frames, self.volumes, self.side,
                                                                 tuning.get("recovery_week_factor"))
            self.recovery_scale = {g: self.recovery_scale.get(g, 1.0) * mini.get(g, 1.0)
                                   for g in {*self.recovery_scale, *mini}}

    def _apply_return_ramp(self) -> None:
        """Declared interruption: volumes and recovery scale after the break (app.plan.interruption)."""
        if self.interruption and not self.maintenance:  # return ramp after the break (app.plan.interruption)
            self.volumes = list(self.volumes)
            self.volumes, self.recovery_scale = ir.apply_ramp(self.interruption, self.today, self.first_monday, self.offset,
                                                              self.frames, self.volumes, self.recovery_scale)

    def _return_caps(self, kms: list[float | None]) -> dict[int, float]:
        """Longest long run of the weeks after the interruption."""
        days = [next((d for d, k in p["template"].items() if k == "L"), None) for p in self.profiles]
        return ir.long_run_caps(self.interruption, self.today, self.first_monday, self.offset, days, kms,
                                self.longest_recent_run_km, (self.trajectory or {}).get("past_long_runs"))

    def _setup_trail(self) -> None:
        """Trail: mountain trips of the terrain profile, weekly D+ / D- targets, back-to-back weekends and long-run
        notes (without a trail goal: none of them)."""
        # mountain trips of the terrain profile: shock weekends or easy outings (app.plan.terrain)
        self.trips = pt.classify_trips(self.terrain_profile, self.race_date, self.first_monday) if self.trail else []
        self.vertical = self._vertical_targets(self.frames) if self.trail else [None] * len(self.frames)
        self.b2b = tl.back_to_back_weeks(self.goal, self.frames, self.kms, self.vdot) if self.trail else {}
        self.trail_best = 0.0  # trail: longest single effort placed so far in a load week (km-effort)
        self.long_notes = (tc.long_notes(self.goal, self.frames, [e / easy_kmh(self.vdot) if e else None
                                                                  for e in self.kms]) if self.trail else {})

    def _vertical_targets(self, frames: list[WeekFrame]) -> list:
        race = self.race or {}
        return lc.week_targets(self.goal, frames, race.get("elevation_gain_m"), race.get("elevation_loss_m"))

    def _trail_runs(self, frames: list[WeekFrame], volumes: list[float | None]) -> list[float | None]:
        """Km-effort of the long run of each week, within what the race distance and its D+ allow."""
        self.course = tl.Course.of(self.goal, self.race_km, (self.race or {}).get("elevation_gain_m"))
        gains = [v.long_gain_m if v else 0 for v in self._vertical_targets(frames)]
        return tl.long_efforts(self.goal, frames, volumes, self.vdot, self.longest_recent_run_km, self.course, gains,
                               self.offset)

    def load_km(self, session: dict) -> float:
        """Km a session weighs in the week: its km, its km-effort in a trail plan."""
        return ef.session_effort(session) if self.trail else session["total_km"]

    def _replay_past_weeks(self) -> None:
        """Continuation of a saved plan: the rotation of the picker over the past weeks."""
        # Continuation of a frozen plan: the workout rotation is replayed over the past weeks, to
        # find the same choices as at creation.
        if self.traj and all(v is not None for v in self.volumes[:self.offset]):
            for g in range(self.offset):
                self.use_week(g)
                self.picker.race_pace = self.race_pace_for(g)
                kinds = set(self.wk["profile"]["template"].values())
                budget = self.quality_budget(self.frames[g], self.volumes[g])
                free = self.quality_free_km(self.frames[g], self.volumes[g])
                q1_km, w = 0.0, None
                if "Q1" in kinds and not (self.road and g in self.picker.long_rp and self.picker.single_quality(self.frames[g], self.volumes[g])):
                    w = self.picker.q1(self.frames[g], self.quality_for(g), self.volumes[g], self.quality_vdot(g), budget, free)
                    q1_km = self.picker.size(w)
                if "Q2" in kinds:
                    self.picker.q2(self.frames[g], self.quality_for(g), self.volumes[g], self.quality_vdot(g), budget, q1_km, free, w)

    def template_for_runs(self, n: int) -> dict:
        tpl = WEEK_TEMPLATES[max(3 if self.transition else 2, min(self.profile.max_runs, n))]
        tpl = ROAD_TEMPLATE_3 if self.road and self.road.two_quality_low_runs and len(tpl) == 3 else tpl
        tpl = custom_template(tpl, self.long_day, self.quality_days, self.easy_days)
        if is_trail_goal(self.goal):  # long run and vertical workouts on the days whose means fit (app.plan.terrain)
            tpl = pt.terrain_template(tpl, self.terrain_profile, self.long_day is not None, bool(self.quality_days))
        return without_long(tpl) if self.no_long else tpl

    def _two_types(self, g: int) -> bool:
        """Maintenance: week `g` has room for two quality workouts (same conditions as WeekSessions.has_two_quality)."""
        v, profile, run = self.volumes[g] or 0.0, self.profiles[g], self.long_plan[g]
        free = v - (run.km if run else 0.0) - profile["n_easy"] * self.easy_floor(v)
        return ("Q2" in profile["template"].values() and not self.single_focus and self.quality_delta >= 0
                and v >= tuning.get("q2_min_weekly_km")
                and min(free, profile["quality_max_share"] * v) >= 2 * QUALITY_MIN_KM)

    def _maintenance_cycle(self) -> dict:
        """Volume of the maintenance cycle (app.plan.maintenance): a new one from the recent volume, a saved one from
        its frozen start; `max_week_km` is the weekly volume chosen."""
        floor = mt.needed_km(self.runs_per_week, self.vdot)
        begin = self.maintenance_from or {}
        # group of types the cycle starts with: frozen in a saved plan, so that an update keeps the order
        first = begin.get("first") or (self.maintenance_focus or {}).get("first") or mt.STEADY
        if not self.maintenance_km:
            start, target = mt.volume_plan(self.start_km, self.max_week_km, self.runs_per_week, self.vdot)
            return {"start": start, "target": target, "week": 0, "floor": floor, "first": first}
        target = self.max_week_km or self.maintenance_km
        return {"start": begin.get("km", target), "target": target, "week": begin.get("week", 0), "floor": floor,
                "first": first}

    def week_profile(self, g: int) -> dict:
        """Template of week `g` and the settings that depend on it."""
        monday = (self.first_monday + timedelta(weeks=g - self.offset)).isoformat()
        n = next((c["runs"] for c in reversed(self.changes) if c["from"] <= monday), self.runs_per_week)
        tpl = self.template if n == self.runs_per_week else self.template_for_runs(n)
        r = len(tpl)
        if self.cycle and self.long_run is None and not mt.long_fits(self.volumes[g] or 0, r, self.vdot):
            tpl = without_long(tpl)  # no room for a long run this week
        q_share = self.profile.quality_share(r, tuning.get("quality_share"))
        max_share = self.profile.quality_max_share(r, tuning.get("quality_max_share"))
        if self.cycle and r == 2:  # two runs: the quality workout can be half of the week, else the same short one returns
            q_share, max_share = max(q_share, mt.TWO_RUNS_QUALITY[0]), max(max_share, mt.TWO_RUNS_QUALITY[1])
        easy_share = easy_share_without_long(tpl, self.profile.easy_max_share(r, tuning.get("easy_max_share")), q_share)
        return {"template": tpl, "runs": r,
                "quality_max_share": max_share,
                "q_share": q_share,
                "easy_share": easy_share,
                "easy_max_km": (EASY_NO_LONG_MIN * 60 / estimation_pace_s(self.vdot, "easy")
                                if "L" not in tpl.values() and not self.transition else None),
                "q_thresholds": ((self.road.q2_min_weekly_km, self.road.quality_min_km, self.road.quality_share(r, tuning.get("quality_share")))
                                 if self.road and self.road.low_runs_two_quality(r) else ()),
                "n_easy": list(tpl.values()).count("E")}

    def view_of(self, kind: str, workout: dict, v: float) -> dict:
        """View of a workout; short road races: race-pace km in addition (`rp_km`); trail long efforts: their D+ and
        their estimated hours."""
        view = ss.session_view(kind, workout, v, race_intensity=self.race_intensity)
        view.update({key: workout[key] for key in ("trail_hours", "gain_m", "descent_m") if key in workout})
        return view

    def with_alternatives(self, view: dict, f: WeekFrame, v: float) -> None:
        """Quality workout or long run of a prep (base, build, specific block) or of a maintenance cycle: workouts it
        can be swapped for (app.plan.alternatives); neither in a recovery week, nor during the taper or the race week."""
        if (f.phase not in (BASE, DEVELOPMENT, SPECIFIC, MAINTENANCE) or f.recovery
                or f.taper_step is not None or f.race_week):
            return
        if view["kind"] == "L":
            alts = self.alternatives.long_run(view, self.vdot, v, self.picker.race_pace)
        else:
            alts = self.alternatives.quality(view, f.phase, v, self.picker.race_pace)
        if alts:
            view["alternatives"] = alts

    def quality_for(self, g: int) -> tuple:
        if self.maintenance:
            return self.type_weeks[g]
        phase = self.frames[g].phase
        return quality_table(self.goal, phase)

    def quality_vdot(self, g: int) -> float:
        """Paces of the quality workouts: from the current level towards the target time (start of the specific
        block), at most the plausible progression from today (pace_ramp.ramp_vdot;
        load weeks only, the taper adds none)."""
        if not self.target_vdot:
            return self.vdot
        start = self.quality_start_vdot or self.vdot
        linear = self.target_vdot if g >= self.spec_start else start + (self.target_vdot - start) * g / max(self.spec_start, 1)
        weeks = min(g, self.picker.last_build) - self.offset
        return round(pace_ramp.ramp_vdot(start, self.target_vdot, linear, weeks), 1)

    def race_pace_for(self, g: int) -> RacePace | None:
        if not self.target_pace or not self.race_key:
            return None
        pace = self.target_pace
        if self.endurance_now is not None and g < self.spec_start:
            speed = mas_kmh(self.quality_vdot(g)) * en.week_fraction(self.endurance_now, en.end_fraction(self.goal, self.race_fraction), g, self.spec_start)
            pace = max(3600 / speed, self.target_pace)
        return RacePace(self.race_key, round(pace, 1))

    def use_week(self, g: int) -> bool:
        """Switch to the settings of week `g`; return its possible 2nd quality (template, maintenance)."""
        self.wk["profile"] = self.profiles[min(g, len(self.profiles) - 1)]
        self.picker.set_template(self.wk["profile"]["template"])
        # low volume (short road races): quality workouts with a short warm-up / cool-down
        v = self.volumes[g] if g < len(self.volumes) else None
        self.picker.week_km = v or 0.0
        low = self.road.low_volume_km if self.road else LOW_WEEK_KM if self.cycle else None
        if self.cycle and self.wk["profile"]["runs"] == 2:
            low = None  # two runs carry the week: full warm-up
        self.picker.rotation.light = bool(low and v is not None and v < low)
        has_q2 = self.picker.has_q2 and not self.single_focus
        self.picker.has_q2 = has_q2
        return has_q2

    def quality_budget(self, f: WeekFrame, target: float) -> float | None:
        """Km of the quality workouts of a load week (see QUALITY_MAX_SHARE); no bound
        during the taper (dated workouts) nor in a test race week."""
        if f.taper_step is not None or f.race_week or f.test:
            return None
        free = self.quality_free_km(f, target)
        if self.cycle:
            free -= ss.BUDGET_TOLERANCE_KM  # the easy runs keep their km: no run left out
        share = self.wk["profile"]["quality_max_share"]
        if self.road and f.phase == SPECIFIC:
            share += QUALITY_DOSE_EXTRA_SHARE * self.picker.rp_dose
        return max(min(free, share * target), 0.0)

    def easy_floor(self, volume: float) -> float:
        """Shortest easy run of a week of `volume` km (maintenance, and 5 km to half marathon
        plans with 2 runs or no long run; 5 km in the others)."""
        if self.goal == "marathon" or is_trail_goal(self.goal) or self.transition:
            return MIN_EASY_KM
        if not (self.cycle or self.no_long or self.wk["profile"]["runs"] == 2):
            return MIN_EASY_KM
        return easy_floor_km(volume, self.vdot)

    def quality_free_km(self, f: WeekFrame, target: float) -> float:
        """Km left for the quality workouts by the long run and a minimal easy run per template
        easy run."""
        run = self.long_plan[f.index]
        return target - (run.km if run else 0.0) - (self.wk["profile"]["n_easy"] + self.week_extra_easy[0]) * self.easy_floor(target)

    def run(self) -> dict:
        """Weeks of the plan one after the other, then the payload."""
        carry = WeekCarry()
        weeks = [self._build_week(i, carry) for i in range(self.n_cal)]
        return self._payload(weeks)

    def _build_week(self, i, carry):
        """Week `i` of the plan: its sessions and totals (`carry`: state passed from week to week)."""
        w = self._start_week(i)
        self._set_target(w, carry)
        self._place_sessions(w, self._add_third_quality(w))
        self._add_second_day(w)
        # low volume (short road races): a 25 min easy run rather than none. Without it the week falls short, the ramp starts
        # again from there (ramp_limit) and the plan can stay stuck far below its planned volume
        low_volume = self.road and w.f.taper_step is None and not w.stub and w.target < self.road.low_volume_km
        remaining, min_easy = fill_easy_runs(
            w.days, w.slots, w.specials, w.f, stub=w.stub, monday=w.monday, target=w.target, planned_km=w.planned_km,
            easy_share=self.wk["profile"]["easy_share"], prev_sunday=carry.prev_sunday, q_vdot=w.q_vdot, goal=self.goal, vdot=self.vdot,
            bike_easy=self.bike_easy, race=self.race, race_date=w.f.race_date, view_of=self.view_of, load_km=self.load_km,
            floor_km=self.easy_floor(w.target), easy_max_km=self.wk["profile"]["easy_max_km"], keep_runs=bool(self.cycle or low_volume),
            short_days=tuple(d for d, k in w.slots.items() if k == "E" and "long" in w.specials.values()
                             and self.wk["profile"]["template"].get(d) in ("L", "T")))
        self._reach_target(w, remaining)
        if w.is_load:
            carry.prev_load_target = w.target
            carry.peak_load_target = max(carry.peak_load_target, w.target)
        trips, doses, interrupted = self._overlay_week(w)
        self._recheck_limits(w, carry, trips, bool(doses or interrupted))
        carry.prev_sunday = list(w.days[6])
        self.q_load_history.append(sum(er.quality_loads([s for s in w.sessions if s["kind"] == "Q"], w.q_vdot, self.goal)))
        record = week_record(
            w.g, w.monday, w.f, w.f.phase, w.days, target=w.target, race_day=(w.f.race_date - w.monday).days if w.f.race_date else -1,
            maintenance=self.maintenance, road=self.road, q_vdot=w.q_vdot, race_pace=self.picker.race_pace, q2_dropped=w.q2_dropped,
            runs_short=self._runs_short(w, trips, interrupted), min_easy=min_easy,
            runs=self.wk["profile"]["runs"] if self.changes else None)
        self._annotate_record(record, w, trips, doses)
        self._add_vertical(record, w.days, w.f, w.g)
        for s in w.sessions:
            s.pop("_long", None)
        return record

    def _start_week(self, i: int) -> WeekWork:
        """Week `i` before its sessions: frame, volume, quality paces and slots, with the settings of the week."""
        g = i + self.offset
        self.g_now[0] = g
        stub = g > self.last  # race week placed after the week standing in for it (see training_weeks)
        monday = self.first_monday + timedelta(weeks=i)
        src = g if stub else self.src_of.get(g, g)  # realigned week: content of an earlier week
        f = race_week_stub(self.frames[self.last], g, monday) if stub else self.frames[src]
        q_vdot = self.quality_vdot(min(src, self.last))
        self.picker.race_pace = self.race_pace_for(min(src, self.last))
        base_has_q2 = self.use_week(g)  # week template (and maintenance); slider -2 cuts it
        # recovery week imposed / removed (user setting): already in the frame and the volume (forced_recovery);
        # a realigned week (shift_weeks) takes the content of `src`, the setting of its own Monday applies
        if src != g and g in self.recovery_scale:
            f = replace(f, recovery=self.frames[g].recovery)
        # intensity slider: upcoming weeks (past ones of a saved plan are frozen);
        # that of the week if it is set, otherwise that of the plan
        upcoming = g >= self.offset and not stub
        level = (self.week_adjust or {}).get(monday.isoformat(), self.adjust) if upcoming else 0
        vol_factor, dv, drop_q2 = adjust_effect(level, f) if level else (1.0, 0.0, False)
        slots, specials = self.calendar.week_slots(monday, self.wk["profile"]["template"], f.test)
        w = WeekWork(i=i, g=g, src=src, monday=monday, f=f, stub=stub, upcoming=upcoming, quality=self.quality_for(min(src, self.last)),
                     target=0.0 if stub else self.volumes[src], q_vdot=self._adjusted_q_vdot(q_vdot, dv, f, upcoming),
                     slots=slots, specials=specials, vol_factor=vol_factor)
        # reduced number of quality workouts (plan setting): -1 without 2nd quality, -2 without quality
        self._apply_quality_settings(
            w, base_has_q2=base_has_q2, drop_q2=drop_q2 or (upcoming and self.quality_delta <= -1),
            drop_q1=upcoming and self.quality_delta <= -2 and f.taper_step is None and not f.race_week)
        return w

    def _adjusted_q_vdot(self, q_vdot: float, dv: float, f: WeekFrame, upcoming: bool) -> float:
        """Quality VDOT of the week after the intensity slider (`dv`) and the quality shift of a plan update."""
        if dv:
            q_vdot = round(q_vdot + dv, 1)
        shift = self.quality_shift if upcoming else 0.0
        if f.taper_step is not None or f.race_week:
            shift = min(shift, 0.0)  # never harder during the taper and race week
        if shift:
            q_vdot = round(q_vdot + shift, 1)
        return q_vdot

    def _apply_quality_settings(self, w: WeekWork, *, base_has_q2: bool, drop_q1: bool, drop_q2: bool) -> None:
        """Number of quality workouts of the week (plan settings, slider): single quality, dropped quality slots,
        long run finishing at race pace taking the place of the weekday quality."""
        # slider -2 or 1 quality chosen: a single quality this week (full budget)
        self.picker.has_q2 = base_has_q2 and not drop_q2
        self.week_extra_easy[0] = 1 if drop_q2 and base_has_q2 else 0
        self.picker.n_extra = 0
        drop_quality_slots(w.slots, w.specials, drop_q1=drop_q1, drop_q2=drop_q2, quality_days=self.quality_days)
        if self.road and not w.stub and w.f.index in self.picker.long_rp and self.picker.single_quality(w.f, self.volumes[w.f.index] or 0):
            # week with a single quality (after the settings above) whose long run finishes at race
            # pace: the long run is the quality workout, the weekday workout becomes an easy run
            for d, k in w.slots.items():
                if k in ("Q1", "Q2") and d not in w.specials:
                    w.slots[d] = "E"

    def _runs_short(self, w: WeekWork, trips: list[dict], interrupted: int) -> int:
        """Load week carrying fewer runs than asked: the volume left after the quality workouts and the long run is too low
        for easy runs of at least `min_easy` km (signalled: fewer runs per week advised). Returns the runs missing."""
        if not (w.is_load and w.upcoming) or self.bike_easy or interrupted:
            return 0
        # trail: the long efforts of a back-to-back weekend or a shock weekend take the volume, so the easy runs it
        # leaves out are by design, not a volume that is too low
        if any(s.get("b2b") for s in w.sessions) or any(t["shock"] for t in trips):
            return 0
        run_days = sum(1 for d in range(7) if any(s["kind"] in ("Q", "E", "L", "T") for s in w.days[d]))
        return max(self.wk["profile"]["runs"] - run_days, 0)

    def _payload(self, weeks: list[dict]) -> dict:
        """Plan payload around the weeks: summary, echoed settings, layout and meta."""
        plan = self._payload_summary(weeks)
        _echo_settings(plan, adjust=self.adjust, week_adjust=self.week_adjust, recovery_weeks=self.recovery_weeks,
                       quality_delta=self.quality_delta, shift_weeks=self.shift_weeks, runs_changes=self.changes)
        # tuned values the plan cannot use: short road race with 3 runs (2 qualities), sized by its own table
        if self.road and any(p["q_thresholds"] for p in self.profiles):
            ignored = [k for k in LOW_RUNS_ROAD_KEYS if tuning.overridden(k)]
            if ignored:
                plan["tuning_ignored"] = ignored
        # template week (after the chosen layout): preview in the new plan form
        shown = self.template
        if self.cycle and not any("L" in p["template"].values() for p in self.profiles):
            shown = without_long(shown)  # volume too low for a long run in every week
        plan["layout"] = {"template": {str(d): k for d, k in shown.items()},
                          "adjacent_hard": adjacent_hard(shown),
                          "custom": self.long_day is not None or bool(self.quality_days) or bool(self.easy_days)}
        if self.road:
            plan["level_vdot"] = round(self.level_vdot, 1)  # level guides (race-pace target)
        added = self._add_climbing(plan, weeks) if self.trail else None
        plan["meta"] = plan_meta(plan)
        if added and self.recent_gain_per_km is not None:
            plan["meta"]["recent_gain_per_km"] = self.recent_gain_per_km
        if self.trail and (free := pt.suggest_shock_weekends(self.goal, weeks, self.terrain_profile, self.race_date,
                                                             self.today, TRAIL_GOALS[self.goal].shock_weekends[0])):
            plan["shock_suggestions"] = free  # free weekends proposed, added to Calendar only if the athlete accepts
        if self.interruption and not self.maintenance:
            plan["interruption"] = ir.describe(self.interruption, self.today, self.race_date, self.goal,
                                               prior=self.prior_training)
        if self.terrain_profile and not pt.is_default(self.terrain_profile):
            plan["meta"]["terrain"] = self.terrain_profile  # terrain profile the workouts were drawn with (V2-4.2)
        return plan

    def _add_climbing(self, plan: dict, weeks: list[dict]) -> tuple | None:
        """Weeks lacking D+: climbing circuits and climbing sessions added, coverage per week and block (app.plan.urban)."""
        no_stairs = self.interruption and "stairs" not in self.interruption["allowed"]
        added = urban.compose(weeks, self.terrain_profile, self.race_date, self.vdot, self.today, self.recent_gain_per_km,
                              self.max_week_km, ir.span(self.interruption, self.today) if no_stairs else None)
        if added:
            plan["vertical_coverage"], plan["urban"] = added
        return added

    def _payload_summary(self, weeks: list[dict]) -> dict:
        """Goal, volumes, levels and weeks of the plan."""
        known = [v for v in self.volumes if v is not None]  # past weeks of a frozen trajectory included
        return {
            "maintenance": self.maintenance,
            **({"maintenance_focus": self.focus} if self.focus else {}),
            **({"maintenance_volume": {k: self.cycle[k] for k in ("start", "target", "first")}, "maintenance_types": self.types}
               if self.cycle else {}),
            **({"long_run": False} if self.no_long else {}),
            "goal": self.goal,
            "level": self.level,
            "runs_per_week": self.runs,
            "start_km": round(self.traj["start_km"] if self.traj else self.start_km),
            "peak_km": round(max(known) if known else self.start_km),
            **({"max_week_km": self.max_week_km} if self.max_week_km else {}),
            "prior_km": self.prior_km,
            "capacity_km": self.capacity_km,
            "longest_recent_run_km": self.longest_recent_run_km,
            "vdot": self.vdot,
            "mas": round(mas_kmh(self.vdot), 1),
            "target_vdot": self.target_vdot,
            "target_mas": round(mas_kmh(self.target_vdot), 1) if self.target_vdot else None,
            **({"target_pace_s": self.target_pace} if self.target_pace else {}),
            **({"endurance_now": self.endurance_now, "endurance_end": en.end_fraction(self.goal, self.race_fraction)}
               if self.endurance_now is not None and not self.maintenance else {}),
            **({"pace_ramp": self.ramp} if self.ramp else {}),
            "bike_easy": self.bike_easy,
            "hours_per_week": self.hours_per_week,
            "weeks": weeks,
            "trajectory": self.traj,
        }


def build_plan(**kwargs) -> dict:
    """`max_week_km`: user cap of the weekly volume (biggest week): lowers the target peak and
    clips the upcoming weeks of a frozen trajectory too; the long run, the easy runs and the
    success estimate follow from the capped volumes (None: no cap).
    `race_fraction`: share of MAS targeted on race day, set by the user (None:
    endurance.END_PCT_MAS of the distance).
    `long_day`, `quality_days`: chosen week layout (0 = Monday), see
    app.plan.week_layout; None: template days.
    `endurance_now`: share of MAS sustainable today over the distance (app.fitness.endurance);
    with a target time, race pace starts from current MAS × this share and rises towards
    the target pace at the start of the specific block; the larger the gap to the end share, the more the
    target peak volume is raised (new trajectory only).
    `adjust`: intensity slider -2..+2 (see ADJUST_EFFECTS), upcoming weeks only.
    `week_adjust`: slider specific to some weeks `{ISO Monday: -2..+2}`, instead of `adjust`.
    `recovery_weeks`: recovery week imposed `{ISO Monday: True}` or removed `{ISO Monday: False}`,
    even against the structure (scheduling constraints): the week is then built exactly like a structural
    recovery (or load) week: volume ×/÷ the recovery factor, long run and workouts (forced_recovery).
    Never during the taper, race week nor test race week.
    `maintenance_weeks`: duration of the maintenance cycle (MAINTENANCE_WEEKS by default);
    `maintenance_km`: its weekly volume, frozen at save time (otherwise `max_week_km`, else the recent volume), reached
    from `maintenance_from`. Its quality workout types come from the tuning. See app.plan.maintenance.
    `long_run` False: no long run, an easy run in its place (road and maintenance).
    `shift_weeks`: realignment after missed workouts (ISO Mondays): from this
    week, each week takes over the content of the previous one (volume, quality, long run)
    until the next recovery, taper or test race week, which stays in place; the
    content of the week before that recovery week is dropped (race date unchanged).
    `quality_delta`: quality workouts of the upcoming weeks (-2 none, -1 one, 0 two: normal,
    +1 three: a 3rd quality placed on a template easy run, see _q3_day; `q3_day`: its chosen
    day, if it carries an easy run that week). A single quality (-1): that of the 1st chosen
    day (`quality_days[0]`) is kept, the other becomes an easy run.
    `runs_changes`: number of workouts changed during the plan, `[{"from": ISO Monday, "runs": n}]`:
    from the week of that Monday, template with `n` runs (volume trajectory and long
    runs unchanged, a week's volume is brought down to what its runs can carry).
    `vdot`: current level (easy runs, long runs). `target_vdot`: level of the target MAS
    (target time run at endurance.END_PCT_MAS of MAS); the paces of the quality workouts rise
    towards it progressively and reach it at the start of the specific block, starting from
    `quality_start_vdot` (current race level).
    `start_km`: recent volume (average of the last weeks), raised to `start_km_min` if it is
    given. `prior_km`: average volume of a block already held (raises the peak cap, +15 % at
    most). `capacity_km`: recoverable capacity (fast ramp up to it).
    `longest_recent_run_km`: longest run of the last ~30 days (+10 % rule of
    long runs). `effort_start`: trail plan, these last four figures in km-effort (km + D+ / 100), used instead of
    them. `trajectory`: frozen trajectory of a saved plan (see header).
    `test_races`: test races (marathon, 10 km, half; `target_s`: exact target time, for
    their guides; deduced from `target_vdot` otherwise). `bike_easy`: easy runs done by bike.
    `hours_per_week`: target running + cycling training time; free days are
    completed by endurance rides. `week_offset`: weeks already elapsed when
    recomputing the rest of a saved plan. `race=None`: maintenance plan (see header).
    `interruption`: declared break (app.plan.interruption): its days carry cross-training instead of runs, the return
    weeks a volume ramp, the payload the goal decision. None: plan built as before.
    `quality_shift`: VDOT added to the quality paces of the upcoming weeks (quality workouts run
    clearly faster / slower than planned, see app.plan.quality_shift); never positive in the taper and
    race week. `previous_quality`: quality workouts of the stored plan, `{ISO date: {"ids": [...],
    "q_vdot": x}}` (plan update): kept on their day while they still fit the week (see QUALITY_REPICK_VDOT)."""
    return _PlanBuild(**kwargs).run()
