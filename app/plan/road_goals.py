"""Parameters of 5 km, 10 km and half-marathon preparations: one table per goal.

Sources: research notes on half marathon and 10 km preparation (methods and science,
French plans and race reports). Values marked [INF] are inferences or syntheses of these notes
(no source publishes the figure as is); the 5 km is not covered there: its values are
extrapolated from those of the 10 km, then cross-checked with an actual Kiprun 5 km plan.
Kiprun field reports (research notes: Kiprun plans comparison): kept only when
they stay within the range of the literature (race pace from the build phase, 5 km pace
volume per workout); discarded otherwise (no long run, one-week taper).

The marathon keeps its own rules (constants of generator, periodization,
volume and long_runs): road_goal() returns None for it, and for the maintenance plan.

Level = target time converted to VDOT (without a target time: current race level). The guides
per level are written as race times over the distance, from beginner (10 km 55-60', half 2 h)
to sub-elite (10 km ≤ 33-35', half ≤ 1 h 15-1 h 20), and interpolated in VDOT: the same table serves
all runners, nothing is calibrated on a particular athlete.
"""

import itertools
from dataclasses import dataclass

from app.fitness.vdot import compute_vdot
from app.plan import tuning

BASE, DEVELOPMENT, SPECIFIC, TAPER = "base", "build", "specific", "taper"
PEAK_SCALE = 1.0  # scale of the peak guides and caps below (Tuning: short_peak_scale)


def _seconds(text: str) -> int:
    """'45:00' -> 2700 ; '1:20:00' -> 4800."""
    parts = [int(p) for p in text.split(":")]
    return parts[0] * 3600 + parts[1] * 60 + parts[2] if len(parts) == 3 else parts[0] * 60 + parts[1]


def _by_vdot(distance_km: float, points: tuple) -> tuple:
    """Guides (race time, value) converted to (VDOT, value), sorted by VDOT."""
    return tuple(sorted((compute_vdot(distance_km, _seconds(t)), v) for t, v in points))


def _interp(vdot: float, points: tuple):
    """Linear interpolation in VDOT (bounded at the ends); number or tuple values."""
    def mix(a, b, r):
        if isinstance(a, tuple):
            return tuple(x + (y - x) * r for x, y in zip(a, b, strict=True))
        return a + (b - a) * r

    if vdot <= points[0][0]:
        return points[0][1]
    for (x1, y1), (x2, y2) in itertools.pairwise(points):
        if vdot <= x2:
            return mix(y1, y2, (vdot - x1) / (x2 - x1))
    return points[-1][1]


@dataclass(frozen=True)
class RoadGoal:
    """Rules of a short road race preparation (see header)."""

    key: str
    distance_km: float
    race_label: str  # "10 km pace"
    race_intensity: str  # intensity of the race pace (app.workouts.intensities)
    # Recommended duration (weeks): minimum, default, useful maximum. Beyond the maximum, the
    # extra weeks go to the base (general block at the start), the specific block does not lengthen.
    plan_weeks: tuple[int, int, int]
    # Skeleton: volume of the 2 taper weeks (W-1, race week) as a fraction of the peak;
    # specific block (min, max weeks) and its share of the weeks outside the taper; build
    # capped (the rest goes to the base).
    taper_factors: tuple[float, float]
    specific_weeks: tuple[int, int]
    specific_share: float
    development_max_weeks: int
    # Peak volume: guides (target time, km/wk) then cap according to the number of runs.
    peak_km: tuple
    peak_km_by_runs: dict
    max_runs: int
    # Long run: cap per level (target time, km), duration cap, duration floor
    # (low volume), target share of volume, maximum share (5 runs or more / 4 or fewer),
    # W-1 long run as a fraction of the longest.
    long_km: tuple
    long_max_min: int
    long_min_min: int
    long_share: float
    long_max_share: float
    long_max_share_low_runs: float
    taper_long_of_peak: float
    # Longest easy run as a share of volume at 3 runs (25 % beyond, as for the marathon): the
    # easy run carries ≈ 1/3 of the week (French 3-workout plans, Higdon HM3) [INF].
    easy_max_share_low_runs: float
    # Half: km at half pace at the end of the long run (one in two at the end of the prep); None: easy long run.
    long_race_pace_km: tuple | None
    # Quality workouts per phase: (Q1 categories, Q2 categories) of the library.
    quality: dict
    # Race-pace workout of the specific block: km at race pace (start, end of block)
    # per level, at most `race_pace_share` of the week's volume, at least `race_pace_min_km`.
    race_pace_km: tuple
    race_pace_min_km: float
    race_pace_share: float
    # Cumulative km at race pace targeted over specific block + taper [INF].
    race_pace_target_km: tuple
    # Last dated race-pace workout in W-1 (half, D-10): km = start of block of the level.
    taper_race_pace: bool
    # Last days: template workouts from D-quality_free_days (quality) / D-long_free_days
    # (long run) onwards replaced by easy runs (frequency kept, Bosquet 2007),
    # then dated workouts `race_days` (days before the race -> (slot, workout)); race week
    # pace reminder: (km at race pace, easy-run minutes).
    # long_free_days = 10: race on a Tuesday or a Wednesday, the Sunday long run (D-9,
    # D-10) is that of the week taken over by the dated run of D-7 (same training
    # week): keeping it would make it run twice 2-3 days apart.
    quality_free_days: int
    long_free_days: int
    race_days: dict
    reminder: tuple[float, int]
    # Test races (see periodization.TEST_RACES) and reading of the race time: Riegel (1.06) well
    # calibrated up to the half (Vickers & Vertosick 2016): goal kept if the predicted time is
    # at most `test_keep_ratio` of the target time, "ambitious" up to `test_grey_band` beyond.
    tests: tuple
    test_keep_ratio: float
    test_grey_band: float
    # Low volume (beginner, 3 runs; thresholds and shares below: at 3 runs only):
    # 2 quality workouts + long run, like the French plans
    # with 3 workouts (Kiprun, Runners.fr: race pace or threshold + MAS + long run). The easy run
    # of the 3-run template becomes a 2nd quality; it stays an easy run below `q2_min_weekly_km`,
    # in a recovery week or if the quality budget does not allow it. Quality workout of at least
    # `quality_min_km` (warm-up included: 4 × 500 m ≈ 7 km), quality at most
    # `quality_max_share_low_runs` of volume at 3 runs (2 workouts out of 3), each workout targeting
    # `quality_share_low_runs` of volume (20 % beyond) and the race-pace workout up to
    # `race_pace_share_low_runs` (Kiprun half 1 h 50, 3 workouts: 3 × 3000 m within 39 km,
    # 3 × 4000 m within 41 km) [INF: French plans].
    # Race pace from the build phase: one quality workout in `development_race_pace_every`
    # (load weeks) becomes a race-pace workout at the start-of-block volume, at
    # the current level's pace (0: never). French and Kiprun 5 / 10 km plans: 10K / 5K pace from the
    # first weeks (RunMotion sub-35 W1, Conseils-courseapied 10 km 35' W3, Kiprun every
    # week); Daniels phase III: ~5 km pace (I) before the final block. Only one in two:
    # the build phase stays centred on threshold / MAS (notes: "threshold early, race pace late").
    development_race_pace_every: int = 0
    two_quality_low_runs: bool = True
    q2_min_weekly_km: float = 20.0
    quality_min_km: float = 6.0
    quality_max_share_low_runs: float = 0.6
    quality_share_low_runs: float = 0.3
    race_pace_share_low_runs: float = 0.3
    # Low volume (a beginner does not aim for the marathon: 5 km, 10 km and half only): below
    # `low_volume_km` per week, the minimums that would exceed the week's volume are lowered:
    # long run floor `low_long_min_min` minutes (instead of `long_min_min`) and short warm-up /
    # cool-down of the quality workouts (LOW_VOLUME_WARMUP_S).
    low_volume_km: float = 0.0
    low_long_min_min: int = 0

    # --- values according to the level -------------------------------------------------------------
    def easy_max_share(self, runs: int, default: float) -> float:
        """Easy share cap: the table's with 3 runs or fewer, else `default` (tuning easy_max_share, app.plan.generator)."""
        return self.easy_max_share_low_runs if runs <= 3 else default

    def low_runs_two_quality(self, runs: int) -> bool:
        return runs <= 3 and self.two_quality_low_runs

    def quality_max_share(self, runs: int, default: float) -> float:
        return self.quality_max_share_low_runs if self.low_runs_two_quality(runs) else default

    def quality_share(self, runs: int, default: float) -> float:
        return self.quality_share_low_runs if self.low_runs_two_quality(runs) else default

    def race_pace_share_for(self, runs: int) -> float:
        return max(self.race_pace_share, self.race_pace_share_low_runs) if self.low_runs_two_quality(runs) else self.race_pace_share

    def peak_target_km(self, level_vdot: float | None, runs: int) -> float:
        """Target peak volume: level guide, capped according to runs per week, both scaled by the tuning."""
        level = _interp(level_vdot, self.peak_km) if level_vdot else None
        cap = self.peak_km_by_runs[max(3, min(self.max_runs, runs))] * (TWO_RUNS_PEAK if runs < 3 else 1.0)
        return (min(level, cap) if level is not None else cap) * tuning.get("short_peak_scale")

    def long_cap_km(self, level_vdot: float | None) -> float:
        return _interp(level_vdot, self.long_km) if level_vdot else self.long_km[len(self.long_km) // 2][1]

    def race_pace_session_km(self, level_vdot: float | None) -> tuple[float, float]:
        pts = self.race_pace_km
        return _interp(level_vdot, pts) if level_vdot else pts[len(pts) // 2][1]

    def race_pace_target(self, level_vdot: float | None) -> float:
        pts = self.race_pace_target_km
        return _interp(level_vdot, pts) if level_vdot else (pts[0][1] + pts[-1][1]) / 2

    def long_race_pace(self, level_vdot: float | None) -> float:
        pts = self.long_race_pace_km
        if not pts:
            return 0.0
        return _interp(level_vdot, pts) if level_vdot else pts[len(pts) // 2][1]


TWO_RUNS_PEAK = 0.7  # peak volume with 2 runs a week, as a share of that with 3
_BASE_QUALITY = (["Threshold", "Hills", "Mixed"], ["Hills", "Speed"])
# "Race pace" in Q1 of the build phase: one race-pace workout in `development_race_pace_every`
# (week_sessions._development_race_pace; the library keeps the race-pace workouts out of the build pool,
# so the category only enables that rule). Removed in the Tuning table: no race pace before the specific block.
# 2nd quality in the 10 km specific block: VO2max and threshold alternating (notes: 10 km specific
# ≈ 10 km pace 50 %, VO2max 30 %, threshold 20 %; French plans: 1 race-pace + 1 maintenance MAS).
QUALITY_10K = {
    BASE: _BASE_QUALITY,
    DEVELOPMENT: (["Threshold", "Race pace"], ["VO2max / MAS"]),
    SPECIFIC: (["Race pace"], ["VO2max / MAS", "Threshold"]),
    TAPER: (["Race pace"], ["Threshold"]),
}
# Half: threshold dominant throughout (specific ≈ half pace 50 %, threshold 40 %, VO2max 10 %);
# in the specific block, a 2nd workout every other week at MAS (week_sessions.SPECIFIC_SPEED_EVERY).
QUALITY_SEMI = {
    BASE: (["VO2max / MAS"], ["Hills", "Speed"]),  # short MAS in base, see periodization.PHASE_QUALITY
    DEVELOPMENT: (["Threshold", "Race pace"], ["VO2max / MAS"]),
    SPECIFIC: (["Race pace"], ["VO2max / MAS", "Threshold"]),
    TAPER: (["Race pace"], ["Threshold"]),
}
QUALITY_5K = {
    BASE: _BASE_QUALITY,
    DEVELOPMENT: (["VO2max / MAS", "Race pace"], ["Threshold"]),
    SPECIFIC: (["Race pace"], ["VO2max / MAS", "Speed"]),
    TAPER: (["Race pace"], ["Speed"]),
}

# 10 km / 5 km race week: long run shortened at D-7 (7-10 days before), short pace
# reminder at D-5 (French plans: light short MAS D-4/D-5; notes: 4-5 × 1 km at 10 km pace),
# strides at D-2, nothing hard at D-1 / D-2.
RACE_DAYS_10K = {7: ("L", "long"), 5: ("Q1", "reminder"), 2: ("E", "strides")}
# Half: last half-pace workout at D-10 (W-2/W-1 of the French plans: 4 × 2 km), long run
# shortened at D-7, reminder of 2-3 km at half pace at D-5, strides at D-2.
RACE_DAYS_SEMI = {10: ("Q1", "taper_quality"), 7: ("L", "long"), 5: ("Q1", "reminder"), 2: ("E", "strides")}

GOALS: dict[str, RoadGoal] = {
    "10k": RoadGoal(
        key="10k", distance_km=10.0, race_label="10 km pace", race_intensity="10k",
        # Pfitzinger 12 wk, McMillan 8-12, French 6-8 minimum; default 10 [INF]
        plan_weeks=(8, 10, 12),
        # 7-10 days of taper: light W-1 (-15 %), race week -40 % (Bosquet: -41-60 %)
        taper_factors=(0.85, 0.6),
        specific_weeks=(3, 5), specific_share=0.33, development_max_weeks=4,
        # Pfitzinger 48→68 / 72→92 / 97→122 km; French 25-35 (beginner) to 60-90 (sub-35) [INF: synthesis]
        peak_km=_by_vdot(10.0, (("60:00", 28), ("55:00", 32), ("50:00", 38), ("45:00", 47), ("40:00", 58),
                                ("38:00", 63), ("35:00", 75), ("32:00", 95), ("30:00", 110))),
        # FIRST / Higdon HM3 : 3 runs ≈ 25-40 km; levels × runs from the notes [INF]
        peak_km_by_runs={3: 40, 4: 55, 5: 75, 6: 95, 7: 120},
        max_runs=7,
        # beginner 12-14 km, intermediate 15-17, advanced 18-20, sub-elite 20-24; ≤ 1 h 50 (McMillan 1 h 30-2 h)
        long_km=_by_vdot(10.0, (("60:00", 12), ("55:00", 13), ("45:00", 16), ("38:00", 19), ("34:00", 21),
                                ("31:00", 22))),
        long_max_min=110, long_min_min=60, low_volume_km=28, low_long_min_min=45,
        long_share=0.30, long_max_share=0.33, long_max_share_low_runs=0.40, taper_long_of_peak=0.7,
        easy_max_share_low_runs=0.35,
        long_race_pace_km=None,
        quality=QUALITY_10K,
        # French: 10K pace ≈ 5-6 km per workout (4 × 1500 → 3 × 2000 → 3000-2000-1000), sub-elite 3 × 3 km / 4 × 2 km
        race_pace_km=_by_vdot(10.0, (("57:30", (4, 6)), ("45:00", (5, 8)), ("38:00", (6, 9)), ("34:00", (6, 10)))),
        race_pace_min_km=4, race_pace_share=0.25,
        # 3-4 workouts × 5-6 km = 15-24 km [INF, plans_fr_et_retex §3]
        race_pace_target_km=_by_vdot(10.0, (("57:30", 15), ("34:00", 24))),
        taper_race_pace=False,
        quality_free_days=6, long_free_days=10, race_days=RACE_DAYS_10K, reminder=(4, 20),
        # 5 km test mid specific block (French: D-14/D-21; notes: race minus 3 weeks)
        tests=({"key": "5k", "distance_km": 5.0, "name": "5 km test race", "anchor": "to_race",
                "window": (3, 4), "ideal": 3, "min_index": 3, "load_weeks": True},),
        test_keep_ratio=1.0, test_grey_band=0.02,
        development_race_pace_every=2,
    ),
    "half": RoadGoal(
        key="half", distance_km=21.0975, race_label="half marathon pace", race_intensity="half",
        # Pfitzinger 12, Higdon ~12, FIRST 16, French 8-10 minimum; default 12 [INF]
        plan_weeks=(10, 12, 16),
        # 10-14 days: W-1 at -25 %, race week at -50 % (Bosquet; French: W-2 -20/-30 %, W-1 -40/-60 %)
        taper_factors=(0.75, 0.5),
        specific_weeks=(4, 6), specific_share=0.33, development_max_weeks=5,
        # Pfitzinger 50→76 / 74→101 / 98→135 / 130→161; Higdon 40-55; French 40-45 (beginner) to 60-90 [INF]
        peak_km=_by_vdot(21.0975, (("2:15:00", 32), ("2:00:00", 40), ("1:50:00", 47), ("1:40:00", 55),
                                   ("1:30:00", 65), ("1:25:00", 72), ("1:20:00", 85), ("1:15:00", 105),
                                   ("1:10:00", 125))),
        peak_km_by_runs={3: 45, 4: 60, 5: 80, 6: 100, 7: 130},
        max_runs=7,
        # beginner 16-19 km, intermediate 19-22, advanced 22-25, sub-elite 24-28; ≤ 2 h 15 (Fokkema 2020: > 21 km useful)
        long_km=_by_vdot(21.0975, (("2:15:00", 16), ("2:00:00", 18), ("1:40:00", 21), ("1:25:00", 24),
                                   ("1:18:00", 25), ("1:12:00", 26))),
        long_max_min=135, long_min_min=70, low_volume_km=34, low_long_min_min=60,
        long_share=0.30, long_max_share=0.33, long_max_share_low_runs=0.40, taper_long_of_peak=0.7,
        easy_max_share_low_runs=0.35,
        # last third at half pace: beginner ~3 km, advanced 8-10 km (McMillan fast finish, Pfitzinger)
        long_race_pace_km=_by_vdot(21.0975, (("2:00:00", 3), ("1:40:00", 5), ("1:25:00", 8), ("1:18:00", 10))),
        quality=QUALITY_SEMI,
        # French: 21K pace 3 × 2000 → 3000-3000-2000 → 3 × 3000 → 4000-3000-2000 (6-9 km), sub-elite 2 × 6-7 km
        race_pace_km=_by_vdot(21.0975, (("2:00:00", (5, 8)), ("1:40:00", (6, 10)), ("1:25:00", (8, 12)),
                                        ("1:18:00", (9, 14)))),
        race_pace_min_km=5, race_pace_share=0.25,
        # 4-6 workouts × 6-9 km = 30-50 km [INF, plans_fr_et_retex §3]
        race_pace_target_km=_by_vdot(21.0975, (("2:00:00", 30), ("1:18:00", 50))),
        taper_race_pace=True,
        quality_free_days=12, long_free_days=10, race_days=RACE_DAYS_SEMI, reminder=(3, 25),
        # 10 km test 3-4 semaines avant (FR : J-21/J-28 ; Vollmer S12/16 ; Pfitzinger : 2 tune-ups 10 km)
        tests=({"key": "10k", "distance_km": 10.0, "name": "10 km test race", "anchor": "to_race",
                "window": (3, 5), "ideal": 4, "min_index": 3, "load_weeks": True},),
        test_keep_ratio=1.0, test_grey_band=0.02,
    ),
    "5k": RoadGoal(
        key="5k", distance_km=5.0, race_label="5 km pace", race_intensity="5k",
        plan_weeks=(6, 8, 10),
        taper_factors=(0.85, 0.6),
        specific_weeks=(3, 4), specific_share=0.33, development_max_weeks=3,
        # extrapolated from the 10 km (≈ 85 %) [INF]
        peak_km=_by_vdot(5.0, (("30:00", 24), ("25:00", 30), ("22:00", 38), ("20:00", 46), ("18:00", 55),
                               ("16:30", 68), ("15:00", 85))),
        peak_km_by_runs={3: 35, 4: 50, 5: 65, 6: 85, 7: 110},
        max_runs=7,
        long_km=_by_vdot(5.0, (("30:00", 10), ("25:00", 12), ("20:00", 14), ("17:00", 17), ("15:00", 19))),
        long_max_min=90, long_min_min=50, low_volume_km=25, low_long_min_min=40,
        long_share=0.30, long_max_share=0.33, long_max_share_low_runs=0.40, taper_long_of_peak=0.7,
        easy_max_share_low_runs=0.35,
        long_race_pace_km=None,
        quality=QUALITY_5K,
        # Kiprun 5 km (~17 min): 3 to 5 km at 5 km pace per workout (4 × 800 → 2 × 2500); Daniels:
        # I pace (≈ 5 km) ≤ 8 % of weekly volume per workout (≈ 5 km at 60 km/wk)
        race_pace_km=_by_vdot(5.0, (("28:00", (3, 4)), ("22:00", (4, 5)), ("18:00", (4, 5)), ("16:00", (5, 6)))),
        race_pace_min_km=3, race_pace_share=0.2,
        race_pace_target_km=_by_vdot(5.0, (("28:00", 10), ("16:00", 16))),
        taper_race_pace=False,
        quality_free_days=6, long_free_days=10, race_days=RACE_DAYS_10K, reminder=(3, 20),
        tests=(),
        test_keep_ratio=1.0, test_grey_band=0.02,
        development_race_pace_every=2,
    ),
}


def road_goal(goal: str | None) -> RoadGoal | None:
    """Rules of the goal if it is a short road race (5 km, 10 km, half), otherwise None."""
    return GOALS.get(goal or "")


tuning.provide({
    "short_peak_scale": PEAK_SCALE,
    "taper_factor_w1": lambda goal=None: road_goal(goal).taper_factors[0],
    "taper_factor_race": lambda goal=None: road_goal(goal).taper_factors[1],
})
