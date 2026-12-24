"""Alerts of a generated plan (app.plan.overrides.warn_plan) on the known extreme crosscheck cases."""

from datetime import date, timedelta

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


def _day(date_iso, name, kind, **flags):
    return {"date": date_iso, "day": name, "sessions": [{"kind": kind, **flags}]}


def _week(*days):
    return {"days": list(days), "target_km": 0, "planned_km": 0}


def test_back_to_back_weekend_is_not_flagged_as_consecutive_hard_workouts():
    """A planned back-to-back pair (second day flagged b2b) or the two days of a shock weekend raise no warning, while
    the long run followed by a quality workout still does."""
    from app.plan.overrides import _warn
    b2b = _week(_day("2027-05-22", "Sat", "L"), _day("2027-05-23", "Sun", "L", b2b=True))
    shock = _week(_day("2027-05-08", "Sat", "L", trip="Alps"), _day("2027-05-09", "Sun", "L", trip="Alps"))
    plain = _week(_day("2027-05-15", "Sat", "L"), _day("2027-05-16", "Sun", "Q"))
    for week in (b2b, shock, plain):
        _warn([week], date(2027, 1, 1))
    assert b2b["warnings"] == [] and shock["warnings"] == []
    assert plain["warnings"] == ["long run the day before a quality workout (Sat-Sun)"]


def test_rendered_quality_does_not_break_weekly_cap():
    """Three-run half plan with a positive adjustment stays within 35 km after session selection."""
    plan, _ = build({**CAP_CASE, "start": 20, "level": "beginner", "qd": 1, "vdot": 62,
                     "tgt": None, "lr": 14, "prior": 70, "adjust": 2, "rd": 4})
    for w in plan["weeks"]:
        if not w.get("race_week"):
            assert sum(s.get("total_km", 0) for d in w["days"] for s in d["sessions"]) <= 35.001
