"""Race of a saved plan changed or deleted in Calendar after the plan was created, and plan created in the middle of a
week (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def race(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_race_change_scenario.py", tmp_path_factory.mktemp("race_db"))


def test_preview_and_save_choose_the_same_race(monkeypatch):
    """An A goal takes priority over an earlier B. A missing explicit race never falls back to another."""
    from datetime import date

    from app.plan import saved, service

    events = [dict(id=i, priority=p, name=p, event_date="2027-05-01", distance_km=10, kind="road")
              for i, p in enumerate(("B", "A"), 1)]
    monkeypatch.setattr(saved, "upcoming_events", lambda db, limit: events)
    monkeypatch.setattr(saved.tuning_store, "load", lambda db: {})
    assert service.calendar_race(events, None)["id"] == saved._resolved_params(None, {})["event_id"] == 2
    assert service.calendar_race(events, 99) is None
    assert "race_date" not in saved._resolved_params(None, {"event_id": 99})
    assert service._requested_race(events, 1, None, False, date.today()) == events[0]


def test_trail_change_clears_road_target_and_enforces_limits():
    """A road target cannot force a trail plan beyond its limits, even when only the race kind changes."""
    from app.plan import saved, service

    trail = dict(kind="trail", distance_km=10, event_date="2027-05-01", name="Trail", elevation_gain_m=500)
    plan = saved._with_race(dict(race_kind="road", goal="10k", race_km=10, target_s=2700), trail)
    assert plan["race_kind"] == "trail" and "target_s" not in plan and "goal" not in plan
    assert service._goal_or_refusal("10k", {**trail, "distance_km": 250})[1]["reason"] == "limit"


def test_fallback_is_calibrated_once(monkeypatch):
    """Without a 30-run level the already calibrated VO2 reference must never get the adjustment twice."""
    from datetime import date

    from app.plan import service

    monkeypatch.setattr(service.physio_settings, "vo2max_factor", lambda db, day=None: 1.1)
    ref = {"value": 44.0, "records_vdot": {"value": 40.0}}
    assert service._levels(None, ref, {}, None, date.today())[1:4] == (44, 44, 44)


def test_days_before_the_plan_are_not_missed(race):
    """Plan created on a Wednesday: Monday and Tuesday are marked as before the plan and count for nothing, the next
    days without a run are missed."""
    assert race["first_days_planned"] > 0 and race["first_adherence"]["count"] == 0
    assert race["before_plan"] == [True, True, False, False, False, False, False]
    assert race["days_after"] and set(race["days_after"]) == {"missed"}


@pytest.mark.parametrize("case", ["later", "sooner", "longer"])
def test_changed_race_is_signalled_then_followed(race, case):
    """A race moved or lengthened in Calendar is signalled on its plan; an update follows it, up to the list of plans."""
    now = race[case]
    assert race["in_step"] is None and now["change"] and now["after"] is None
    assert now["race"] == now["listed"] == now["last_week"] == now["expected"]


def test_target_time_does_not_survive_another_distance(race):
    """45 min entered for 10 km is kept when the race moves, dropped when it becomes a half marathon."""
    assert race["later"]["target_s"] == race["sooner"]["target_s"] == 2700
    assert race["longer"]["goal"] == "half" and race["longer"]["target_s"] is None


def test_plan_of_a_deleted_race_keeps_its_race(race):
    """Race deleted, then another one added: the plan keeps the last known date of its own race."""
    gone = race["deleted"]
    assert not gone["same_id"] and gone["change"] is None and gone["other_change"] is None
    assert gone["after_update"] == ["City 10K", race["longer"]["expected"], 21.1]


def test_race_beyond_the_planned_range_says_why(race):
    """Race changed to a 200 km trail: the plan stays as it was, and both the notice and the preview give the limit."""
    now = race["beyond"]
    assert "up to 170 km" in now["change"]["problem"] and "200 km" in now["change"]["problem"]
    assert not now["preview"]["possible"] and "up to 170 km" in now["preview"]["summary"]
    assert now["after"] == now["change"] and now["same_plan"] and now["version"][0] == now["version"][1]


@pytest.mark.parametrize("weeks", [11, 13, 16, 22])
def test_moved_race_keeps_the_volume_lowered_after_missed_runs(weeks):
    """Plan lowered to the 20 km a week really run: a race moved sooner or later restarts from there, not from the 40 km
    planned; past weeks are untouched."""
    from app.plan import volume
    from app.plan.periodization import race_frames

    old = volume.week_volumes(race_frames("10k", 12), 32, 42)
    lowered = {"from_week": 7, "done_km_per_week": 20.0}
    frames = race_frames("10k", weeks)
    kept = volume.reproject_volumes(old, frames, 6, 42, None, 32)
    new = volume.reproject_volumes(old, frames, 6, 42, None, 32, lowered)
    assert new[:6] == kept[:6] == old[:6]
    assert new[6] <= 20 * (1 + volume.RETURN_INCREASE) < kept[6]


def test_older_lowering_counts_the_weeks_planned_since():
    """Lowered 2 weeks ago: the restart is the volume planned since then, not the higher weeks before."""
    from app.plan import volume
    from app.plan.periodization import race_frames

    old = [32, 35, 40, 41, 22, 24, *[25] * 6]
    new = volume.reproject_volumes(old, race_frames("10k", 14), 6, 42, None, 32, {"from_week": 5, "done_km_per_week": 20.0})
    assert new[6] <= 24 * (1 + volume.RETURN_INCREASE)


def test_moved_race_names_the_phases_changed():
    """The summary of the update counts the weeks to come gained or lost by phase; past weeks are left out."""
    from datetime import date, timedelta

    from app.plan import versions

    def plan(*phases):
        first = date(2026, 11, 30)
        return {"plan": {"weeks": [{"monday": (first + timedelta(weeks=i)).isoformat(), "phase": p} for i, p in enumerate(phases)]}}

    old, today = plan("base", "build", "specific", "taper"), date(2026, 12, 9)
    assert versions.phase_changes(old, plan("build", "base", "build", "build", "specific", "taper"), today) == "+1 base, +1 build"
    assert versions.phase_changes(old, plan("base", "build", "taper"), today) == "−1 specific"
    assert versions.phase_changes(old, old, today) == ""


@pytest.mark.parametrize("days_left, delay, warned", [(14, 12, True), (21, 4, True), (22, 12, False), (14, 3, False), (14, -1, False)])
def test_long_delay_decided_late_is_warned(days_left, delay, warned):
    """4 weeks of delay or more, 3 weeks or less before the race: the plan is said less reliable; not otherwise."""
    from datetime import date, timedelta

    from app.plan.saved_changes import late_delay

    today = date(2027, 3, 1)
    old = today + timedelta(days=days_left)
    assert bool(late_delay(old.isoformat(), (old + timedelta(weeks=delay)).isoformat(), today)) is warned


def test_calendar_tells_what_a_new_date_does(race):
    """Before the date is saved: the shift and what stays. Once saved: the weeks per phase, until the plan is updated."""
    said = race["move"]
    assert said["same_date"] == [] and "4 weeks later" in said["forecast"]["title"] and "Past weeks stay" in said["forecast"]["text"]
    assert "stays as it is" in said["past_date"]["text"] and said["none_pending"] == {}
    assert "to update: race 4 weeks later" in said["pending"]["title"] and "+" in said["pending"]["text"]
    assert said["after_update"] == {}


def test_race_entered_in_a_plan_joins_calendar(race):
    """Plan saved with a custom date: its race is in Calendar, marked, in step with the plan; a second plan for it adds
    none, and a plan that cannot be made leaves none."""
    own = race["own"]
    assert own["race"] == ["Half marathon", 21.1, "B", True] and own["change"] is None and own["same_weeks"]
    assert own["second_adds"] == 0 and own["refused"] is None and own["refused_adds"] == 0
    assert own["again"], "a race entered again is the one of Calendar, not a second one"
    assert own["moved"] == own["moved_expected"] and own["still_marked"]


def test_change_of_a_race_is_a_sentence():
    """Notice of a changed race: dates as in the interface, units, "none" for an empty field, several fields at once."""
    from app.plan.saved_changes import _race_text

    before = {"event_date": "2027-05-04", "distance_km": 21.1, "cutoff_h": None}
    now = {"event_date": "2027-06-01", "distance_km": 10, "cutoff_h": 2}
    fields = [("event_date", "date"), ("distance_km", "distance"), ("cutoff_h", "cut-off")]
    assert _race_text("City race", before, now, fields[:1]) == "City race moved from 04/05/2027 to 01/06/2027"
    assert _race_text("City race", before, now, fields[1:]) == "City race: distance changed from 21.1 to 10 km, cut-off changed from none to 2 h"
