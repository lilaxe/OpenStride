"""Interruption mode (2.0.0, V2-5.5; proposal § 4.9): declaration, return ramp by break length, goal decision table,
cross-training in place of runs (allowed modes only), cross-training in the load channels, and a plan without an
interruption built exactly as before."""

from datetime import date, timedelta

import pytest

from app.plan import interruption as ir
from app.plan.generator import build_plan

TODAY = date(2026, 12, 14)  # a Monday


def declared(start: date, end: date | None, allowed: list[str]) -> dict:
    value, errors = ir.clean({"start": start.isoformat(), "end": end.isoformat() if end else None, "allowed": allowed})
    assert not errors
    return value


def trail_kwargs(weeks=22, goal="trail-l", km=70, gain=4700):
    race = {"id": 1, "name": "Trail", "event_date": (TODAY + timedelta(weeks=weeks, days=6)).isoformat(),
            "distance_km": km, "elevation_gain_m": gain, "elevation_loss_m": gain, "target": None,
            "days_left": weeks * 7 + 6, "kind": "trail"}
    return dict(today=TODAY, race=race, goal=goal, level="advanced", runs_per_week=6, start_km=90, vdot=50,
                longest_recent_run_km=28, prior_km=100)


def sessions_by_day(plan):
    return {d["date"]: d["sessions"] for w in plan["weeks"] for d in w["days"]}


# --- Declaration ----------------------------------------------------------------------------------------------

def test_declaration_is_validated():
    """Running is never a mode, the end cannot precede the start, unknown causes are refused; a valid declaration
    keeps the modes in their canonical order and an empty one means nothing declared."""
    assert ir.clean(None) == (None, []) and ir.clean({}) == (None, [])
    _, errors = ir.clean({"start": "2027-01-10", "end": "2027-01-01", "cause": "party", "allowed": ["running"]})
    assert len(errors) == 3
    value, errors = ir.clean({"start": "2027-01-10", "allowed": ["bike", "stairs", "bike"]})
    assert not errors and value["allowed"] == ["stairs", "bike"] and value["cause"] == "injury" and value["end"] is None


def test_open_ended_interruption_extends_from_today():
    """Without an end date the interruption lasts OPEN_ENDED_DAYS from today (or from its start, if later)."""
    it = declared(TODAY - timedelta(days=3), None, ["bike"])
    assert ir.span(it, TODAY) == (TODAY - timedelta(days=3), TODAY + timedelta(days=ir.OPEN_ENDED_DAYS - 1))
    later = declared(TODAY + timedelta(days=5), None, ["bike"])
    assert ir.break_days(later, TODAY) == ir.OPEN_ENDED_DAYS


# --- Return ramp ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("days, share, weeks", [(5, 0.75, 2), (14, 0.65, 3), (21, 0.65, 3), (30, 0.55, 5), (42, 0.55, 5),
                                                (60, 0.50, 6)])
def test_return_ramp_by_break_length(days, share, weeks):
    """The restart share (50-75 % of the previous volume) falls and the weeks to full volume grow with the break:
    3 weeks or less take 2-3 weeks, 3-6 weeks take 4-5 weeks (proposal § 4.9)."""
    assert ir.ramp(days) == (share, weeks)
    assert 0.5 <= share <= 0.75


def test_ramp_factor_climbs_from_the_restart_share_to_one():
    """The week of the return carries the restart share, each next week more, full volume after the ramp, and
    nothing is scaled before the return."""
    it = declared(TODAY, TODAY + timedelta(days=29), ["bike"])  # 30 days: 55 % over 5 weeks
    back = TODAY + timedelta(days=30)
    monday = back - timedelta(days=back.weekday())
    factors = [ir.ramp_factor(it, TODAY, monday + timedelta(weeks=k)) for k in range(-1, 7)]
    assert factors[0] == 1.0 and factors[1] == 0.55 and factors[-1] == 1.0
    assert factors[1:6] == sorted(factors[1:6]) and factors[5] < 1.0


def test_plan_volume_follows_the_ramp():
    """In the built plan the first week of the return is well under the same week of the plan without a break, the
    ramp closes within its weeks, and a break of more than 3 weeks carries no quality workout in the return week."""
    kw = trail_kwargs()
    start = TODAY + timedelta(weeks=3)
    it = declared(start, start + timedelta(days=34), ["bike", "stairs"])  # 35 days
    base, plan = build_plan(**kw), build_plan(**kw, interruption=it)
    back = start + timedelta(days=35)
    monday = (back - timedelta(days=back.weekday())).isoformat()
    b = next(w for w in base["weeks"] if w["monday"] == monday)
    p = next(w for w in plan["weeks"] if w["monday"] == monday)
    assert p["target_km"] < 0.8 * b["target_km"]
    assert not any(s["kind"] == "Q" for d in p["days"] if d["date"] >= back.isoformat() for s in d["sessions"])
    later = (date.fromisoformat(monday) + timedelta(weeks=ir.ramp(35)[1] + 2)).isoformat()
    after, normal = (next(w for w in x["weeks"] if w["monday"] == later)["target_km"] for x in (plan, base))
    assert 0.9 * normal <= after <= normal  # the 12 % week-to-week rule may hold the last step back a little


# --- Goal decision ------------------------------------------------------------------------------------------------

def test_decision_acceptance_l_race_39_days_out():
    """An interruption at D-39 on an L race (14 days, stairs allowed) gives "finish goal or shorter course": the
    hours minimum (9 h x 6 weeks) is out of reach, a week of vertical work still fits before the taper."""
    d = ir.decide(days_to_race=39, break_len=14, goal="trail-l", allowed=["stairs", "bike"])
    assert d["outcome"] == "finish_or_shorter" and d["title"] == "Finish goal or shorter course"
    assert d["facts"]["category"] == "L" and d["facts"]["minimum"] == {"hours_per_week": 9.0, "weeks": 6}
    assert "shorter course" in d["text"] and "15 %" in d["text"]


def test_decision_table_rows():
    """The four rows of the table: both minimums keep the goal, hours only a finish goal, neither a shorter course;
    a race inside the break is a shorter course or a later race."""
    keep = ir.decide(days_to_race=150, break_len=10, goal="trail-l")
    finish = ir.decide(days_to_race=39, break_len=20, goal="trail-l", prior_weeks=6)  # no room for vertical, hours held
    shorter = ir.decide(days_to_race=39, break_len=20, goal="trail-l")
    inside = ir.decide(days_to_race=10, break_len=14, goal="trail-l", allowed=["stairs"])
    assert [x["outcome"] for x in (keep, finish, shorter, inside)] == ["keep", "finish", "shorter", "shorter"]
    assert finish["facts"]["vertical_ready"] is False


def test_decision_by_category_and_climbing_modes():
    """The minimum follows the category (S-M: 6 h x 3 weeks, L-XXL: 9 h x 6); the same break keeps an M goal that
    only reaches a finish goal at L; a climbing mode keeps the vertical readiness when the window is short."""
    m = ir.decide(days_to_race=60, break_len=14, goal="trail-m")
    big = ir.decide(days_to_race=60, break_len=14, goal="trail-l")
    assert m["outcome"] == "keep" and big["outcome"] != "keep"
    assert m["facts"]["minimum"] == {"hours_per_week": 6.0, "weeks": 3}
    short_flat = ir.decide(days_to_race=39, break_len=20, goal="trail-l", allowed=["bike"])
    short_climb = ir.decide(days_to_race=39, break_len=20, goal="trail-l", allowed=["stairs"])
    assert short_flat["outcome"] == "shorter" and short_climb["outcome"] == "finish_or_shorter"


def test_road_goal_uses_its_own_minimum():
    """A road marathon has its own minimum (6 h x 3 weeks) and taper; the decision exists for road plans too."""
    d = ir.decide(days_to_race=100, break_len=14, goal="marathon")
    assert d["outcome"] == "keep" and d["facts"]["taper_days"] == 21 and d["facts"]["category"] == "marathon"


# --- Plan: cross-training instead of runs ------------------------------------------------------------------------

def test_runs_become_allowed_cross_training_only():
    """During the interruption no run, no strength (not allowed) and no mode outside the allowed ones; days before
    it are the plan without a break; the long run takes the preferred allowed mode."""
    kw = trail_kwargs()
    start = TODAY + timedelta(weeks=3, days=2)
    end = start + timedelta(days=20)
    it = declared(start, end, ["stairs", "bike"])
    base, plan = sessions_by_day(build_plan(**kw)), sessions_by_day(build_plan(**kw, interruption=it))
    inside = [d for d in plan if start.isoformat() <= d <= end.isoformat()]
    assert inside
    for day in inside:
        assert all(s["kind"] in ("X", "R") for s in plan[day]), plan[day]
        assert all(s["mode"] in ("stairs", "bike") for s in plan[day] if s["kind"] == "X")
        assert all(s["total_km"] == 0 and s["total_s"] >= 20 * 60 for s in plan[day])
    assert sum(1 for d in inside if plan[d]) >= 10
    before = [d for d in base if d < start.isoformat()]
    assert all(base[d] == plan[d] for d in before)


def test_strength_kept_only_when_allowed_and_rest_without_modes():
    """Strength stays during the break only when it is allowed; with no mode allowed every day is a rest day."""
    kw = trail_kwargs()
    start = TODAY + timedelta(weeks=3)
    end = start + timedelta(days=13)

    def inside(plan):
        return [s for d, ss in sessions_by_day(plan).items() if start.isoformat() <= d <= end.isoformat() for s in ss]

    with_strength = inside(build_plan(**kw, interruption=declared(start, end, ["bike", "strength"])))
    nothing = inside(build_plan(**kw, interruption=declared(start, end, [])))
    assert any(s["kind"] == "S" for s in with_strength) and any(s["kind"] == "X" for s in with_strength)
    assert nothing == []


def test_road_plan_prefers_the_bike_and_trail_plan_walking():
    """Trail plans start with incline walking, road plans with the bike (proposal § 4.9)."""
    assert ir.mode_order(["bike", "stairs", "walking"], trail=True)[0] == "walking"
    assert ir.mode_order(["bike", "stairs", "walking"], trail=False)[0] == "bike"


# --- Load channels ------------------------------------------------------------------------------------------------

def test_cross_training_counts_in_the_load_channels():
    """Each week of the break reports the cross-training minutes (metabolic channel, included in the planned time
    and hours) and the D+ of the climbing modes (vertical channel); a bike ride has time but no D+."""
    kw = trail_kwargs()
    start = TODAY + timedelta(weeks=4)
    it = declared(start, start + timedelta(days=27), ["stairs", "bike", "treadmill_walk"])
    plan = build_plan(**kw, interruption=it)
    weeks = [w for w in plan["weeks"] if w.get("cross_training")]
    assert len(weeks) >= 4
    for w in weeks:
        xs = [s for d in w["days"] for s in d["sessions"] if s["kind"] == "X"]
        ct = w["cross_training"]
        assert ct["sessions"] == len(xs) and ct["minutes"] == round(sum(s["total_s"] for s in xs) / 60)
        assert ct["gain_m"] == sum(s.get("gain_m", 0) for s in xs)
        assert w["planned_hours"] * 60 >= ct["minutes"] - 4
    assert sum(w["cross_training"]["gain_m"] for w in weeks) > 0
    assert all("gain_m" not in s for w in plan["weeks"] for d in w["days"] for s in d["sessions"]
               if s["kind"] == "X" and s["mode"] == "bike")


def test_channels_of_plain_sessions_are_empty():
    """A week without cross-training reports nothing in the channels."""
    assert ir.channels([{"kind": "E", "total_s": 3600}]) == {"sessions": 0, "minutes": 0, "gain_m": 0}


# --- No interruption ----------------------------------------------------------------------------------------------

def test_plan_without_interruption_is_unchanged():
    """No interruption: the plan is the same as before (no key in the payload, no cross-training week); a declared
    break ended long before the plan starts changes nothing either."""
    kw = trail_kwargs()
    base = build_plan(**kw)
    assert "interruption" not in base and not any(w.get("cross_training") for w in base["weeks"])
    assert build_plan(**kw, interruption=None) == base
    old = declared(TODAY - timedelta(days=200), TODAY - timedelta(days=150), ["bike"])
    other = build_plan(**kw, interruption=old)
    assert [w["days"] for w in other["weeks"]] == [w["days"] for w in base["weeks"]]


def test_open_ended_break_takes_the_expected_days():
    """An open-ended break lasts the days still expected from today; with an end date they are ignored."""
    value, errors = ir.clean({"start": "2026-03-01", "expected_days": 30, "allowed": []})
    assert not errors and value["expected_days"] == 30
    assert ir.break_days(value, date(2026, 3, 10)) == 39  # 1 March to 8 April
    assert "expected_days" not in ir.clean({"start": "2026-03-01", "end": "2026-03-20", "expected_days": 30})[0]
    assert ir.clean({"start": "2026-03-01", "expected_days": 0})[1]
