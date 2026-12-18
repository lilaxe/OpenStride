"""Safety gates of trail goals (2.0.0, V2-5.4, proposal § 4.8): experience warnings with a stepping stone, the
XL-XXL A-race count, the race-week checklist and the medical prompt; the plan is always built; road plans carry none
of it."""

from datetime import date, timedelta

from app.season import safety
from app.season.model import SeasonRace

TODAY = date(2027, 1, 15)


def outing(days_ago, category, km, race=True):
    return {"date": (TODAY - timedelta(days=days_ago)).isoformat(), "category": category, "km": km, "race": race}


def trail(rid, day, priority="A", km=160, gain=9000):
    return SeasonRace(id=rid, name=f"U{rid}", date=day, priority=priority, kind="trail", distance_km=km, gain_m=gain)


def test_xl_goal_without_l_history_is_warned_with_a_stepping_stone():
    """No L race and no race of 80 km: warning "not recommended" and an M or L race suggested."""
    gate = safety.experience_gate("XL", [outing(100, "M", 45)], TODAY)
    assert gate and gate["kind"] == "experience" and "not recommended" in gate["message"]
    assert "M or L" in gate["suggestion"]


def test_xl_goal_with_a_finished_l_or_80_km_race_has_no_warning():
    """A finished L race, or a race of 80 km or more, within 24 months clears the gate; an older one does not;
    a long outing that is not a race does not count."""
    assert safety.experience_gate("XXL", [outing(300, "L", 70)], TODAY) is None
    assert safety.experience_gate("XL", [outing(300, "XL", 85)], TODAY) is None
    assert safety.experience_gate("XL", [outing(900, "L", 70)], TODAY)
    assert safety.experience_gate("XL", [outing(30, "L", 70, race=False)], TODAY)


def test_l_goal_needs_an_s_or_m_race():
    """An L goal without a finished S/M (or larger) trail race is warned; with an M race, not; an M goal is not gated."""
    assert safety.experience_gate("L", [outing(60, "XS", 20)], TODAY)["suggestion"]
    assert safety.experience_gate("L", [outing(60, "M", 45)], TODAY) is None
    assert safety.experience_gate("M", [], TODAY) is None


def test_three_xl_a_races_in_a_year_are_flagged():
    """Three XL A races within 12 months are flagged with their names; two, or a B race among them, are not."""
    d = date(2027, 3, 1)
    races = [trail(i, d + timedelta(weeks=15 * i)) for i in range(3)]
    gate = safety.xl_a_race_gate(races)
    assert gate and gate["kind"] == "xl_a_races" and gate["races"] == ["U0", "U1", "U2"]
    assert safety.xl_a_race_gate(races[:2]) is None
    assert safety.xl_a_race_gate([races[0], races[1], trail(9, d + timedelta(weeks=30), "B")]) is None


def test_race_week_checklist_and_medical_prompt():
    """The checklist holds the generic gear and says the race rules prevail; the medical prompt is for XL-XXL only."""
    xl, m = safety.safety("XL", [], [], TODAY), safety.safety("M", [], [], TODAY)
    assert any("headlamp" in g.lower() for g in xl["race_week"]["gear"]) and "prevail" in xl["race_week"]["gear_note"]
    assert set(xl["race_week"]["medical"]["risks"]) == {"heat", "hyponatremia", "kidney"}
    assert m["race_week"]["medical"] is None and m["race_week"]["gear"]


def test_l_goal_experience_expires_after_two_years():
    """A finished M race older than 24 months no longer counts for an L goal."""
    assert safety.experience_gate("L", [outing(800, "M", 45)], TODAY)["suggestion"]
