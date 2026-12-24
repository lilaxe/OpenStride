"""Printable page of a plan."""

from datetime import date

from app.plan import print_page


def _page(plan, today):
    """Page as read: the characters that keep a number with its unit are plain ones again."""
    return print_page.render(plan, today).replace("\u00a0", " ").replace("\u2060", "")


def _plan(n=3, sessions=None):
    sessions = sessions or [{"kind": "Q", "name": "6 × 1000 m <b>", "total_km": 12.0, "total_s": 3900}]
    weeks = [{"index": k + 1, "monday": f"2026-12-{7 * k + 7:02d}", "phase": "base", "planned_km": 40,
              "days": [{"date": f"2026-12-{7 * k + 8:02d}", "sessions": sessions}]}
             for k in range(n)]
    return {"plan": {"weeks": weeks}, "race": {"name": "City & 10K", "event_date": "2026-12-23", "distance_km": 10.0}}


def test_coming_weeks_only():
    """Weeks over are left out, the current one stays; names are escaped."""
    page = _page(_plan(), date(2026, 12, 14))
    assert "<b>W1</b>" not in page and "<b>W2</b>" in page and "<b>W3</b>" in page
    assert "6 × 1000 m &lt;b&gt;" in page and "City &amp; 10K" in page


def test_a_box_for_each_workout():
    """One box per workout, already ticked when it is done; a day without workout says "Rest" and has none."""
    done = {"kind": "E", "name": "Easy run", "total_km": 10.0, "tracking": {"status": "done"}}
    page = _page(_plan(1, [done, {"kind": "S", "name": "Core"}]), date(2026, 12, 8))
    table = page[page.index("<tbody>"):]
    assert table.count('class="box') == 2 and table.count('class="box done"') == 1
    assert table.count('<div class="rest">') == 0  # days out of the plan stay empty
    assert '<div class="rest">Rest</div>' in _page(_plan(1, [{"kind": "S", "name": "Core"}]) | {
        "plan": {"weeks": [{"index": 1, "monday": "2026-12-07", "days": [{"date": "2026-12-08", "sessions": []}]}]}}, date(2026, 12, 8))


def test_details_of_a_workout():
    """Distance and D+ follow the name, then the time; the distance is not written twice."""
    trail = {"kind": "L", "name": "Trail long run 17.5 km", "total_km": 17.5, "gain_m": 1200, "total_s": 8430}
    page = _page(_plan(1, [trail]), date(2026, 12, 8))
    assert '<span class="size">D+ 1,200 m</span><span class="more"> · ≈ 2 h 20</span>' in page and page.count("17.5 km") == 1
    assert '<span class="size">12 km</span><span class="more"> · ≈ 1 h 05</span>' in _page(_plan(), date(2026, 12, 8))
    core = {"kind": "S", "name": "Core: McGill big 3 + anti-rotation", "total_s": 900}
    assert '<b>Core</b><span class="more"> McGill big 3 + anti-rotation · ≈ 15 min</span>' in _page(_plan(1, [core]), date(2026, 12, 8))


def test_numbers_keep_their_unit():
    """No line break between a number and its unit, its repetitions or the end of its range."""
    assert print_page._text("4 × 2 km at 95 % MAS, RPE 3-4, 1 h 05") == "4\u00a0×\u00a02\u00a0km at 95\u00a0% MAS, RPE\u00a03-\u20604, 1\u00a0h\u00a005"


def test_race_day():
    """The race is a tile of its own, also when the plan has no workout on that day."""
    page = _page(_plan(), date(2026, 12, 14))
    assert page.count('<div class="workout race">') == 0  # 23 December is not a day of this plan
    plan = _plan()
    plan["plan"]["weeks"][2]["days"].append({"date": "2026-12-23", "sessions": []})
    page = _page(plan, date(2026, 12, 14))
    assert page.count('<div class="workout race">') == 1 and '<b>City &amp; 10K</b> <span class="size">10 km</span>' in page


def test_nothing_to_print():
    """No plan, or a plan over: no page."""
    assert print_page.render({}, date(2026, 12, 14)) is None
    assert print_page.render(_plan(), date(2027, 2, 1)) is None
