"""Tuning: the parameters of the plan generation that an advanced user may change (Tuning tab).

Single registry of the adjustable parameters: key, stage, bounds, advised range, definition, effect of a higher / lower value, source.
The default value of each parameter is the constant of the module that computes it (no copy): that module
declares it with `provide` (e.g. `tuning.provide({"weekly_increase": WEEKLY_INCREASE})`), so this registry
imports none of the plan modules. A parameter left alone behaves exactly as before.

Reading: the modules call `get(key, goal)`; the value is the override of the plan being computed, else
the default. The overrides of a plan are placed in a context variable (`using`, app.workouts.tuning_context)
by `service.plan_payload`: a saved plan keeps its own overrides (frozen when it is saved), so changing the
tuning later never changes a saved plan, nor the way it is updated.

Overrides are stored as `{key: value}`, or `{key: {goal: value}}` for the parameters that depend on
the goal. Only the values that differ from the default are kept. The Tuning tab itself (description,
validation, snapshot of a plan's values) is app.plan.tuning_tab."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.workouts import tuning_context
from app.workouts.tuning_context import PACES_KEY, ZONES_KEY, fixed_paces, pace_signature, pace_zone  # noqa: F401  (part of the API)

ROAD_GOALS = ("5k", "10k", "half", "marathon")
TRAIL_GOALS = ("trail-xxs", "trail-xs", "trail-s", "trail-m", "trail-l", "trail-xl", "trail-xxl")  # app.plan.trail_goals
GOALS = ROAD_GOALS + TRAIL_GOALS
MATRIX_GOALS = ROAD_GOALS  # table of quality categories: road goals (trail draws its structures by domain, trail_content)
GROUPS = ("Macro phases", "Week budget", "Week training needs", "Long efforts", "D+ and descent", "Advanced")
PHASES = ("base", "build", "specific", "taper")
QUALITY_CATEGORIES = ("VO2max / MAS", "Threshold", "Race pace", "Hills", "Speed", "Mixed")  # categories of the workout library
MATRIX_KEY = "quality_phases"  # override: {goal: {phase: [[categories of Q1], [categories of Q2]]}}
TYPES_KEY = "maintenance_types"  # override: quality workout types of a maintenance plan (app.plan.maintenance.TYPES)


@dataclass(frozen=True)
class Param:
    key: str
    group: str  # one of GROUPS (stage of the plan pipeline)
    label: str
    kind: str  # "int" or "float"
    unit: str
    lo: float  # hard bounds: a value outside is refused
    hi: float
    advised: tuple[float, float]  # advised range: outside, the value is accepted and flagged
    definition: str
    higher: str  # effect of a higher value
    lower: str  # effect of a lower value
    source: str
    goals: tuple[str, ...] = ()  # non-empty: one value per goal
    applies: tuple[str, ...] = ()  # goals it changes when not `goals`; empty: all goals (checked by the tests)


def _p(**kw) -> Param:
    return Param(**kw)


PARAMS: tuple[Param, ...] = (
    # ----- Macro phases -----
    _p(key="taper_weeks", group="Macro phases", label="Taper weeks", kind="int", unit="weeks", lo=1, hi=3, advised=(1, 3),
       definition="Weeks of reduced volume",
       higher="Fresher, fewer load weeks",
       lower="More training, less rest",
       source="Bosquet 2007 (2 weeks, -41 to -60 % volume); Smyth & Lawlor 2021 (3 weeks, marathon); Pfitzinger", goals=ROAD_GOALS),
    _p(key="peak_km", group="Macro phases", label="Peak volume, no target time", kind="float", unit="km/week",
       lo=20, hi=200, advised=(45, 130),
       definition="Marathon weekly peak",
       higher="Steeper ramp, longer runs",
       lower="Gentler ramp, shorter runs",
       source="Published plans (Pfitzinger 18/55 to 18/70, Hansons, French plans) [inference]", goals=("marathon",)),
    _p(key="peak_max_growth", group="Macro phases", label="Maximum peak growth", kind="float", unit="x current volume",
       lo=1.1, hi=3.0, advised=(1.3, 2.0),
       definition="Peak vs. current volume (more allowed over 16 weeks)",
       higher="Bigger build allowed",
       lower="Stays near today's volume",
       source="Application rule [inference]"),
    _p(key="prior_peak_margin", group="Macro phases", label="Peak vs. volume already held", kind="float",
       unit="x prior peak", lo=1.0, hi=1.5, advised=(1.05, 1.25),
       definition="Largest peak, compared with your best past block",
       higher="Can exceed past volumes",
       lower="Stays within past volumes",
       source="Application rule [inference]"),
    _p(key="peak_lead_weeks", group="Macro phases", label="Weeks at peak", kind="int", unit="weeks", lo=1, hi=8, advised=(2, 6),
       definition="Weeks at peak before taper",
       higher="Longer plateau",
       lower="Increase lasts longer",
       source="Pfitzinger (plateau before the taper) [inference]"),
    _p(key="weekly_increase", group="Macro phases", label="Weekly increase, no history", kind="float", unit="/week",
       lo=0.02, hi=0.25, advised=(0.05, 0.12),
       definition="Max weekly increase",
       higher="Peak sooner, bigger jumps",
       lower="Smoother, needs more weeks",
       source="10 % rule of thumb [inference]"),
    _p(key="return_increase", group="Macro phases", label="Weekly increase, return", kind="float",
       unit="/week", lo=0.02, hi=0.30, advised=(0.05, 0.15),
       definition="Max weekly increase, up to a volume already held",
       higher="Faster return",
       lower="Slower return",
       source="Application rule [inference]"),
    _p(key="above_prior_increase", group="Macro phases", label="Weekly increase, beyond capacity", kind="float",
       unit="/week", lo=0.01, hi=0.20, advised=(0.03, 0.10),
       definition="Max weekly increase, above a volume already held",
       higher="Peak sooner, more risk",
       lower="Smoother, may miss peak",
       source="Application rule [inference]"),
    _p(key="recovery_week_factor", group="Macro phases", label="Recovery week volume", kind="float", unit="x load week",
       lo=0.5, hi=1.0, advised=(0.7, 0.9),
       definition="Share of the load week (90 % at most)",
       higher="More km, less rest",
       lower="Fewer km, more rest",
       source="Common practice (-20 %)"),
    _p(key="ramp_max_factor", group="Macro phases", label="Maximum load week jump", kind="float", unit="x previous load week",
       lo=1.02, hi=1.4, advised=(1.05, 1.2),
       definition="Load week vs. previous one, or the minimum step below if larger",
       higher="Bigger jumps allowed",
       lower="Smaller jumps",
       source="Application rule [inference]"),
    _p(key="ramp_min_step_km", group="Macro phases", label="Minimum load week step", kind="float", unit="km",
       lo=0, hi=10, advised=(1, 5),
       definition="Step always allowed (km)",
       higher="Low volumes grow faster",
       lower="Low volumes grow slower",
       source="Application rule [inference]"),
    _p(key="specific_weeks_min", group="Macro phases", label="Specific block, shortest", kind="int", unit="weeks", lo=1, hi=12,
       advised=(2, 10), goals=ROAD_GOALS,
       definition="Fewest specific weeks",
       higher="More race-specific weeks",
       lower="More base and build",
       source="McMillan, Pfitzinger (marathon plateau of 8-9 weeks); road tables [inference]"),
    _p(key="specific_weeks_max", group="Macro phases", label="Specific block, longest", kind="int", unit="weeks", lo=1, hi=14,
       advised=(3, 12), goals=ROAD_GOALS,
       definition="Most specific weeks",
       higher="Longer block, long preps",
       lower="Block capped earlier",
       source="McMillan, Pfitzinger; road tables [inference]"),
    _p(key="specific_share", group="Macro phases", label="Specific block share", kind="float", unit="share", lo=0.1, hi=0.8,
       advised=(0.25, 0.6), goals=ROAD_GOALS,
       definition="Share of weeks before taper (60 % at most)",
       higher="Block starts earlier",
       lower="More base and build",
       source="Application rule [inference]"),
    # ----- Week budget -----
    _p(key="long_share", applies=("marathon",), group="Week budget", label="Long run share", kind="float", unit="share",
       lo=0.15, hi=0.50, advised=(0.25, 0.35),
       definition="Share of week, early in plan",
       higher="Longer long runs",
       lower="Shorter long runs",
       source="Pfitzinger, Hansons (25-35 %)"),
    _p(key="long_share_peak", group="Week budget", label="Long run share at peak", kind="float", unit="share",
       lo=0.20, hi=0.55, advised=(0.30, 0.45), goals=("marathon",),
       definition="Share of week, specific block",
       higher="Longer peak long runs",
       lower="Shorter peak long runs",
       source="Pfitzinger [inference]"),
    _p(key="long_share_taper", applies=ROAD_GOALS, group="Week budget", label="Long run share, taper", kind="float", unit="share",
       lo=0.15, hi=0.50, advised=(0.25, 0.40),
       definition="Share of week in the taper",
       higher="Long runs stay long",
       lower="Long runs shrink",
       source="Application rule [inference]"),
    _p(key="long_max_share", applies=("marathon",), group="Week budget", label="Maximum long run share", kind="float", unit="share",
       lo=0.30, hi=0.60, advised=(0.35, 0.50),
       definition="Largest share of the week",
       higher="Long run can dominate",
       lower="Protects the easy runs",
       source="Application rule [inference]"),
    _p(key="long_max_km", group="Week budget", label="Maximum long run distance", kind="float", unit="km", lo=8, hi=45,
       advised=(10, 35), goals=("marathon",),
       definition="Cap of the long run, except the peak one (marathon)",
       higher="Longer long runs",
       lower="Shorter long runs",
       source="Pfitzinger (up to 32 km), Hansons"),
    _p(key="long_peak_km", group="Week budget", label="Peak long run distance", kind="float", unit="km", lo=20, hi=42,
       advised=(28, 36), goals=("marathon",),
       definition="Long run 4 weeks before the race, whatever the maximum",
       higher="Longer, heavier week",
       lower="Shorter peak run",
       source="Pfitzinger (32-35 km), Hansons (26 mi cap) [inference]"),
    _p(key="long_step", applies=ROAD_GOALS, group="Week budget", label="Long run progression", kind="float", unit="x longest recent run",
       lo=1.0, hi=1.5, advised=(1.05, 1.2),
       definition="Vs. longest recent run",
       higher="Faster, riskier",
       lower="Slower progression",
       source="+10 % rule of thumb [inference]"),
    _p(key="recovery_long_factor", applies=ROAD_GOALS, group="Week budget", label="Long run, recovery week", kind="float",
       unit="x previous long run", lo=0.5, hi=1.0, advised=(0.7, 0.9),
       definition="Vs. the last long run",
       higher="Almost no cut",
       lower="Shorter long run",
       source="Application rule [inference]"),
    _p(key="mp_long_peak_km", applies=("marathon",), group="Week budget", label="Marathon pace in long run", kind="float", unit="km",
       lo=0, hi=32, advised=(10, 24),
       definition="MP km, last block (D-21)",
       higher="More specific long runs",
       lower="Easier runs (0 = none)",
       source="Pfitzinger (12-14 mi), Arphysio (18 km)"),
    # ----- Week training needs -----
    _p(key="quality_share", group="Week training needs", label="Share of each quality workout", kind="float", unit="share of the week",
       lo=0.1, hi=0.35, advised=(0.15, 0.3),
       definition="Share of the weekly volume",
       higher="Longer quality workouts",
       lower="Shorter, more easy km",
       source="Pfitzinger, Daniels (about 20 %) [inference]"),
    _p(key="quality_max_share", group="Week training needs", label="Quality volume cap", kind="float", unit="share of the week",
       lo=0.2, hi=0.6, advised=(0.3, 0.5),
       definition="All quality vs. the week (the 1st is always kept)",
       higher="2nd quality kept longer",
       lower="2nd quality dropped sooner",
       source="Application rule [inference]"),
    _p(key="q2_min_weekly_km", group="Week training needs", label="Volume for a 2nd quality", kind="float", unit="km/week",
       lo=15, hi=60, advised=(25, 50),
       definition="Weekly km needed, km-effort in trail (5 km to half with 3 runs: 20 km)",
       higher="2nd quality in fewer weeks",
       lower="2nd quality in more weeks",
       source="Application rule [inference]"),
    _p(key="specific_speed_every", applies=("10k", "half", "marathon"), group="Week training needs", label="Speed work, specific block", kind="int",
       unit="2nd workouts", lo=1, hi=6, advised=(1, 4),
       definition="2nd quality is VO2max / MAS 1 time in N",
       higher="Less VO2max / MAS, more threshold",
       lower="More VO2max / MAS (1 = always)",
       source="McMillan, Pfitzinger (speed kept at a low frequency) [inference]"),
    _p(key="single_quality_alternate", applies=ROAD_GOALS, group="Week training needs", label="Single quality, alternate with Q2",
       kind="int", unit="0 off / 1 on", lo=0, hi=1, advised=(0, 1),
       definition="1-quality week uses Q2 too",
       higher="Q1 alternates with Q2 family",
       lower="Q1 categories only",
       source="French 3-workout plans (alternating families) [inference]"),
    _p(key="recovery_dose_factor", group="Week training needs", label="Quality dose, recovery week", kind="float",
       unit="x load week", lo=0.3, hi=1.0, advised=(0.5, 0.8),
       definition="Threshold / long MAS dose",
       higher="Harder recovery weeks",
       lower="Lighter recovery weeks",
       source="Application rule [inference]"),
    _p(key="dose_window", group="Week training needs", label="Dose window (allowed gap)", kind="float", unit="+/- share",
       lo=0.05, hi=0.5, advised=(0.1, 0.3),
       definition="Gap around the dose target",
       higher="More workout variety",
       lower="Closer to the dose ramp",
       source="Application rule [inference]"),
    # ----- Advanced (finer rules: taper volumes, short-race peak, easy runs, dosing) -----
    _p(key="taper_factor_w1", group="Advanced", label="Taper volume, week before the race", kind="float",
       unit="x peak", lo=0.5, hi=1.0, advised=(0.7, 0.9),
       definition="W-1 volume vs. peak",
       higher="Less rest before the race",
       lower="Fresher, less volume",
       source="Mujika & Padilla 2003 (taper -40 to -60 %) [inference]", goals=("5k", "10k", "half")),
    _p(key="taper_factor_race", group="Advanced", label="Taper volume, race week", kind="float",
       unit="x peak", lo=0.3, hi=0.9, advised=(0.4, 0.7),
       definition="Race-week volume vs. peak (its set workouts stay)",
       higher="More running in race week",
       lower="Fresher on race day",
       source="Mujika & Padilla 2003 (taper -40 to -60 %) [inference]", goals=("5k", "10k", "half")),
    _p(key="short_peak_scale", applies=("5k", "10k", "half"), group="Advanced", label="Peak volume, short races",
       kind="float", unit="x guide", lo=0.6, hi=1.5, advised=(0.8, 1.2),
       definition="Scale of the level guide and cap",
       higher="Bigger peak weeks",
       lower="Smaller peak weeks",
       source="Guides per level and runs per week (road_goals.py) [inference]"),
    _p(key="easy_max_share", group="Advanced", label="Longest easy run, share of volume", kind="float",
       unit="share of week", lo=0.15, hi=0.4, advised=(0.2, 0.3),
       definition="Easy-run cap vs. weekly volume",
       higher="Longer easy runs, slightly more volume",
       lower="Shorter easy runs, slightly less volume",
       source="Application rule [inference]"),
    _p(key="easy_max_km", group="Advanced", label="Longest easy run", kind="float", unit="km",
       lo=8, hi=30, advised=(14, 24),
       definition="Easy-run distance cap",
       higher="Medium-long runs allowed",
       lower="Shorter easy runs",
       source="Application rule (beyond: medium-long run) [inference]"),
    _p(key="easy_max_long_ratio", group="Advanced", label="Easy run vs. long run", kind="float", unit="x long run",
       lo=0.5, hi=1.0, advised=(0.6, 0.9),
       definition="Easy-run cap vs. the long run",
       higher="Easy runs close to the long run",
       lower="Long run stands out more",
       source="Application rule [inference]"),
    _p(key="threshold_weekly_cap", group="Advanced", label="Threshold work cap", kind="float",
       unit="share of week", lo=0.05, hi=0.2, advised=(0.08, 0.12),
       definition="Threshold km per session vs. week (the smallest workout stays)",
       higher="Longer threshold sessions",
       lower="Shorter threshold sessions",
       source="Daniels (T pace about 10 % of the week)"),
    _p(key="mas_weekly_cap", group="Advanced", label="Long MAS work cap", kind="float",
       unit="share of week", lo=0.04, hi=0.15, advised=(0.06, 0.1),
       definition="I-pace km per session vs. week (the smallest workout stays)",
       higher="Longer interval sessions",
       lower="Shorter interval sessions",
       source="Daniels (I pace about 8 % of the week)"),
    _p(key="mas_weekly_cap_km", group="Advanced", label="Long MAS work cap, distance", kind="float", unit="km",
       lo=4, hi=15, advised=(8, 12),
       definition="I-pace km per session (the smallest workout stays)",
       higher="Bigger interval sessions possible",
       lower="Interval sessions kept short",
       source="Daniels (I pace at most 10 km)"),
    _p(key="window_min_variants", group="Advanced", label="Variants per workout structure", kind="int",
       unit="variants", lo=2, hi=8, advised=(3, 6),
       definition="Fewest sizes kept in the dose window",
       higher="More variety, looser dose",
       lower="Closer to the dose, more repeats",
       source="Application rule [inference]"),
)

TRAIL_PARAMS: tuple[Param, ...] = (
    # ----- Trail (2.0.0, V2-3.10): trail goals only -----
    _p(key="trail_long_week_share", applies=TRAIL_GOALS, group="Long efforts", label="Long effort, share of the week",
       kind="float", unit="x week volume", lo=0.4, hi=0.8, advised=(0.5, 0.7),
       definition="Longest single effort vs. the week, in km-effort (back-to-back weekends go beyond)",
       higher="Longer long efforts in small weeks",
       lower="Long efforts kept shorter, more weekday running",
       source="Koop (Training Essentials for Ultrarunning); application rule [assumption]"),
    _p(key="trail_light_share", applies=TRAIL_GOALS, group="Long efforts", label="Long run between long efforts", kind="float",
       unit="x longest effort", lo=0.4, hi=0.9, advised=(0.5, 0.75),
       definition="Long run of the weeks between two long efforts",
       higher="More time on feet every week",
       lower="Easier weeks between long efforts",
       source="Koop (one or two long efforts a month near the maximum, the others at 50-75 %) [assumption]"),
    _p(key="trail_max_step", applies=TRAIL_GOALS, group="Long efforts", label="Largest long effort increase", kind="float",
       unit="x longest so far", lo=1.05, hi=1.4, advised=(1.1, 1.25),
       definition="Largest step of a long effort over the longest one already placed",
       higher="Faster climb to the longest effort",
       lower="Slower, safer progression",
       source="Koop steps (+20 %, +10 %, +5 %) [assumption]"),
    _p(key="trail_b2b_share", applies=TRAIL_GOALS[3:], group="Long efforts", label="Back-to-back second day", kind="float",
       unit="x first day", lo=0.3, hi=0.9, advised=(0.5, 0.7),
       definition="Second day of a back-to-back weekend vs. the first",
       higher="Harder weekends, more fatigue resistance",
       lower="Lighter second day",
       source="Category table (M: 5 h + 3 h; L: 6 h + 4 h) [assumption]"),
    _p(key="trail_gain_ramp", applies=TRAIL_GOALS, group="D+ and descent", label="Weekly D+ ramp", kind="float",
       unit="x previous load week", lo=1.05, hi=1.3, advised=(1.1, 1.2),
       definition="Largest D+ increase from one load week to the next",
       higher="Peak D+ reached sooner",
       lower="Slower D+ build",
       source="Proposal § 4.5 (D+ channel ≤ +15 %/week) [assumption]"),
    _p(key="trail_gain_start_share", applies=TRAIL_GOALS, group="D+ and descent", label="First week D+", kind="float",
       unit="x peak D+", lo=0.1, hi=0.8, advised=(0.25, 0.5),
       definition="D+ of the first week vs. the peak weekly D+ (no D+ history read yet)",
       higher="More climbing from the start",
       lower="Gentler start in D+",
       source="Application rule [assumption]"),
    _p(key="trail_long_gain_share", applies=TRAIL_GOALS, group="D+ and descent", label="D+ of the long run", kind="float",
       unit="x week D+", lo=0.2, hi=0.8, advised=(0.4, 0.6),
       definition="Share of the week's D+ carried by the long run",
       higher="More climbing on the weekend",
       lower="Less climbing on the weekend",
       source="Application rule [assumption]"),
    _p(key="trail_descent_every", applies=TRAIL_GOALS, group="D+ and descent", label="Weeks between big descents", kind="int", unit="weeks",
       lo=2, hi=6, advised=(2, 4),
       definition="Fewest weeks from one big-descent long run to the next",
       higher="Fewer big descents",
       lower="More frequent descent stimulus",
       source="Proposal § 4.5; Maeo 2017 (repeated-bout effect lasts weeks) [assumption]"),
    _p(key="trail_gut_carbs_max", applies=TRAIL_GOALS[2:], group="Advanced", label="Carbohydrate practice, final dose", kind="int",
       unit="g/h", lo=40, hi=120, advised=(60, 100),
       definition="Carbohydrate per hour reached on the last specific long efforts",
       higher="More race-day fuel trained",
       lower="Lighter fuelling practice",
       source="Proposal § 4.3 (60 → 80-90 g/h over ≥ 4 weeks, S 45-46) [assumption]"),
)
PARAMS = PARAMS + TRAIL_PARAMS
BY_KEY = {p.key: p for p in PARAMS}
# Parameters a maintenance plan reads, whatever the races they apply to
MAINTENANCE_KEYS = frozenset({
    "recovery_week_factor", "long_share", "long_max_share", "long_max_km", "long_step", "recovery_long_factor", "quality_share",
    "quality_max_share", "easy_max_share", "easy_max_km", "easy_max_long_ratio", "threshold_weekly_cap", "mas_weekly_cap",
    "mas_weekly_cap_km"})

# Presets of the Tuning tab: a whole set of overrides, applied in place of the current one. Values inside the
# advised ranges: slower or faster volume growth, peak and quality dose (checked by the tests).
PRESETS: dict[str, dict] = {
    "cautious": {
        "label": "Cautious", "hint": "slower volume growth, smaller peak, lighter quality workouts",
        "overrides": {"weekly_increase": 0.07, "return_increase": 0.08, "above_prior_increase": 0.03,
                      "peak_max_growth": 1.4, "ramp_max_factor": 1.08, "recovery_week_factor": 0.75,
                      "long_step": 1.07, "quality_share": 0.17, "quality_max_share": 0.35,
                      "short_peak_scale": 0.9, "threshold_weekly_cap": 0.08, "mas_weekly_cap": 0.07,
                      "mas_weekly_cap_km": 8.0},
    },
    "default": {"label": "Default", "hint": "the values of the application", "overrides": {}},
    "ambitious": {
        "label": "Ambitious", "hint": "faster volume growth, bigger peak, larger quality workouts",
        "overrides": {"weekly_increase": 0.12, "return_increase": 0.15, "above_prior_increase": 0.08,
                      "peak_max_growth": 1.8, "ramp_max_factor": 1.16, "recovery_week_factor": 0.85,
                      "long_step": 1.15, "quality_share": 0.25, "quality_max_share": 0.45,
                      "short_peak_scale": 1.1, "threshold_weekly_cap": 0.12, "mas_weekly_cap": 0.1,
                      "mas_weekly_cap_km": 12.0},
    },
}

_DEFAULTS: dict[str, Callable[[str | None], float]] = {}


def by_goal(table: dict, fallback: float | None = None) -> Callable[[str | None], float]:
    """Default read in a table by goal; `fallback` for a goal absent from the table."""
    def default(goal: str | None = None) -> float:
        value = table.get(goal)
        return fallback if value is None else value
    return default


def provide(defaults: dict) -> None:
    """Declare the defaults of parameters, from the module that owns their constants:
    {key: value} or {key: function(goal) -> value} (see `by_goal`)."""
    for key, value in defaults.items():
        if key not in BY_KEY:
            raise KeyError(f"unknown tuning parameter: {key}")
        _DEFAULTS[key] = value if callable(value) else (lambda goal=None, v=value: v)


def default(key: str, goal: str | None = None) -> float:
    try:
        return _DEFAULTS[key](goal)
    except KeyError:
        if key in BY_KEY and key not in _DEFAULTS:
            raise LookupError(f"no default declared for the tuning parameter {key!r}: import the module "
                              "that provides it (see tests/plan/test_tuning.py, test_defaults_are_provided_where_read)") from None
        raise


def get(key: str, goal: str | None = None) -> float:
    """Value of a parameter for the plan being computed: its override, else its default."""
    param = BY_KEY[key]
    override = tuning_context.ACTIVE.get()
    if override and key in override:
        value = override[key]
        if param.goals:
            value = value.get(goal) if isinstance(value, dict) else None
        if value is not None:
            return value
    return default(key, goal)


def overridden(key: str) -> bool:
    """The plan being computed has its own value for this parameter."""
    return key in (tuning_context.ACTIVE.get() or {})


@contextmanager
def using(overrides: dict | None) -> Iterator[None]:
    """Overrides of the plan being computed (None or empty: the defaults)."""
    token = tuning_context.ACTIVE.set(overrides or None)
    try:
        yield
    finally:
        tuning_context.ACTIVE.reset(token)


def maintenance_types() -> list[str] | None:
    """Quality workout types of a maintenance plan set in the Tuning table, None if not set."""
    return (tuning_context.ACTIVE.get() or {}).get(TYPES_KEY)


def matrix_cell(goal: str, phase: str) -> tuple[list[str], list[str]] | None:
    """Categories (Q1, Q2) of a phase set in the Tuning table for the plan being computed, None if not set."""
    cell = (((tuning_context.ACTIVE.get() or {}).get(MATRIX_KEY) or {}).get(goal) or {}).get(phase)
    return (list(cell[0]), list(cell[1])) if cell else None
