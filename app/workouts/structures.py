"""Workout structures: how an effort is repeated, without a fixed size.

A structure describes a family of repeated workouts (rep type, usual rep lengths, number of
reps, recovery rule, intensity); the plan decides the dose (reps x length) for the goal, the
phase and the km budget (`app.plan.dosing`). See Help › Plan (stages 4-5).

Domains of this module (dose = work done at the domain intensity per workout):
- threshold / sub-threshold: 20-35 / 30-45 min, reps of ~3'30 to 16'  (Daniels T; Norwegian method)
- long MAS: 12-24 min, reps of 2' to 5'                               (Daniels I)
- race pace 5 km / 10 km / half marathon: km at race pace             (inference: no source gives a dose)
- short MAS (30/30, 45/15, 45/45 in sets; 200 m, 400 m): 8-16 min of work
- hills: 6-12 min of climbing, reps of 30 s to 2 min
- marathon pace (weekday workout): 6-16 km, reps of 3 to 16 km
- trail (V2-3.5, by HR zone / RPE, proposal § 4.6): short uphill 8-14 min (45 s-1'30), long uphill 15-40 min (5-10'),
  uphill tempo 30-60 min continuous, stair reps 8-16 min, power hike 30-90 min, downhill repeats 6-10 min (1'),
  slow downhill stairs 10-20 min                                       [assumption: Koop, Uphill Athlete, Roche]
Speed, the other hill workouts, the mixed workouts and the library-only race-pace entries remain library entries.
"""

from collections.abc import Callable
from dataclasses import dataclass

GOALS_ROAD = ("5k", "10k", "half", "marathon")
_DEV_SPEC = ("build", "specific", "taper")
_ALL_PREP = ("base", "build", "specific", "taper")
_SPECIFIC = ("specific", "taper")
_BASE_DEV = ("base", "build")

# Dose scaling per level (same factors as the long-run dosage): beginner / intermediate / advanced
LEVEL_FACTOR = {"beginner": 0.7, "intermediate": 0.85, "advanced": 1.0}


@dataclass(frozen=True)
class Structure:
    """`reps`: usual rep lengths (m if `rep_type` is "distance", s if "time"); `n_range`: number of
    reps (per set); `sets_range`: number of sets (reps per set x sets = total reps; `set_recovery_s` between
    sets); `pct_mas`: % of MAS for the intensity "mas"; `dose_range`: (low, peak) work per workout, in minutes (`dose_unit` "min") or km ("km"),
    scaled by the level; `rep_s_bounds`: valid rep duration (s) at the athlete's pace (None: no
    bound); `recovery`: (rep_s, n) -> recovery seconds (jog)."""

    id: str
    name: str
    category: str
    domain: str
    goals: tuple[str, ...]
    level: str
    intensity: str
    rep_type: str
    reps: tuple[int, ...]
    n_range: tuple[int, int]
    dose_range: tuple[float, float]
    dose_unit: str
    recovery: Callable[[float, int], int]
    phases: tuple[str, ...]
    description: str
    benefits: tuple[str, ...]
    when: str
    source: str
    rep_s_bounds: tuple[float, float] | None = None
    min_level_by_rep: tuple[tuple[int, str], ...] = ()  # (rep >= value, minimum level)
    warmup_min: int = 15
    replaces: tuple[str, ...] = ()  # library ids no longer drawn by the plan (kept in the Workouts tab)
    sets_range: tuple[int, int] = (1, 1)
    set_recovery_s: int | None = None
    pct_mas: float | None = None
    note: str | None = None  # note of the effort block (e.g. "jog down")
    recovery_by_rep: tuple[tuple[int, int], ...] = ()  # (rep >= value, recovery s): overrides `recovery`


def _rec_threshold_time(rep_s: float, n: int) -> int:
    return 60 if rep_s <= 360 else 120 if rep_s <= 600 else 180


def _rec_threshold_dist(rep_s: float, n: int) -> int:
    return 60 if rep_s <= 290 else 90 if rep_s <= 480 else 150


def _rec_sub(rep_s: float, n: int) -> int:
    return 60


def _rec_ratio(ratio: float, lo: int, hi: int) -> Callable[[float, int], int]:
    """Recovery = ratio x effort time, to 15 s, bounded."""
    return lambda rep_s, n: int(min(max(round(ratio * rep_s / 15) * 15, lo), hi))


def _rec_race(rep_s: float, n: int) -> int:
    """Race-pace reps: short for many reps, longer for long reps."""
    base = 60 if n >= 8 else 90 if rep_s <= 330 else 120 if rep_s <= 560 else 150
    return base if rep_s <= 900 else 180


def _rec_none(rep_s: float, n: int) -> int:
    return 0


def _rec_hills(rep_s: float, n: int) -> int:
    """Jog down: as long as the climb, at least 90 s."""
    return max(90, int(rep_s))


STRUCTURES: tuple[Structure, ...] = (
    # === Threshold ====================================================================
    Structure(
        "thr-time", "at threshold", "Threshold", "threshold", ("10k", "half", "marathon"), "intermediate",
        "threshold", "time", (300, 360, 480, 600, 720, 900), (2, 6), (20, 35), "min", _rec_threshold_time,
        _DEV_SPEC,
        "Threshold reps defined by their duration: practical on any course, recovery lengthens with the rep "
        "(Daniels' 5:1 work:rest for short reps).",
        ("Raises threshold pace (lactate)", "High-intensity endurance", "Pace control"),
        "Build and specific phases, once a week.",
        "Daniels — T tempo and threshold intervals",
        rep_s_bounds=(200, 960),
        replaces=("tempo-20", "tempo-30", "threshold-6x5", "threshold-3x10", "threshold-2x15"),
    ),
    Structure(
        "thr-dist", "at threshold", "Threshold", "threshold", ("10k", "half", "marathon"), "intermediate",
        "threshold", "distance", (1000, 1200, 1600, 2000, 3000), (2, 8), (20, 35), "min", _rec_threshold_dist,
        _DEV_SPEC,
        "Cruise intervals: threshold reps defined by their distance, short recoveries, more volume at "
        "threshold than a continuous tempo.",
        ("Threshold pace", "Volume at threshold with a low recovery cost", "Pace consistency"),
        "Build and specific phases, alternating with the time-based format.",
        "Daniels — cruise intervals",
        rep_s_bounds=(200, 960),
        replaces=("cruise-1600", "threshold-3x3200", "threshold-8x1000"),
    ),
    Structure(
        "sub-time", "at sub-threshold", "Threshold", "subthreshold", ("10k", "half", "marathon"),
        "intermediate", "subthreshold", "time", (360, 480, 600, 720), (3, 6), (30, 45), "min", _rec_sub, _ALL_PREP,
        "Norwegian-style sub-threshold, reps defined by their duration: slightly below threshold to "
        "accumulate volume at useful intensity without saturating.",
        ("High volume at useful intensity", "Raises the threshold without excessive fatigue"),
        "Base and build phases, as an introduction to threshold work or up to twice a week.",
        "Norwegian method (Bakken; Casado, Foster, Bakken & Tjelta 2023)",
        rep_s_bounds=(300, 780),
        replaces=("norw-4x8min",),
    ),
    Structure(
        "sub-dist", "at sub-threshold", "Threshold", "subthreshold", ("10k", "half", "marathon"), "advanced",
        "subthreshold", "distance", (1000, 1600, 2000, 3000), (3, 10), (30, 45), "min", _rec_sub, _ALL_PREP,
        "Norwegian-style sub-threshold, reps defined by their distance, 1 min recovery.",
        ("Volume at threshold", "Running economy at sustained pace"),
        "Base and build phases, alternating with the time-based format.",
        "Norwegian method (double threshold sessions)",
        rep_s_bounds=(240, 780),
        replaces=("norw-5x2000", "norw-10x1000"),
    ),
    # === Long MAS =====================================================================
    Structure(
        "mas-dist", "at I pace", "VO2max / MAS", "mas_long", ("5k", "10k", "half"), "intermediate",
        "interval", "distance", (600, 800, 1000, 1200, 1600), (3, 10), (12, 24), "min",
        _rec_ratio(0.7, 90, 180), _DEV_SPEC,
        "Long VO2max reps (2 to 5 min) defined by their distance, jog recovery of ~70 % of the effort time.",
        ("Develops VO2max", "Speed endurance"),
        "Build phase, once a week.",
        "Daniels — I intervals; Hansons; Pfitzinger (600-1600 m)",
        rep_s_bounds=(110, 310),
        min_level_by_rep=((1200, "advanced"),),
        replaces=("800x6", "1000x5", "1200x5"),
    ),
    Structure(
        "mas-time", "at VO2max", "VO2max / MAS", "mas_long", ("5k", "10k", "half", "marathon", "trail"),
        "intermediate", "interval", "time", (120, 180, 240, 300), (3, 8), (12, 24), "min",
        _rec_ratio(0.7, 90, 180), _DEV_SPEC,
        "Long VO2max reps defined by their duration: accessible without a track (Daniels' I intervals, "
        "Helgerud's 4 × 4 min).",
        ("Develops VO2max", "Practical on any course"),
        "Build phase, once a week.",
        "Daniels — I intervals; Helgerud et al. (2007) — 4 × 4 min",
        rep_s_bounds=(110, 310),
        replaces=("3min-x6", "4x4"),
    ),
    # === Race pace ====================================================================
    Structure(
        "rp-5k", "at 5 km pace", "Race pace", "race_5k", ("5k",), "intermediate", "5k", "distance",
        (800, 1000, 1200, 1500, 1600, 2000), (3, 10), (3.0, 6.5), "km", _rec_ratio(0.6, 90, 180), _SPECIFIC,
        "5 km pace reps: specific and VO2max at the same time; the dose rises along the block.",
        ("5 km pace", "VO2max"),
        "Build and 5 km specific phase.",
        "Classic — 5K pace repeats; Kiprun 5 km plans; Daniels (I pace ≤ 8 % of weekly volume)",
        replaces=("5k-6x1", "5k-3x1600", "5k-5x1000", "5k-3x1500"),
    ),
    Structure(
        "rp-10k", "at 10 km pace", "Race pace", "race_10k", ("10k",), "beginner", "10k", "distance",
        (1000, 1200, 1500, 1600, 2000, 2400, 3000), (3, 10), (5.0, 10.0), "km", _rec_race, _SPECIFIC,
        "10 km pace reps: the specific workout of the block; the dose rises from one workout to the next.",
        ("10 km pace", "Specific endurance", "Pace consistency"),
        "10 km specific phase.",
        "Classic — 10K pace repeats; Conseils-courseapied, RunMotion, Decathlon 10 km plans",
        replaces=("10k-5x1000", "10k-6x1000", "10k-4x1500", "10k-3x2000", "10k-4x2000", "10k-5x2", "10k-3x3",
                  "10k-10x1000"),
    ),
    Structure(
        "rp-half", "at half marathon pace", "Race pace", "race_half", ("half",), "beginner", "half", "distance",
        (1000, 1600, 2000, 2400, 3000, 4000, 5000, 6000, 7000), (2, 6), (6.0, 16.0), "km", _rec_race, _SPECIFIC,
        "Half marathon pace reps: from 1 km reps (beginner) to long blocks of 5-7 km.",
        ("Half marathon pace", "Specific endurance", "Confidence"),
        "Half marathon specific phase.",
        "Decathlon Coach, Conseils-courseapied, Pheidi half marathon plans; classic HMP intervals",
        min_level_by_rep=((4000, "advanced"), (3000, "intermediate")),
        replaces=("half-6x1000", "half-3x2000", "half-4x2000", "half-3x3", "half-2x5", "half-3x4000", "half-2x6",
                  "half-2x7"),
    ),
    # === Short MAS ====================================================================
    Structure(
        "mas-30-30", "at MAS (30 s / 30 s)", "VO2max / MAS", "mas_short", ("5k", "10k", "half"), "beginner",
        "mas", "time", (30,), (8, 12), (8, 16), "min", lambda rep_s, n: 30, _ALL_PREP,
        "30/30 at 105 % MAS in one to three sets: a lot of time near VO2max with limited fatigue.",
        ("Develops VO2max", "Running speed", "Tolerance to intensity"),
        "Base and build phases, once a week, or as maintenance.",
        "Billat; Decathlon — 30/30 at 105 % MAS; French-style MAS intervals",
        rep_s_bounds=(25, 100), warmup_min=20, sets_range=(1, 3), set_recovery_s=180, pct_mas=105,
        replaces=("30-30", "30-30-3x8"),
    ),
    Structure(
        "mas-45-15", "at MAS (45 s / 15 s)", "VO2max / MAS", "mas_short", ("5k", "10k", "half"), "intermediate",
        "mas", "time", (45,), (8, 12), (8, 16), "min", lambda rep_s, n: 15, _ALL_PREP,
        "45 s efforts at 100 % MAS with 15 s of recovery: the heart rate stays high throughout the set.",
        ("Prolonged time near VO2max", "Speed endurance", "Tolerance to acidity"),
        "Base and build phases, alternating with the 30/30.",
        "French Ministry of the Armed Forces — 2 × 10 × 45/15",
        rep_s_bounds=(25, 100), warmup_min=20, sets_range=(1, 3), set_recovery_s=180, pct_mas=100,
        replaces=("45-15",),
    ),
    Structure(
        "mas-45-45", "at MAS (45 s / 45 s)", "VO2max / MAS", "mas_short", ("5k", "10k", "half", "marathon"),
        "intermediate", "mas", "time", (45,), (8, 12), (8, 16), "min", lambda rep_s, n: 45, _ALL_PREP,
        "Short reps at MAS with as much recovery: more time at high intensity than the 30/30.",
        ("VO2max", "Top speed maintained"),
        "Base and build, or speed reminder in the specific block.",
        "Kiprun — half marathon and marathon plans",
        rep_s_bounds=(25, 100), warmup_min=20, sets_range=(1, 3), set_recovery_s=180, pct_mas=100,
        replaces=("45-45",),
    ),
    Structure(
        "mas-200", "at MAS", "VO2max / MAS", "mas_short", ("5k", "10k", "half"), "intermediate",
        "mas", "distance", (200,), (10, 20), (8, 16), "min", lambda rep_s, n: 45, _ALL_PREP,
        "Short, fast reps with a short recovery.",
        ("VO2max", "Speed and running economy", "Fast-twitch fibre recruitment"),
        "End of base (short MAS) and build phase, on the track.",
        "Decathlon — short intervals (95-110 % MAS)",
        rep_s_bounds=(25, 100), warmup_min=20, pct_mas=105,
        replaces=("200x15",),
    ),
    Structure(
        "mas-400", "at MAS", "VO2max / MAS", "mas_short", ("5k", "10k", "half"), "intermediate",
        "mas", "distance", (400,), (8, 14), (8, 16), "min", lambda rep_s, n: 75, _ALL_PREP,
        "Short intervals on the track: speed and aerobic power.",
        ("VO2max", "Pace consistency on the track"),
        "End of base (short MAS) and build phase.",
        "Decathlon — short intervals (95-110 % MAS); Hansons — 12 × 400 m (30-60 mi/wk)",
        rep_s_bounds=(25, 100), warmup_min=20, pct_mas=100,
        replaces=("400x12",),
    ),
    # === Hills ========================================================================
    Structure(
        "hills-time", "hill repeats", "Hills", "hills", ("5k", "10k", "half", "trail"), "beginner",
        "hill", "time", (30, 45, 60, 90, 120), (6, 15), (6, 12), "min", _rec_hills, _BASE_DEV,
        "Hill reps defined by their duration (6-8 % slope, dynamic climb, jog down): specific strength and "
        "power with less impact than on the flat; reps of 1 min or more work aerobic power.",
        ("Specific strength", "Aerobic power", "Less impact than on the flat"),
        "Base phase, in preparation for intervals; longer reps in the build phase.",
        "Classic — hill repeats",
        warmup_min=20, min_level_by_rep=((60, "intermediate"),), note="jog down",
        replaces=("hills-short", "hills-1min", "hills-long"),
    ),
    # === Trail (V2-3.5) ===============================================================
    Structure(
        "uphill-short", "short uphill reps", "Hills", "trail_uphill", ("trail",), "beginner",
        "uphill_z4", "time", (45, 60, 75, 90), (8, 12), (8, 14), "min", _rec_hills, _BASE_DEV,
        "Short climbs at HR zone 4-5 (a short steep hill, stairs, or a treadmill at 10-15 %), jog or walk down: "
        "climbing power and aerobic power with little impact.",
        ("Climbing power", "Aerobic power uphill", "Little impact"),
        "Base and build phases of a trail preparation.",
        "Koop — uphill intervals; Uphill Athlete — hill reps",
        warmup_min=20, note="jog / walk down",
    ),
    Structure(
        "uphill-long", "long uphill reps", "Hills", "trail_uphill", ("trail",), "intermediate",
        "uphill_z3", "time", (300, 420, 600), (3, 5), (15, 40), "min", _rec_ratio(0.6, 120, 300), _DEV_SPEC,
        "Long climbs at HR zone 3-4, close to race effort on the longest climbs: running or power hiking when the "
        "grade gets steep; a long climb or a treadmill.",
        ("Climbing endurance", "Race effort uphill", "Hiking-running transitions"),
        "Build and specific phases.",
        "Koop — long uphill intervals; Uphill Athlete — muscular endurance",
        warmup_min=20, note="easy down",
    ),
    Structure(
        "uphill-tempo", "uphill tempo", "Hills", "trail_uphill", ("trail",), "advanced",
        "uphill_z3", "time", (1800, 2700, 3600), (1, 1), (30, 60), "min", _rec_none, _SPECIFIC,
        "One continuous climb (or treadmill) at race effort, HR zone 3: the climbing pace of the race, for races "
        "of more than 40 km.",
        ("Climbing at race effort", "Fuelling and pacing uphill"),
        "Specific phase of long trail races.",
        "Koop — uphill tempo; Roche — sustained climbing",
        warmup_min=15,
    ),
    Structure(
        "stair-reps", "stair reps", "Hills", "trail_stairs", ("trail",), "beginner",
        "stairs", "time", (60, 90, 120, 150), (6, 12), (8, 16), "min", _rec_hills, _BASE_DEV,
        "Stair climbs at RPE 7-8 (building stairs, a stadium, a stair machine), walk or jog down: the city "
        "runner's hill; the vertical speed (m/h) shows the progress.",
        ("Climbing strength", "Cadence uphill", "Climbing without a hill"),
        "Base and build phases, urban training.",
        "Urban trail practice (stairs ladder sessions); Uphill Athlete",
        warmup_min=15, note="walk down",
    ),
    Structure(
        "power-hike", "power hike", "Hills", "trail_hike", ("trail",), "beginner",
        "power_hike", "time", (1800, 2700, 3600, 5400), (1, 1), (30, 90), "min", _rec_none, _DEV_SPEC,
        "Fast hiking on a steep grade (12-15 %, treadmill or mountain) at HR zone 2-3, poles if the race uses "
        "them: most of the climbing time of a long race is walked.",
        ("Hiking economy", "Climbing endurance at low cost", "Pole technique"),
        "Build and specific phases, and the taper (short).",
        "Uphill Athlete — power hiking; Koop",
        warmup_min=10,
    ),
    Structure(
        "downhill-reps", "downhill reps", "Hills", "trail_descent", ("trail",), "intermediate",
        "downhill", "time", (45, 60, 90), (6, 10), (6, 10), "min", _rec_ratio(2.5, 120, 240), ("build", "specific"),
        "Descents of about 1 min at a moderate-hard effort, relaxed, quick cadence, walk back up: trains the legs "
        "to brake (repeated-bout effect) and the technique.",
        ("Muscle resistance to descents", "Descending technique", "Less soreness on race day"),
        "Build and specific phases, every 2-3 weeks (descent schedule); never as a first big descent in the "
        "last 4 weeks.",
        "Proposal S 25-26, S 34-37; Maeo 2017 (repeated-bout effect)",
        warmup_min=15, note="walk back up",
    ),
    Structure(
        "downhill-stairs", "slow downhill stairs", "Hills", "trail_descent", ("trail",), "beginner",
        "downhill_slow", "time", (600, 900, 1200), (1, 1), (10, 20), "min", _rec_none, _ALL_PREP,
        "Walking or jogging down stairs slowly and under control, adding steps over the weeks without speeding "
        "up: an eccentric dose for runners without a long descent nearby.",
        ("Eccentric strength", "Descent without a mountain", "Small exposures before a race"),
        "All phases; small exposures (~100 m) stay allowed close to the race.",
        "Urban trail practice; proposal § 4.5 (small exposures)",
        warmup_min=10,
    ),
    # === Urban trail sessions (V2-4.7) =================================================
    Structure(
        "stair-ladder", "stair ladder", "Hills", "trail_stairs", ("trail",), "intermediate",
        "stairs", "time", (45, 60, 75), (4, 6), (12, 24), "min", _rec_hills, _DEV_SPEC,
        "Sets of stair climbs back to back (walk down between climbs), a longer rest between sets: more vertical "
        "per session than single reps, for runners whose stairs are short.",
        ("Vertical volume in the city", "Climbing endurance", "Pacing over repeated climbs"),
        "Build and specific phases, urban training.",
        "Urban trail practice (stair ladders); Uphill Athlete — stair sessions",
        warmup_min=15, note="walk down", sets_range=(2, 4), set_recovery_s=180,
    ),
    Structure(
        "treadmill-hike", "treadmill power hike", "Hills", "trail_hike", ("trail",), "beginner",
        "power_hike", "time", (300, 480, 600), (3, 6), (30, 60), "min", _rec_ratio(0.4, 90, 180), _DEV_SPEC,
        "Intervals of fast hiking at the treadmill's steepest incline (12-15 %, 5-6 km/h, hands off the rails), "
        "easy at 5 % in between: the race's walked climbs, indoors.",
        ("Hiking economy", "Climbing without a hill", "Steady vertical rate"),
        "Build and specific phases, weekdays without a hill.",
        "Uphill Athlete — treadmill hiking; proposal § 4.4 (treadmill conversion)",
        warmup_min=10, note="5 % easy between",
    ),
    Structure(
        "prefatigue-uphill", "pre-fatigued short climbs", "Hills", "trail_uphill", ("trail",), "intermediate",
        "uphill_z4", "time", (30, 45, 60), (3, 5), (8, 16), "min", _rec_hills, _DEV_SPEC,
        "Before each set, 3 min of step-ups and split squats, then short climbs at HR zone 4: the legs reach the "
        "fatigue of a long climb on a hill that lasts under 2 min.",
        ("Climbing strength under fatigue", "Long-climb stimulus on a short hill", "Muscular endurance"),
        "Build and specific phases, when the longest climb nearby lasts under 2 min.",
        "Campus Coach — muscle pre-fatigue (FAQ); proposal A § 2",
        warmup_min=15, note="3 min step-ups / split squats before each set", sets_range=(3, 4), set_recovery_s=240,
    ),
    # === Marathon pace ================================================================
    Structure(
        "mp-dist", "at marathon pace", "Race pace", "race_mp", ("marathon",), "intermediate", "marathon",
        "distance", (3000, 4000, 5000, 6000, 8000, 10000, 16000), (1, 4), (6.0, 16.0), "km", _rec_none, _SPECIFIC,
        "Marathon pace reps from 3 km to a single continuous block of 16 km: the most specific workout of "
        "a preparation; 2-3 min of jog between reps.",
        ("Automating marathon pace", "Economy at the target pace", "Volume at marathon pace"),
        "Marathon specific phase and taper (shortest variants).",
        "Pfitzinger — MP runs; Hansons — marathon pace tempo; classic MP repeats",
        min_level_by_rep=((5000, "advanced"),), recovery_by_rep=((0, 120), (4001, 180)),
        replaces=("mp-16km", "mp-2x8", "mp-tempo-8km", "mp-4x3", "mp-3x2"),
    ),
)

STRUCTURES_BY_ID = {s.id: s for s in STRUCTURES}
REPLACED_IDS = frozenset(i for s in STRUCTURES for i in s.replaces)
