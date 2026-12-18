"""Spacing between races (2.0.0, V2-2.4, proposal § 4.2): conflicts are reported with three suggestions and never
applied; a B race needs one week less after it; counts of A races and XL-XXL trails over 12 months."""

from datetime import date, timedelta

from app.season import spacing
from app.season.model import Season, SeasonRace


def race(rid, name, day, priority, kind="road", km=None, gain=None):
    return SeasonRace(id=rid, name=name, date=day, priority=priority, kind=kind, distance_km=km, gain_m=gain)


def test_marathon_a_six_weeks_before_a_trail_l_a_is_a_conflict():
    """Gap 6 weeks, table 6-8 after a marathon: reported (lower edge), with downgrade, finish and drop."""
    m = race(1, "Marathon", date(2027, 4, 25), "A", km=42.195)
    t = race(2, "Trail L", m.date + timedelta(weeks=6), "A", "trail", 70, 4700)
    got = spacing.check(Season((m, t)))
    assert len(got) == 1 and got[0].kind == "gap" and got[0].level == "tight"
    assert [s["action"] for s in got[0].suggestions] == ["downgrade", "finish", "drop"]
    assert got[0].suggestions[0] == {"action": "downgrade", "race_id": 1, "race": "Marathon", "priority": "B"}
    assert m.priority == "A"  # nothing applied


def test_10k_b_three_weeks_before_a_trail_a_is_fine():
    """Example (a) of the proposal: a 10 km B race 3 weeks before the trail A race reports nothing."""
    ten = race(1, "10 km", date(2027, 5, 23), "B", km=10)
    t = race(2, "Trail M", ten.date + timedelta(weeks=3), "A", "trail", 60, 3000)
    assert spacing.check(Season((ten, t))) == []


def test_example_b_both_ways():
    """Marathon A then trail B 6 weeks later: fine (4 weeks minimum); marathon B then trail A: warned."""
    day = date(2027, 4, 25)
    trail_day = date(2027, 6, 5)
    ok = Season((race(1, "Annecy", day, "A", km=42.195), race(2, "Transju", trail_day, "B", "trail", 45, 1500)))
    assert spacing.check(ok) == []
    warned = spacing.check(Season((race(1, "Annecy", day, "B", km=42.195),
                                   race(2, "Transju", trail_day, "A", "trail", 45, 1500))))
    assert [(c.kind, c.level) for c in warned] == [("gap", "tight")]
    assert warned[0].suggestions[0]["priority"] == "C"


def test_short_gap_and_c_races():
    """Two weeks between a trail L A and a half B: short; a C race is never checked."""
    t = race(1, "Trail L", date(2027, 6, 5), "A", "trail", 70, 4700)
    half = race(2, "Half", t.date + timedelta(weeks=2), "B", km=21.1)
    assert spacing.check(Season((t, half)))[0].level == "short"
    c = race(3, "Fun run", t.date + timedelta(days=10), "C", km=10)
    assert spacing.check(Season((t, c))) == []


def test_classes_of_races():
    """Road by distance; trail by ITRA category (70 km / 4,700 m = L; 170 km / 10,000 m = XL-XXL row)."""
    d = date(2027, 1, 1)
    assert spacing.spacing_class(race(1, "", d, "A", km=10)) == "short"
    assert spacing.spacing_class(race(1, "", d, "A", km=42.2)) == "marathon"
    assert spacing.spacing_class(race(1, "", d, "A", "trail", 30, 1000)) == "marathon"
    assert spacing.spacing_class(race(1, "", d, "A", "trail", 70, 4700)) == "L"
    assert spacing.spacing_class(race(1, "", d, "A", "trail", 170, 10000)) == "XL"


def test_counts_of_a_races_and_long_trails():
    """3 A races in 12 months: warned; 4: short. 3 XL-XXL trails in 12 months: short."""
    d = date(2027, 1, 10)
    a3 = [race(i, f"A{i}", d + timedelta(weeks=16 * i), "A", km=10) for i in range(3)]
    assert [c.level for c in spacing.check(Season(tuple(a3))) if c.kind == "a_races"] == ["tight"]
    a4 = [race(i, f"A{i}", d + timedelta(weeks=12 * i), "A", km=10) for i in range(4)]
    assert [c.level for c in spacing.check(Season(tuple(a4))) if c.kind == "a_races"] == ["short"]
    xl = [race(i, f"U{i}", d + timedelta(weeks=17 * i), "B", "trail", 160, 9000) for i in range(3)]
    assert [c.level for c in spacing.check(Season(tuple(xl))) if c.kind == "per_year"] == ["short"]
