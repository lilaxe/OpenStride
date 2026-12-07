"""Alerts of a generated plan (app.plan.overrides.warn_plan) on the known extreme crosscheck cases."""

from datetime import timedelta

from invariants import TODAY, build

from app.plan.overrides import warn_plan

# Half, 3 runs/week, Max km / wk 35, advanced: the minimum volume of the specific weeks exceeds the cap
# (crosscheck seed 5, `cap_exceeded`).
CAP_CASE = {"goal": "half", "runs": 3, "weeks": 14, "start": 65, "level": "advanced", "cap": 35, "qd": 0, "vdot": 55,
            "tgt": 0.5, "lr": 8, "prior": 40, "tests": False, "adjust": 0, "start_off": 0, "rd": 0}


def test_second_quality_dropped_with_warning_when_the_cap_is_too_low():
    """A low Max km / wk drops the 2nd quality workout, with a warning."""
    plan, _ = build(CAP_CASE)
    plan["max_week_km"] = CAP_CASE["cap"]
    plan["runs_per_week"] = CAP_CASE["runs"]
    warn_plan(plan, TODAY + timedelta(days=CAP_CASE["start_off"]))
    dropped = [w for w in plan["weeks"] if w.get("q2_dropped")]
    assert dropped, "the case no longer drops a 2nd quality workout: update this test"
    for week in dropped:
        assert any("2nd quality workout replaced" in text for text in week["warnings"]), week["warnings"]
        assert sum(1 for d in week["days"] for s in d["sessions"] if s["kind"] == "Q") == 1
    assert all(w["planned_km"] <= CAP_CASE["cap"] * 1.06 + 1 for w in plan["weeks"] if w["phase"] != "taper")


def test_week_above_the_cap_carries_a_warning():
    # 4 runs: the minimum volume (2 qualities + long run + 1 easy) can still exceed a very low cap
    """A week above the cap carries a warning."""
    case = {**CAP_CASE, "runs": 4, "cap": 30}
    plan, _ = build(case)
    plan["max_week_km"] = case["cap"]
    plan["runs_per_week"] = case["runs"]
    warn_plan(plan, TODAY)
    over = [w for w in plan["weeks"] if w["planned_km"] > case["cap"] * 1.06 + 1 and w["phase"] != "taper"
            and not w.get("race_week") and not w.get("test")]
    for week in over:
        assert week["warnings"], week["planned_km"]


def test_short_preparation_is_flagged():
    """A short preparation (marathon in 8 weeks) is flagged."""
    case = {**CAP_CASE, "goal": "marathon", "weeks": 8, "cap": 80, "runs": 5, "start": 40, "level": "intermediate"}
    plan, _ = build(case)
    warn_plan(plan, TODAY)
    assert any("Short preparation" in t for t in plan["weeks"][0]["warnings"]), plan["weeks"][0]["warnings"]
    long_plan, _ = build({**case, "weeks": 16})
    warn_plan(long_plan, TODAY)
    assert not any("Short preparation" in t for w in long_plan["weeks"] for t in w["warnings"])
