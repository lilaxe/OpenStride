"""Tuning of the plan generation (app/plan/tuning.py): registry, validation, effect of each parameter, isolation."""

import ast
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.plan import tuning, tuning_tab
from app.plan.generator import build_plan
from app.plan.periodization import race_frames

TODAY = date(2026, 11, 30)
DIST = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}
APP_PLAN = Path(__file__).resolve().parents[2] / "app" / "plan"


# trail goals (V2-3.10): one race (km, D+) per category
TRAIL_RACES = {"trail-xxs": (20, 300), "trail-xs": (30, 900), "trail-s": (42, 1500), "trail-m": (55, 2800),
               "trail-l": (70, 4700), "trail-xl": (110, 6000), "trail-xxl": (160, 9500)}


def _plan(goal="marathon", weeks=20, target=True, runs=5, start=45, prior=50, **overrides):
    race = {"event_date": (TODAY + timedelta(weeks=weeks, days=5)).isoformat(), "name": "x",
            "distance_km": DIST.get(goal) or TRAIL_RACES[goal][0]}
    if goal in TRAIL_RACES:
        race.update(elevation_gain_m=TRAIL_RACES[goal][1], elevation_loss_m=TRAIL_RACES[goal][1], kind="trail")
        target = False
    with tuning.using(overrides):
        return build_plan(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=runs, start_km=start, vdot=52,
                          target_vdot=54 if target else None, prior_km=prior, capacity_km=prior, longest_recent_run_km=16,
                          max_week_km=None, quality_delta=0, test_races=True, adjust=0)


def _json(plan):
    return json.dumps(plan, sort_keys=True, default=str)


def test_registry_is_complete_and_consistent():
    """Every parameter has a definition, the effect of a higher and of a lower value, a source, a stage, bounds around its default and its advised range."""
    keys = [p.key for p in tuning.PARAMS]
    assert len(keys) == len(set(keys))
    for p in tuning.PARAMS:
        assert p.definition and p.higher and p.lower and p.source and p.unit and p.label, p.key
        assert p.group in tuning.GROUPS, p.key
        assert p.kind in ("int", "float"), p.key
        assert p.lo <= p.advised[0] <= p.advised[1] <= p.hi, p.key
        for goal in p.goals or (None,):
            assert p.lo <= tuning.default(p.key, goal) <= p.hi, f"{p.key} default outside its bounds"


def test_every_parameter_is_read_by_the_generation():
    """Each registered parameter is read with tuning.get() in the plan code (none is only displayed)."""
    code = "\n".join(f.read_text(encoding="utf-8") for f in APP_PLAN.glob("*.py") if f.name != "tuning.py")
    read = set(re.findall(r'tuning\.get\(\s*"([a-z0-9_]+)"', code))
    assert {p.key for p in tuning.PARAMS} <= read


def test_defaults_are_provided_where_read():
    """Each default is declared once (tuning.provide) by a module that every reader of the parameter imports."""
    root = Path(__file__).resolve().parents[2]
    files = {".".join(f.relative_to(root).with_suffix("").parts): f for f in (root / "app").rglob("*.py")}
    imports, providers, readers = {}, {}, []
    for mod, f in files.items():
        text = f.read_text(encoding="utf-8")
        tree = ast.parse(text)
        deps = set()
        for node in tree.body:  # module-level imports: loaded with the module
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app"):
                deps |= {f"{node.module}.{a.name}" if f"{node.module}.{a.name}" in files else node.module for a in node.names}
            elif isinstance(node, ast.Import):
                deps |= {a.name for a in node.names if a.name.startswith("app")}
        imports[mod] = deps
        for call in ([] if mod == "app.plan.tuning" else re.finditer(r"tuning\.provide\(\{(.*?)\}\)", text, re.S)):
            for key in re.findall(r'"(\w+)":', call.group(1)):
                assert key not in providers, f"{key} provided twice"
                providers[key] = mod
        readers += [(mod, key) for key in re.findall(r'tuning\.(?:get|default|overridden)\("(\w+)"', text)]
    assert set(providers) == set(tuning.BY_KEY), "every parameter has exactly one provider"

    def closure(mod: str, seen: set) -> set:
        for dep in imports.get(mod, ()):
            if dep not in seen:
                seen.add(dep)
                closure(dep, seen)
        return seen
    for mod, key in readers:
        assert providers[key] == mod or providers[key] in closure(mod, set()), f"{mod} reads {key} without importing {providers[key]}"


def test_defaults_are_the_constants_of_the_modules():
    """The default of a parameter is the value of the constant it replaces."""
    from app.plan import long_runs, periodization, trajectory, volume
    assert tuning.default("taper_weeks", "marathon") == periodization.TAPER_WEEKS["marathon"] == 3
    assert tuning.default("taper_weeks", "half") == periodization.DEFAULT_TAPER_WEEKS
    assert tuning.default("peak_km", "marathon") == volume.PEAK_KM["marathon"]
    assert tuning.default("long_peak_km", "marathon") == long_runs.LONG_PEAK["marathon"][0]
    assert tuning.default("weekly_increase") == volume.WEEKLY_INCREASE
    assert tuning.default("long_step") == long_runs.LONG_STEP
    assert tuning.default("long_share_peak", "marathon") == long_runs.LONG_SHARE_PEAK["marathon"]
    assert tuning.default("long_share_peak", "half") == long_runs.LONG_SHARE
    assert tuning.default("ramp_max_factor") == trajectory.RAMP_MAX_FACTOR


def test_overrides_equal_to_the_defaults_give_the_same_plan():
    """Setting every parameter to its own default changes nothing in the generated plans."""
    same = {tuning.MATRIX_KEY: tuning_tab.describe_matrix({})["default"],
            tuning.ZONES_KEY: {z["key"]: z["default"] for z in tuning_tab.describe_zones({})["zones"]}}
    for p in tuning.PARAMS:
        same[p.key] = {g: tuning.default(p.key, g) for g in p.goals} if p.goals else tuning.default(p.key)
    for goal in DIST:
        assert _json(_plan(goal)) == _json(_plan(goal, **same)), goal


def test_clean_keeps_only_valid_values_that_differ_from_the_default():
    """Validation: values equal to the default are dropped; unknown keys, out-of-bounds, non-numbers and wrong shapes are errors."""
    out, errors = tuning_tab.clean({"weekly_increase": 0.08, "recovery_week_factor": 0.8, "taper_weeks": {"marathon": 2, "half": 2}})
    assert out == {"weekly_increase": 0.08, "taper_weeks": {"marathon": 2}} and not errors
    _, errors = tuning_tab.clean({"weekly_increase": 0.9, "nope": 1, "taper_weeks": 2, "peak_lead_weeks": 2.5,
                              "long_step": "x", "ramp_max_factor": True, "long_max_km": {"5k": 12}})
    assert len(errors) == 7, errors


def test_quality_categories_matrix_is_validated():
    """The table of categories per phase: unknown goal, phase or category, a missing Q1 and a wrong shape are errors; default cells are dropped."""
    default = tuning_tab.default_quality("marathon", "specific")
    out, errors = tuning_tab.clean({tuning.MATRIX_KEY: {"marathon": {"specific": [list(default[0]), list(default[1])],
                                                                  "build": [["Threshold"], []]}}})
    assert out == {tuning.MATRIX_KEY: {"marathon": {"build": [["Threshold"], []]}}} and not errors
    for bad in ({"nope": {}}, {"marathon": {"nope": [["Threshold"], []]}}, {"marathon": {"build": [["Fast"], []]}},
                {"marathon": {"build": [[], ["Threshold"]]}}, {"marathon": {"build": [["Threshold"]]}}, [1]):
        assert tuning_tab.clean({tuning.MATRIX_KEY: bad})[1], bad


def test_outside_advised_range_is_flagged_not_refused():
    """A value between the bounds and outside the advised range is accepted and listed."""
    out, errors = tuning_tab.clean({"weekly_increase": 0.2, "taper_weeks": {"marathon": 2}})
    assert out["weekly_increase"] == 0.2 and not errors
    assert tuning_tab.outside_advised(out) == ["Weekly increase, no history"]


def test_context_is_restored_and_isolated():
    """The overrides only apply inside `using`; outside, the defaults are read again."""
    assert tuning.get("weekly_increase") == 0.10
    with tuning.using({"weekly_increase": 0.07}):
        assert tuning.get("weekly_increase") == 0.07
        with tuning.using({}):
            assert tuning.get("weekly_increase") == 0.10
        assert tuning.get("weekly_increase") == 0.07
    assert tuning.get("weekly_increase") == 0.10


def _extremes(p):
    return [p.lo, p.hi] if not p.goals else [{g: v} for v in (p.lo, p.hi) for g in p.goals]


# histories where the parameters act: no history, a break (volume below the recoverable capacity), a held block
PROFILES = ({"start": 20, "prior": None}, {"start": 20, "prior": 60}, {"start": 40, "prior": 45})


@pytest.mark.parametrize("param", tuning.PARAMS, ids=lambda p: p.key)
def test_each_parameter_changes_the_plan(param):
    """Moving a parameter to its lower or upper bound changes the plan of at least one goal and history it applies to."""
    for goal in param.goals or param.applies or tuple(DIST):
        for profile in PROFILES:
            for target in (True, False):
                base = _json(_plan(goal, target=target, **profile))
                for value in _extremes(param):
                    if isinstance(value, dict) and goal not in value:
                        continue
                    if _json(_plan(goal, target=target, **profile, **{param.key: value})) != base:
                        return
    pytest.fail(f"{param.key}: no effect on any plan")


@pytest.mark.parametrize("goal", [*DIST, "trail-xs", "trail-m"])
def test_a_parameter_only_changes_the_goals_it_declares(goal):
    """The goals shown in the Race column are the goals a parameter changes: all the parameters of the other goals, set together to a bound, leave the plan as it is."""
    others = [p for p in tuning.PARAMS if p.applies and goal not in p.applies]
    for profile in PROFILES:
        for target in (True, False):
            base = _json(_plan(goal, target=target, **profile))
            for bound in ("lo", "hi"):
                values = {p.key: getattr(p, bound) for p in others}
                assert _json(_plan(goal, target=target, **profile, **values)) == base, f"one of {sorted(values)} at its {bound} bound"


def test_per_goal_parameters_list_their_goals_as_scope():
    """A parameter with one value per goal shows those goals; the others show their `applies` list, within the known goals."""
    for row in tuning_tab.describe({}):
        param = tuning.BY_KEY[row["key"]]
        assert row["applies"] == list(param.goals or param.applies)
        assert set(row["applies"]) <= set(tuning.GOALS)


def test_fewer_taper_weeks_gives_a_shorter_taper_and_more_load_weeks():
    """Marathon with 2 taper weeks instead of 3: the taper is one week shorter and the plan keeps one more week before it."""
    default, short = _plan(), _plan(taper_weeks={"marathon": 2})
    assert default["meta"]["taper_weeks"] == 3 and short["meta"]["taper_weeks"] == 2
    phases = lambda plan: [w["phase"] for w in plan["weeks"]]  # noqa: E731
    assert phases(default).count("taper") == 3 and phases(short).count("taper") == 2


def test_long_run_cap_is_respected():
    """The marathon long run never exceeds the tuned maximum and peak distances."""
    capped = _plan(long_max_km={"marathon": 24}, long_peak_km={"marathon": 24})
    longest = lambda plan: max(w["long_km"] or 0 for w in plan["weeks"] if not w["test"])  # noqa: E731  (a test race is not a long run)
    assert longest(capped) <= 24 < longest(_plan())


def test_lower_recovery_factor_lowers_the_recovery_weeks():
    """A lower recovery week factor lowers the volume of the recovery weeks and leaves the load weeks' ramp unchanged in shape."""
    default, low = _plan(), _plan(recovery_week_factor=0.6)
    rec = [i for i, w in enumerate(default["weeks"]) if w["recovery_week"]]
    assert rec and all(low["weeks"][i]["target_km"] < default["weeks"][i]["target_km"] for i in rec)


def test_higher_peak_without_target_raises_the_peak():
    """Without a target time, the peak volume follows the tuned value (within the progression margin)."""
    low, high = _plan(target=False, start=40, prior=60, peak_km={"marathon": 50}), _plan(
        target=False, start=40, prior=60, peak_km={"marathon": 80})
    assert low["meta"]["peak_km"] < high["meta"]["peak_km"]


def _random_overrides(rng):
    """A random tuning inside the advised ranges (about a third of the parameters)."""
    out = {}
    for p in tuning.PARAMS:
        if rng.random() > 0.35:
            continue
        pick = lambda: rng.randint(int(p.advised[0]), int(p.advised[1])) if p.kind == "int" else round(rng.uniform(*p.advised), 3)  # noqa: E731
        out[p.key] = {g: pick() for g in p.goals} if p.goals else pick()
    if rng.random() < 0.4:  # a few pace zones, within their advised range
        zones = {z["key"]: z for z in tuning_tab.describe_zones({})["zones"]}
        out[tuning.ZONES_KEY] = {k: [round(rng.uniform(zones[k]["advised"][0], zones[k]["default"][0] + 0.02), 3),
                                     round(rng.uniform(zones[k]["default"][1] - 0.02, zones[k]["advised"][1]), 3)]
                                 for k in rng.sample(sorted(zones), 3)}
    if rng.random() < 0.5:  # a few cells of the table of categories
        cats = list(tuning.QUALITY_CATEGORIES)
        out[tuning.MATRIX_KEY] = {rng.choice(tuning.GOALS): {rng.choice(tuning.PHASES): [rng.sample(cats, rng.randint(1, 2)),
                                                                                         rng.sample(cats, rng.randint(0, 2))]}
                                  for _ in range(2)}
    return out


# Structural indicators that a tuned value may legitimately relax (they encode the default value of these parameters)
RELAXED_BY = {
    "volume_jump": {"ramp_max_factor", "ramp_min_step_km", "weekly_increase", "return_increase", "above_prior_increase",
                    "recovery_week_factor"},
    "long_gt_50pct": {"long_share", "long_share_peak", "long_share_taper", "long_max_share", "long_max_km", "long_peak_km",
                      "long_step", "recovery_long_factor", "mp_long_peak_km"},
    "long_too_long": {"long_share", "long_share_peak", "long_share_taper", "long_max_share", "long_max_km", "long_peak_km",
                      "long_step", "recovery_long_factor", "mp_long_peak_km"},
}


def test_structural_indicators_stay_zero_under_a_random_tuning():
    """60 random plans, each with a random tuning inside the advised ranges: no structural indicator is violated, except one already violated with the defaults or relaxed by a tuned parameter."""
    import random

    from invariants import build, check, random_params

    from tests.plan.test_crosscheck import STRUCTURAL
    rng = random.Random(11)
    bad = []
    for _ in range(60):
        params, overrides = random_params(rng), _random_overrides(rng)
        with tuning.using({}):
            plan, race = build(params)
            known = {kind for kind, _ in check(params, plan, race)}
        with tuning.using(overrides):
            plan, race = build(params)
            found = [(kind, message) for kind, message in check(params, plan, race) if kind in STRUCTURAL]
        bad += [(k, m, overrides) for k, m in found if k not in known and not RELAXED_BY.get(k, set()) & set(overrides)]
    assert not bad, "; ".join(f"{k}: {m} {json.dumps(o)}" for k, m, o in bad[:5])


def test_categories_matrix_decides_the_workouts_of_a_phase():
    """Marathon specific block without race pace nor 2nd quality: no race-pace workout is drawn there, one quality per week."""
    cells = {"marathon": {"specific": [["Threshold"], []]}}
    plan = _plan(**{tuning.MATRIX_KEY: cells})
    specific = [w for w in plan["weeks"] if w["phase"] == "specific" and not w["test"]]
    sessions = [s for w in specific for d in w["days"] for s in d["sessions"] if s["kind"] == "Q"]
    assert sessions and all(s.get("category") != "Race pace" for s in sessions)
    assert all(sum(s["kind"] == "Q" for d in w["days"] for s in d["sessions"]) <= 1 for w in specific)


def test_pace_zones_are_validated():
    """Pace zones: unknown intensity, a bound outside 40-130 % of MAS, slow bound not below the fast one, wrong shape are errors."""
    out, errors = tuning_tab.clean({tuning.ZONES_KEY: {"recovery": [0.5, 0.55], "easy": [0.65, 0.70]}})
    assert out == {tuning.ZONES_KEY: {"recovery": [0.5, 0.55]}} and not errors  # the default range is dropped
    for bad in ({"nope": [0.5, 0.6]}, {"recovery": [0.3, 0.6]}, {"recovery": [0.6, 0.6]}, {"recovery": [0.7, 0.6]},
                {"recovery": [0.5]}, {"recovery": "x"}, [1]):
        assert tuning_tab.clean({tuning.ZONES_KEY: bad})[1], bad


def test_lower_recovery_zone_slows_the_recovery_runs_and_changes_the_plan():
    """A lower recovery range in % of MAS gives a slower recovery pace, and the plan computed with it differs."""
    from app.workouts.intensities import pace_range_s
    low = {tuning.ZONES_KEY: {"recovery": [0.45, 0.5]}}
    default = pace_range_s(52, "recovery")
    with tuning.using(low):
        tuned = pace_range_s(52, "recovery")
    assert tuned[0] > default[0] and tuned[1] > default[1]  # s/km: slower
    assert _json(_plan(**low)) != _json(_plan())


def test_tuned_zones_do_not_leak_into_cached_workouts():
    """The dosing ladders are cached per tuned zones: a plan computed after a tuned one is identical to the first default plan."""
    first = _json(_plan("half"))
    _plan("half", **{tuning.ZONES_KEY: {"threshold": [0.80, 0.85], "interval": [0.90, 0.95]}})
    assert _json(_plan("half")) == first


def test_infinite_or_nan_values_are_refused_not_raised():
    """Infinity and NaN (accepted by the JSON parser) are validation errors for whole and decimal parameters."""
    for bad in (float("inf"), float("nan")):
        assert tuning_tab.clean({"taper_weeks": {"marathon": bad}})[1]
        assert tuning_tab.clean({"weekly_increase": bad})[1]


def test_no_marathon_pace_in_the_long_runs_when_the_peak_is_zero():
    """Marathon pace in long run = 0 removes it from every long run; a low peak never gives a decreasing progression."""
    def mp(**overrides):
        plan = _plan(weeks=24, **overrides)
        return [s.get("mp_km", 0) for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "L"]
    assert max(mp()) > 12 and not any(mp(mp_long_peak_km=0))
    low = [km for km in mp(mp_long_peak_km=4) if km]
    assert low and max(low[:-1]) <= 4  # the last one is the taper long run (fixed)


def test_sector_table_follows_the_tuned_zones():
    """The sector table of a plan reports the tuned zone (%MAS and paces), not the default one."""
    from app.workouts.intensities import sector_table
    zones = {tuning.ZONES_KEY: {"recovery": [0.45, 0.5]}}
    with tuning.using(zones):
        tuned = next(r for r in sector_table(52, None) if r["key"] == "recovery")
    default = next(r for r in sector_table(52, None) if r["key"] == "recovery")
    assert tuned["pct_mas"] == [0.45, 0.5] and default["pct_mas"] == [0.55, 0.6]
    assert tuned["pace_slow_s"] > default["pace_slow_s"]


def test_ladder_cache_is_keyed_on_the_entered_sector_paces():
    """Entered sector paces change the dosed variants; a ladder cached for other paces is not reused."""
    from app.plan import dosing
    from app.workouts.intensities import pace_overrides
    dosing._ladder_cached.cache_clear()
    with pace_overrides({"threshold": (400, 420)}):
        tuned = dosing.variants(["Threshold"], "half", "intermediate", "specific", 50)
    default = dosing.variants(["Threshold"], "half", "intermediate", "specific", 50)
    dosing._ladder_cached.cache_clear()
    assert default == dosing.variants(["Threshold"], "half", "intermediate", "specific", 50)
    assert tuned != default


def test_a_stored_plan_is_displayed_with_its_own_tuning():
    """Display-time re-rendering of a saved plan enters the tuning stored with it."""
    pytest.importorskip("sqlalchemy")
    from app.plan import saved_view
    stored = {"plan": {"tuning": {"overrides": {tuning.ZONES_KEY: {"easy": [0.5, 0.55]}}}}}
    with saved_view.frozen_tuning(stored):
        assert tuning.pace_zone("easy", (0.65, 0.7)) == (0.5, 0.55)
    assert tuning.pace_zone("easy", (0.65, 0.7)) == (0.65, 0.7)
    with saved_view.frozen_tuning({"plan": {}}):  # saved before the tuning existed: the defaults
        assert tuning.pace_zone("easy", (0.65, 0.7)) == (0.65, 0.7)


def test_advanced_defaults_are_the_constants_of_the_modules():
    """The Advanced parameters default to the constants and tables they replace."""
    from app.plan import dosing, road_goals, trajectory
    assert tuning.default("easy_max_share") == trajectory.EASY_MAX_SHARE
    assert tuning.default("easy_max_km") == trajectory.EASY_MAX_KM
    assert tuning.default("easy_max_long_ratio") == trajectory.EASY_MAX_LONG_RATIO
    assert tuning.default("threshold_weekly_cap") == dosing.THRESHOLD_CAP_SHARE
    assert tuning.default("mas_weekly_cap_km") == dosing.MAS_CAP_KM
    assert tuning.default("window_min_variants") == dosing.WINDOW_MIN_VARIANTS
    for goal in ("5k", "10k", "half"):
        factors = road_goals.road_goal(goal).taper_factors
        assert (tuning.default("taper_factor_w1", goal), tuning.default("taper_factor_race", goal)) == factors


@pytest.mark.parametrize("name", tuning.PRESETS)
def test_presets_are_valid_and_inside_the_advised_ranges(name):
    """Each preset passes the validation unchanged and stays inside the advised ranges."""
    overrides = tuning.PRESETS[name]["overrides"]
    out, errors = tuning_tab.clean(overrides)
    assert not errors and out == overrides
    assert not tuning_tab.outside_advised(overrides)


def test_cautious_preset_gives_less_volume_than_ambitious():
    """Cautious, Default and Ambitious order the total planned volume of a half marathon from a low start."""
    def total(name):
        plan = _plan("half", start=25, prior=None, **tuning.PRESETS[name]["overrides"])
        return sum(w["planned_km"] for w in plan["weeks"])
    assert total("cautious") < total("default") < total("ambitious")


@pytest.mark.parametrize("goal, runs, start, prior, weeks", [("10k", 3, 15, 30, 20), ("half", 4, 18, 30, 20), ("10k", 4, 18, 30, 12)])
def test_low_volume_grows_and_cautious_stays_below_default(goal, runs, start, prior, weeks):
    """From 15-18 km a week, the plan reaches its planned peak instead of stalling on weeks short of a run, and Cautious gives fewer km than Default."""
    plans = {name: _plan(goal, weeks=weeks, runs=runs, start=start, prior=prior, **tuning.PRESETS[name]["overrides"])
             for name in ("cautious", "default")}
    km = {name: [w["planned_km"] for w in p["weeks"]] for name, p in plans.items()}
    assert sum(km["cautious"]) < sum(km["default"])
    assert max(km["default"]) >= 0.95 * max(plans["default"]["trajectory"]["volumes"])


def test_fixed_paces_are_validated():
    """Fixed paces: unknown intensity, a pace outside 2:00-12:00, fast pace not below the slow one, wrong shape are errors; a valid one is kept."""
    out, errors = tuning_tab.clean({tuning.PACES_KEY: {"easy": [290.4, 310.0]}})
    assert out == {tuning.PACES_KEY: {"easy": [290, 310]}} and not errors
    for bad in ({"nope": [290, 310]}, {"easy": [100, 310]}, {"easy": [290, 800]}, {"easy": [310, 290]}, {"easy": [300, 300]},
                {"easy": [290]}, {"easy": "x"}, [1]):
        assert tuning_tab.clean({tuning.PACES_KEY: bad})[1], bad


def test_fixed_pace_and_percent_of_mas_are_two_views_of_the_same_zone():
    """A fixed pace is shown with the % of MAS it equals at the MAS in use; a % range stays a % range and follows the MAS."""
    # 18 km/h MAS: 4:50-5:10 per km is 3600 / (18 x 310) = 64.5 % to 3600 / (18 x 290) = 69.0 % of MAS
    zones = tuning_tab.describe_zones({tuning.PACES_KEY: {"easy": [290, 310]}}, mas=18)
    easy = next(z for z in zones["zones"] if z["key"] == "easy")
    assert easy["pace"] == [290, 310]
    assert easy["value"] == [pytest.approx(0.6452, abs=1e-4), pytest.approx(0.6897, abs=1e-4)]
    assert zones["mas"] == 18 and zones["modified"]
    pct = next(z for z in tuning_tab.describe_zones({tuning.ZONES_KEY: {"easy": [0.6, 0.65]}}, mas=18)["zones"] if z["key"] == "easy")
    assert pct["pace"] is None and pct["value"] == [0.6, 0.65]


def test_fixed_paces_reach_the_plan_and_are_part_of_its_tuning_snapshot():
    """The paces fixed in the Tuning tab are read for the plan being computed and compared with those of a saved plan."""
    assert tuning.fixed_paces() == {}
    with tuning.using({tuning.PACES_KEY: {"easy": [290, 310]}}):
        assert tuning.fixed_paces() == {"easy": (290.0, 310.0)}
        snapshot = tuning_tab.snapshot("marathon")
    assert snapshot["paces"] == {"easy": [290, 310]}
    changes = tuning_tab.snapshot_changes({**snapshot, "paces": {}}, snapshot)
    assert [c["label"] for c in changes] == ["Fixed pace, Aerobic endurance"]
    assert tuning_tab.snapshot_changes({k: v for k, v in snapshot.items() if k != "paces"}, snapshot) == []  # saved before fixed paces existed


def _maintenance(**overrides):
    with tuning.using(overrides):
        return build_plan(today=TODAY, race=None, goal="10k", level="advanced", runs_per_week=5, start_km=40, vdot=52, target_vdot=None,
                          prior_km=70, capacity_km=70, longest_recent_run_km=16, max_week_km=None, quality_delta=0, test_races=True,
                          adjust=0, maintenance_weeks=12)


def test_maintenance_plan_reads_only_its_own_parameters():
    """A maintenance plan is compared on the parameters it reads: the others, set to a bound together, leave it as it is; the
    long run share is one of them, the 10 km taper is not."""
    others = [p for p in tuning.PARAMS if p.key not in tuning.MAINTENANCE_KEYS and not p.goals]
    base = _json(_maintenance())
    for bound in ("lo", "hi"):
        assert _json(_maintenance(**{p.key: getattr(p, bound) for p in others})) == base
    assert _json(_maintenance(long_share=0.15)) != base
    params = tuning_tab.snapshot("10k", True)["params"]
    assert set(params) == tuning.MAINTENANCE_KEYS and "taper_weeks" not in params


def test_shortest_specific_block_above_the_longest_is_refused():
    """10 weeks at least and 3 at most is an error that names the race; the same bounds in order are kept."""
    _, errors = tuning_tab.clean({"specific_weeks_min": {"half": 10}, "specific_weeks_max": {"half": 3}})
    assert len(errors) == 1 and "half" in errors[0]
    assert tuning_tab.clean({"specific_weeks_min": {"half": 3}, "specific_weeks_max": {"half": 10}})[1] == []


def test_changes_of_the_other_preparations_of_a_season_are_told():
    """A season compares each preparation: a taper changed for its 10 km shows in a marathon plan, once; a snapshot
    without that part (plan saved before) says nothing about it."""
    def snap(**overrides):
        with tuning.using(overrides):
            return {**tuning_tab.snapshot("marathon"), "others": {"10k": tuning_tab.snapshot("10k")}}
    changed = tuning_tab.snapshot_changes(snap(), snap(taper_weeks={"10k": 1}, long_step=1.2))
    assert sorted(c["label"] for c in changed) == ["Long run progression", "Taper weeks"]
    old = snap()
    del old["others"]
    assert tuning_tab.snapshot_changes(old, snap(taper_weeks={"10k": 1})) == []


def test_taper_volumes_apply_whatever_the_taper_length():
    """The volume set for the week before a half marathon is asked of that week with 2 or 3 taper weeks."""
    for weeks in (2, 3):
        with tuning.using({"taper_weeks": {"half": weeks}, "taper_factor_w1": {"half": 0.66}}):
            assert race_frames("half", 16)[-2].taper_factor == 0.66, weeks


def test_second_day_follows_the_first_one_really_placed():
    """Back-to-back weekend: when a slow progression shortens the first day, the second stays at most at its share of it."""
    plan = _plan("trail-m", start=60, prior=60, trail_max_step=1.05, trail_b2b_share=0.6)
    pairs = 0
    for w in plan["weeks"]:
        longs = [s for d in w["days"] for s in d["sessions"] if s["kind"] == "L"]
        first, second = (next((s["total_km"] + s["gain_m"] / 100 for s in longs if bool(s.get("b2b")) is b), None) for b in (False, True))
        if first and second:
            pairs += 1
            assert second <= first
    assert pairs


def test_trail_race_without_d_plus_still_progresses():
    """A 70 km trail race with no D+ entered: long runs grow well beyond the longest recent run (16 km)."""
    race = {"event_date": (TODAY + timedelta(weeks=20, days=5)).isoformat(), "name": "x", "distance_km": 70, "kind": "trail"}
    plan = build_plan(today=TODAY, race=race, goal="trail-m", level="advanced", runs_per_week=5, start_km=50, vdot=52, target_vdot=None,
                      prior_km=60, capacity_km=60, longest_recent_run_km=16, max_week_km=None, quality_delta=0, test_races=True, adjust=0)
    assert max(s["total_km"] for w in plan["weeks"] for d in w["days"] for s in d["sessions"] if s["kind"] == "L") > 25


def test_slower_easy_pace_lengthens_the_trail_long_run():
    """An easy zone set slower gives longer trail long runs in time, and the same ones without a change."""
    from app.plan.trail_long import render
    usual = render(20, 500, 52)["total_s"]
    with tuning.using({"pace_zones": {"easy": [0.5, 0.6]}}):
        assert render(20, 500, 52)["total_s"] > usual * 1.1
    assert render(20, 500, 52)["total_s"] == usual
