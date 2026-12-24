"""Km-effort of the runs done. Road week (app.plan.tracking.effort_km): a run with more than 200 m of D+ counts its
distance plus 1 km per 100 m of D+, for the workout status, the km done in the week and the credited long run; a rolling
run keeps its distance. Trail week: every run counts km + D+ / 100, next to its km."""

from datetime import date

import pytest

from app.plan import saved_progress, tracking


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
    # without km-effort the same run is only partial
    session.pop("tracking")
    plan["weeks"][0]["days"][0]["done"] = [_run(12.0, 600, effort=False)]
    tracking.attach_tracking(plan, date(2027, 3, 7))
    assert session["tracking"]["status"] == "partial" and "effort" not in session["tracking"]


def test_credited_long_run_uses_km_effort():
    """The long run credited for the +10 % rule is the planned one when the longest run reaches 90 % of it in
    km-effort (14 km with 300 m of D+ for a 17.5 km long run)."""
    week = {"long_km": 17.5, "days": [{"done": [_run(14.0, 300)]}]}
    assert saved_progress.credited_long_run(week) == 17.5
    week = {"long_km": 17.5, "days": [{"done": [_run(14.0, 150)]}]}
    assert saved_progress.credited_long_run(week) == 14.0


def test_attach_done_counts_road_and_trail_weeks(monkeypatch):
    """Road preparation of a season plan: runs beyond 200 m of D+ count in km-effort, in the km of the week. Trail
    preparation: every run does, in the km-effort of the week; its km stay those run."""
    from app.plan import service

    days = {"2027-03-03": [_run(12.0, 600, effort=False)],
            "2027-03-10": [_run(12.0, 600, effort=False), _run(10.0, 100, effort=False)]}
    monkeypatch.setattr(service, "_done_by_day", lambda db, first, today: {k: [dict(r) for r in v] for k, v in days.items()})
    monkeypatch.setattr(service.journal, "by_dates", lambda db, first, today: {})
    monkeypatch.setattr(service.tracking, "attach_tracking", lambda plan, today, laps, since: None)
    plan = {"goal": "marathon", "weeks": [
        {"monday": "2027-03-01", "days": [{"date": "2027-03-03", "sessions": []}]},
        {"monday": "2027-03-08", "part_goal": "trail-m", "days": [
            {"date": "2027-03-10", "sessions": [{"kind": "L", "total_km": 15.0, "gain_m": 500}]}]}]}
    service.attach_done(None, plan, date(2027, 3, 14))
    road, trail = plan["weeks"]
    assert road["done_km"] == 18 and road["days"][0]["done"][0]["effort_km"] == 18.0
    assert "done_effort_km" not in road and "planned_effort_km" not in road
    assert trail["done_km"] == 22 and trail["done_effort_km"] == 29
    assert [r["effort_km"] for r in trail["days"][0]["done"]] == [18.0, 11.0]
    assert trail["planned_effort_km"] == 20 and trail["long_effort_km"] == 20.0  # plan stored before the km-effort volume


@pytest.mark.parametrize("km, gain, status, done, judged", [
    (15.0, 500, "done", 20.0, False), (17.0, 100, "done", 18.0, True), (8.0, 1100, "done", 19.0, True),
    (9.0, 100, "partial", 10.0, False)])
def test_trail_workout_is_judged_on_km_or_km_effort(km, gain, status, done, judged):
    """15 km with 500 m of D+ planned (20 km-effort): done as planned, longer on flatter ground, or shorter and steeper;
    partial when both the km and the km-effort fall short. `judged`: the km-effort was the closest to the plan."""
    session = {"kind": "L", "total_km": 15.0, "gain_m": 500, "total_s": 7200}
    plan = {"weeks": [{"monday": "2027-03-01", "planned_effort_km": 20, "days": [
        {"date": "2027-03-06", "sessions": [session], "done": [{**_run(km, gain, effort=False), "effort_km": km + gain / 100}]}]}]}
    tracking.attach_tracking(plan, date(2027, 3, 7))
    t = session["tracking"]
    assert (t["status"], t["planned_km"], t["done_km"]) == (status, 15.0, km)
    assert t["km_effort"] == {"planned": 20.0, "done": done, "judged": judged}
    adherence = plan["weeks"][0]["adherence"]
    assert (adherence["planned_km"], adherence["unit"]) == (20.0, "km-effort")


def test_flat_weeks_do_not_lower_a_trail_plan_twice():
    """A trail week run on the flat keeps its share of the km: the plan goes down for missing volume, not for missing
    D+ (shown apart)."""
    week = {"planned_km": 50, "planned_effort_km": 70, "done_km": 50, "done_effort_km": 51}
    assert saved_progress.planned_done(week) == (70, 70.0)
    assert saved_progress.planned_done({**week, "done_km": 25, "done_effort_km": 45}) == (70, 45)
    assert saved_progress.planned_done({"planned_km": 50, "done_km": 40}) == (50, 40)


def test_credited_trail_long_run():
    """A trail long run is credited as planned from 90 % of its km-effort or of its km, otherwise for the km-effort run."""
    week = {"long_km": 20.0, "long_effort_km": 30.0, "days": [{"done": []}]}
    for km, effort, credited in ((18.0, 28.0, 30.0), (19.0, 20.0, 30.0), (12.0, 21.0, 21.0)):
        week["days"][0]["done"] = [{"sport": "run", "distance_km": km, "effort_km": effort}]
        assert saved_progress.credited_long_run(week) == credited, km
