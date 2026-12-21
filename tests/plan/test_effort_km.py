"""Km-effort of road weeks (app.plan.tracking.effort_km): a run with more than 200 m of D+ counts its distance plus
1 km per 100 m of D+, for the workout status, the km done in the week and the credited long run; rolling runs and
trail weeks keep the distance."""

from datetime import date

from app.plan import saved, tracking


def _run(km: float, gain: float | None, effort: bool = True) -> dict:
    r = {"id": 1, "sport": "run", "distance_km": km, "gain_m": gain, "moving_time_s": int(km * 330)}
    if effort and tracking.effort_km(r) != km:
        r["effort_km"] = tracking.effort_km(r)
    return r


def test_effort_km_counts_the_whole_d_plus_beyond_200_m():
    """Up to 200 m of D+ the run counts its distance (rolling terrain); beyond, the whole D+ adds 1 km per 100 m."""
    assert tracking.effort_km({"distance_km": 10.0, "gain_m": 200}) == 10.0
    assert tracking.effort_km({"distance_km": 10.0, "gain_m": None}) == 10.0
    assert tracking.effort_km({"distance_km": 15.0, "gain_m": 600}) == 21.0


def test_mountain_run_stands_for_a_longer_easy_run():
    """A 12 km trail run with 600 m of D+ (18 km-effort) stands for a planned 17.5 km easy run: done, with the
    split shown, and the pace gap read on the 12 km actually run."""
    session = {"kind": "E", "total_km": 17.5, "total_s": 17.5 * 330}
    plan = {"weeks": [{"monday": "2027-03-01", "days": [{"date": "2027-03-03", "sessions": [session],
                                                           "done": [_run(12.0, 600)]}]}]}
    tracking.attach_tracking(plan, date(2027, 3, 7))
    t = session["tracking"]
    assert t["status"] == "done" and t["done_km"] == 18.0
    assert t["effort"] == {"distance_km": 12.0, "gain_m": 600}
    assert t["pace_delta_s"] == 0
    # without km-effort (trail week) the same run is only partial
    session.pop("tracking")
    plan["weeks"][0]["days"][0]["done"] = [_run(12.0, 600, effort=False)]
    tracking.attach_tracking(plan, date(2027, 3, 7))
    assert session["tracking"]["status"] == "partial" and "effort" not in session["tracking"]


def test_credited_long_run_uses_km_effort():
    """The long run credited for the +10 % rule is the planned one when the longest run reaches 90 % of it in
    km-effort (14 km with 300 m of D+ for a 17.5 km long run)."""
    week = {"long_km": 17.5, "days": [{"done": [_run(14.0, 300)]}]}
    assert saved._credited_long_run(week) == 17.5
    week = {"long_km": 17.5, "days": [{"done": [_run(14.0, 150)]}]}
    assert saved._credited_long_run(week) == 14.0


def test_attach_done_sets_km_effort_in_road_weeks_only(monkeypatch):
    """attach_done counts km-effort in the weeks of a road preparation (week done km included) and the distance in
    those of a trail preparation of a season plan."""
    from app.plan import service

    days = {"2027-03-03": [_run(12.0, 600, effort=False)], "2027-03-10": [_run(12.0, 600, effort=False)]}
    monkeypatch.setattr(service, "_done_by_day", lambda db, first, today: {k: [dict(r) for r in v] for k, v in days.items()})
    monkeypatch.setattr(service.journal, "by_dates", lambda db, first, today: {})
    monkeypatch.setattr(service.tracking, "attach_tracking", lambda plan, today, laps: None)
    plan = {"goal": "marathon", "weeks": [
        {"monday": "2027-03-01", "days": [{"date": "2027-03-03", "sessions": []}]},
        {"monday": "2027-03-08", "part_goal": "trail-m", "days": [{"date": "2027-03-10", "sessions": []}]}]}
    service.attach_done(None, plan, date(2027, 3, 14))
    road, trail = plan["weeks"]
    assert road["done_km"] == 18 and road["days"][0]["done"][0]["effort_km"] == 18.0
    assert trail["done_km"] == 12 and "effort_km" not in trail["days"][0]["done"][0]
