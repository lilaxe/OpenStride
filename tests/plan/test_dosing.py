"""Dosing of the workout structures and load index B (Help › Plan, stages 4-5, § 4)."""

import pytest

from app.plan import dosing
from app.plan import sessions as ss
from app.workouts.library import LEVELS, b, cd, wu
from app.workouts.render import render_workout
from app.workouts.structures import LEVEL_FACTOR, STRUCTURES

VDOTS = (38.0, 50.0, 62.0)


def _ladders():
    for s in STRUCTURES:
        for level in LEVELS:
            for vdot in VDOTS:
                yield s, level, vdot, dosing._ladder(s.id, level, dosing._vdot_bucket(vdot))


def test_every_structure_has_variants_at_its_level():
    """Each workout structure has at least one dosed variant, whatever the VDOT bucket."""
    for s in STRUCTURES:
        assert any(dosing._ladder(s.id, "advanced", dosing._vdot_bucket(v)) for v in VDOTS), s.id


def test_variants_respect_domain_bounds():
    """Dosed variants stay within the bounds of their structure (number of reps, sets, rep length)."""
    for s, level, vdot, ladder in _ladders():
        lo, peak = (x * LEVEL_FACTOR[level] for x in s.dose_range)
        for w in ladder:
            n, rep, sets = dosing.shape_of(w["id"])
            assert s.n_range[0] <= n <= s.n_range[1], w["id"]
            assert s.sets_range[0] <= sets <= s.sets_range[1], w["id"]
            assert rep in s.reps, w["id"]
            assert lo * 0.999 <= dosing.dose(s, n, rep, dosing._vdot_bucket(vdot), sets) <= peak * 1.001, w["id"]
            block = w["blocks"][1]
            assert (block.get("sets") or 1) == sets and (block.get("reps") or 1) == n, w["id"]
            assert (block.get("pct_mas") == s.pct_mas) and (sets == 1 or block["set_recovery_s"] == s.set_recovery_s)
            if s.rep_s_bounds:
                assert s.rep_s_bounds[0] <= dosing._rep_s(s, rep, dosing._vdot_bucket(vdot)) <= s.rep_s_bounds[1]
            assert LEVELS.index(w["level"]) <= LEVELS.index(level), w["id"]
            assert block.get("recovery_s", 0) > 0 or n * sets == 1, w["id"]
            assert dosing.workout_from_id(w["id"])["id"] == w["id"], w["id"]


def test_no_race_pace_rep_outside_its_domain():
    """No short reps at marathon pace (1000 m at MP has no purpose): at least 3 km."""
    for s in STRUCTURES:
        if s.intensity == "marathon":
            assert min(s.reps) >= 3000
        if s.domain.startswith("race_"):
            assert s.rep_type == "distance" and min(s.reps) >= 800


def test_replaced_library_entries_exist():
    """The library entries replaced by a dosed structure exist in the library."""
    from app.workouts.library import LIBRARY_BY_ID
    for s in STRUCTURES:
        for lib_id in s.replaces:
            assert lib_id in LIBRARY_BY_ID, lib_id


def test_variant_id_roundtrip():
    """A variant id (for example thr-time:4x480) rebuilds the right workout; malformed ids are refused."""
    w = dosing.workout_from_id("thr-time:4x480")
    assert w and w["structure"] == "thr-time" and w["blocks"][1]["reps"] == 4 and w["blocks"][1]["duration_s"] == 480
    w = dosing.workout_from_id("mas-30-30:2x10x30")
    block = w["blocks"][1]
    assert (block["sets"], block["reps"], block["duration_s"], block["pct_mas"]) == (2, 10, 30, 105)
    assert dosing.workout_from_id("mas-30-30:10x30") is None and dosing.workout_from_id("thr-time:2x4x480") is None
    assert dosing.workout_from_id("mp-dist:1x16000")["blocks"][1].get("recovery_s") is None
    assert dosing.workout_from_id("tempo-20") is None and dosing.workout_from_id("nope:1x1") is None


def _quality(blocks):
    return {"blocks": [wu(), *blocks, cd()]}


def test_load_index_orders_sessions_like_coaching_practice():
    """Load index B orders threshold, intervals, short reps and easy run as coaching practice does."""
    vdot = 50.0
    t6x5 = _quality([b("threshold", reps=6, s=300, rec=60)])
    mas5x1000 = _quality([b("interval", reps=5, m=1000, rec=120)])
    s30_30 = _quality([b("mas", sets=2, reps=10, s=30, pct=105, rec=30, set_rec=180)])
    s10x200 = _quality([b("mas", reps=10, m=200, pct=105, rec=45)])
    easy60 = {"blocks": [b("easy", s=3600)]}
    load = {k: dosing.load_index(w, vdot) for k, w in {"t": t6x5, "m": mas5x1000, "s": s30_30, "r": s10x200, "e": easy60}.items()}
    assert load["m"] > load["s"] > load["r"] > load["e"]
    assert load["t"] == pytest.approx(load["m"], rel=0.25)


def test_easy_run_never_exceeds_quality_of_same_duration():
    """An easy run never has a load index above a quality workout of the same duration."""
    vdot = 50.0
    for key in ("threshold", "interval", "5k", "10k", "half"):
        quality = render_workout(_quality([b(key, reps=4, s=480, rec=60)]), vdot)
        easy = {"blocks": [b("easy", s=quality["total_s"])]}
        assert dosing.load_index(easy, vdot) < dosing.load_index(quality, vdot)


def test_quality_load_ignores_endurance():
    """The quality load counts the quality blocks only (3 x 10 min at threshold = 30)."""
    vdot = 50.0
    w = _quality([b("threshold", reps=3, s=600, rec=120)])
    assert dosing.load_index(w, vdot, quality_only=True) == pytest.approx(30.0, rel=0.02)


def test_rotation_turns_on_structures_not_sizes():
    """Successive picks differ by structure, not only by size."""
    pool = ss.pool(["Threshold"], "half", "advanced", "build", vdot=50.0)
    rotation = ss.Rotation()
    picked = [rotation.pick(pool, 50.0, 10.0)["structure"] for _ in range(4)]
    assert len(set(picked)) == 4


def test_pool_replaces_fixed_entries_by_dosed_variants():
    """The workout pool offers dosed variants instead of the fixed library entries; the library stays available for a manual choice."""
    pool = ss.pool(["Race pace"], "half", "intermediate", "specific", vdot=50.0)
    ids = {w["id"] for w in pool}
    assert "half-3x2000" not in ids and any(i.startswith("rp-half:") for i in ids)
    # all library entries remain available for a manual choice (Organise mode)
    manual = {w["id"] for w in ss.pool(["Race pace"], "half", "advanced", drawable_only=False)}
    assert "half-3x2000" in manual
