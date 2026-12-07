"""Dose ramp along the phase (Help › Plan, stage 3)."""

from statistics import mean

import pytest

from app.plan import dosing, needs
from app.plan.periodization import WeekFrame, race_frames
from app.workouts.structures import LEVEL_FACTOR, STRUCTURES, STRUCTURES_BY_ID
from tests.plan.test_plan_generation import _plan

WINDOWED = {"threshold", "subthreshold", "mas_long"}


@pytest.mark.parametrize("goal", ["5k", "10k", "half", "marathon"])
@pytest.mark.parametrize("n_weeks", [8, 12, 18, 24])
def test_week_progress_is_monotone_and_bounded(goal, n_weeks):
    """Progress along a phase stays within 0-1 and never decreases over the load weeks."""
    frames = race_frames(goal, n_weeks)
    last: dict[str, float] = {}
    for f in frames:
        p = needs.week_progress(f, frames)
        assert 0.0 <= p <= 1.0
        if needs._is_load(f):
            assert p >= last.get(f.phase, 0.0)
            last[f.phase] = p


def test_week_progress_edges():
    """Progress at the edges of a phase: first week, recovery week, last week."""
    frames = [WeekFrame(0, "build", 4), WeekFrame(1, "build", 3, recovery=True), WeekFrame(2, "build", 2),
              WeekFrame(3, "build", 1)]
    assert [needs.week_progress(f, frames) for f in frames] == [0.0, 0.0, 0.5, 1.0]
    assert needs.week_progress(WeekFrame(0, "x", 1), [WeekFrame(0, "x", 1)]) == 1.0
    lead = [WeekFrame(0, "x", 2, recovery=True), WeekFrame(1, "x", 1)]
    assert needs.week_progress(lead[0], lead) == 0.0


def test_dose_factor():
    """Dose factor: 1 in a load week and in a taper week (no dose applies), 0.65 in a recovery week."""
    assert needs.dose_factor(WeekFrame(0, "build", 5)) == 1.0
    assert needs.dose_factor(WeekFrame(0, "build", 5, recovery=True)) == needs.RECOVERY_DOSE_FACTOR == 0.65
    assert needs.dose_factor(WeekFrame(0, "taper", 1, taper_step=0)) == 1.0
    assert needs.dose_factor(WeekFrame(0, "taper", 1, taper_step=0, recovery=True)) == 1.0


def test_dose_window_formula():
    """Dose window = level factor x position in the dose range x week factor, +/- 20 %."""
    s = STRUCTURES_BY_ID["thr-time"]
    lo, peak = s.dose_range
    target = LEVEL_FACTOR["intermediate"] * (lo + (peak - lo) * 0.5) * 0.65
    w = needs.dose_window(s, "intermediate", 0.5, 0.65)
    assert w == pytest.approx((target * 0.8, target * 1.2))


def test_variants_window_filters_threshold_and_keeps_race_pace():
    """A dose window matching nothing keeps the closest variants (at least 4 per structure); race-pace variants are not filtered by it."""
    cats = sorted({s.category for s in STRUCTURES})
    for goal in ("5k", "10k", "half", "marathon"):
        base = dosing.variants(cats, goal, "intermediate", None)
        tight = dosing.variants(cats, goal, "intermediate", None, window_of=lambda s: (0.0, 1e-9))
        assert tight and len(tight) <= len(base)  # never empty: a window matching nothing keeps the closest variants
        for s in {STRUCTURES_BY_ID[w["structure"]] for w in base if w["domain"] in WINDOWED}:
            kept = [w for w in tight if w["structure"] == s.id]
            assert len(kept) >= min(dosing.WINDOW_MIN_VARIANTS, len([w for w in base if w["structure"] == s.id]))
        low = dosing.variants(cats, goal, "intermediate", None,
                              window_of=lambda s: needs.dose_window(s, "intermediate", 0.0, 1.0))
        v = dosing._vdot_bucket(None)
        for w in low:
            s = STRUCTURES_BY_ID[w["structure"]]
            if s.domain in WINDOWED:
                lo, hi = needs.dose_window(s, "intermediate", 0.0, 1.0)
                ladder = dosing._ladder(s.id, "intermediate", v)
                inside = [x for x in ladder if lo <= dosing.variant_dose(s, x["id"], v) <= hi]
                if len(inside) >= dosing.WINDOW_MIN_VARIANTS:  # fewer: the closest variants complete the window
                    assert w in inside
        race = [w for w in base if w["domain"] not in WINDOWED]
        assert [w for w in low if w["domain"] not in WINDOWED] == race


def _position(session, vdot):
    """Dose of a workout as a position in the dose range of its structure at that level (0 = lowest, 1 = highest): the
    doses of different structures (minutes or km) are not comparable otherwise."""
    structure = STRUCTURES_BY_ID[session["id"].split(":")[0]]
    lo, peak = (x * LEVEL_FACTOR["intermediate"] for x in structure.dose_range)
    return (dosing.variant_dose(structure, session["id"], dosing._vdot_bucket(vdot)) - lo) / (peak - lo)


def test_plan_dose_ramps_along_build_and_drops_in_recovery():
    """In a generated half-marathon plan the dose of the quality workouts ramps along the build phase and drops in recovery weeks."""
    vdot = 50
    plan = _plan("half", "intermediate", 5, 40, vdot, weeks=18)
    weeks = plan["weeks"]
    by_week = []
    for w in weeks:
        works = []
        for d in w["days"]:
            for s in d["sessions"]:
                if s["kind"] == "Q" and ":" in s["id"]:
                    structure = STRUCTURES_BY_ID.get(s["id"].split(":")[0])
                    if structure is not None and structure.domain in WINDOWED:
                        works.append(_position(s, vdot))
        by_week.append(works)
    load = [(i, mean(ws)) for i, (w, ws) in enumerate(zip(weeks, by_week))
            if ws and not w["recovery_week"] and not w["race_week"] and w["phase"] != "taper" and not w.get("test")]
    assert len(load) >= 4
    half = len(load) // 2
    first, second = [m for _, m in load[:half]], [m for _, m in load[half:]]
    assert mean(first) <= mean(second) + 1e-6

    for i, w in enumerate(weeks):
        if w["recovery_week"] and by_week[i]:
            prev = [m for j, m in load if j < i]
            if prev:
                assert mean(by_week[i]) <= prev[-1] + 1e-6
