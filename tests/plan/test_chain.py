"""Season plan (app.plan.chain, app.plan.service.season_anchors): every race of the season with its own preparation."""

from datetime import date, timedelta

from app.plan import service
from app.plan.chain import build_season
from app.plan.generator import build_plan
from app.plan.live_estimate import plan_estimate
from app.plan.periodization import race_frames

TODAY = date(2026, 3, 2)


def race(weeks: int, km: float, name: str, priority: str = "A", **extra) -> dict:
    day = TODAY + timedelta(weeks=weeks, days=6)
    return {"id": weeks, "name": name, "event_date": day.isoformat(), "distance_km": km,
            "days_left": (day - TODAY).days, "priority": priority, "kind": extra.pop("kind", "road"),
            "status": "planned", **extra}


def season(races: list[dict], main: int = 0, offset: int = 0, trajectory: dict | None = None) -> dict:
    args = dict(today=TODAY + timedelta(weeks=offset), race=races[main], goal="x", level="advanced", runs_per_week=5,
                start_km=45, vdot=47, season_races=[], week_offset=offset, trajectory=trajectory)
    parts = [{"race": r, "goal": service.race_goal(r), "target_s": None, "target_vdot": None, "season_races": []}
             for r in races]
    return build_season(build_plan, args, parts, main, "10k")


def sessions(plan: dict, day: str) -> list[dict]:
    return next(d["sessions"] for w in plan["weeks"] for d in w["days"] if d["date"] == day)


def quality(weeks: list[dict]) -> int:
    return sum(s["kind"] == "Q" for w in weeks for d in w["days"] for s in d["sessions"])


def test_each_race_gets_its_own_preparation_and_a_transition():
    """Road A, trail B, road A: three preparations in date order, an easy transition after each race but the last."""
    races = [race(10, 21.1, "Half"), race(18, 45, "Trail", "B", kind="trail", elevation_gain_m=2300),
             race(40, 42.195, "Marathon")]
    plan = season(races, main=2)
    sp = plan["season_plan"]
    assert [r["name"] for r in sp["races"]] == ["Half", "Trail", "Marathon"] and sp["races"][2]["main"]
    assert [w["index"] for w in plan["weeks"]] == list(range(1, len(plan["weeks"]) + 1))
    for r in races:
        assert any(s["kind"] == "R" for s in sessions(plan, r["event_date"]))
    assert len(sp["transitions"]) == 2
    transition = [w for w in plan["weeks"] if w.get("transition")]
    assert transition and quality(transition) == 0
    trail_weeks = [w for w in plan["weeks"] if w.get("part") == 1 and w["phase"] != "taper"]
    assert any((w.get("vertical") or {}).get("gain_m") for w in trail_weeks)  # the trail block climbs
    assert plan["goal"] == "marathon" and plan["meta"]


def test_target_estimate_only_credits_remaining_weeks_of_its_own_preparation():
    """A past week, the previous race and its recovery cannot inflate the projected gain or core volume."""
    plan = season([race(12, 42.195, "Marathon"), race(23, 21.0975, "Half")], main=1)
    own = [w for w in plan["weeks"] if w.get("part") == 1]
    for w in plan["weeks"]:
        w["target_km"] = 30 if w.get("part") == 1 else 120
    own[0]["done_km"] = 30
    today = date.fromisoformat(own[1]["monday"])
    result = plan_estimate(plan, today, goal="half", distance_km=21.0975, target_s=6000,
                           current_vdot=45, weekly_km=35)
    inputs = result["inputs"]
    assert inputs["weeks"] == len(inputs["profile"]) == len(own) - 1
    assert inputs["planned_km"] == 30
    assert inputs["planned_done_weeks"] == 1


def test_finish_only_has_no_target_probability():
    """A half marathon in the recovery after a marathon cannot borrow the marathon build for a time goal."""
    plan = season([race(12, 42.195, "Marathon"), race(13, 21.0975, "Half")], main=1)
    result = plan_estimate(plan, TODAY, goal="half", distance_km=21.0975, target_s=6000,
                           current_vdot=45, weekly_km=35)
    assert not result["available"] and "probability_pct" not in result


def test_race_too_soon_after_another_is_run_for_the_finish():
    """A 50 km a week after a marathon: no preparation of its own, placed in the transition, flagged."""
    races = [race(12, 42.195, "Marathon"), race(13, 50, "Ultra", "B", kind="trail", elevation_gain_m=2000)]
    plan = season(races)
    sp = plan["season_plan"]
    assert sp["races"][1]["finish_only"] and sp["races"][1]["weeks"] is None
    assert plan["weeks"][-1]["transition"]
    run = next(s for s in sessions(plan, races[1]["event_date"]) if s.get("season_race"))
    assert "Too soon after Marathon" in run["description"]
    assert any("advised" in w for w in sp["warnings"])


def test_recomputing_keeps_the_weeks_of_every_block():
    """A recomputation later in the season keeps the dates and numbering, in any block."""
    races = [race(8, 10, "10 km"), race(20, 21.1, "Half", "B"), race(34, 42.195, "Marathon")]
    plan = season(races, main=2)
    for offset in (5, 12, 23):
        later = season(races, 2, offset, plan["trajectory"])
        assert [(w["index"], w["monday"]) for w in later["weeks"]] == [
            (w["index"], w["monday"]) for w in plan["weeks"][offset:]]


def test_anchors_of_a_season(monkeypatch):
    """A races, double peak merged, B races after the last A prepared, B before it placed inside, closing C race."""
    events = [race(4, 10, "B early", "B"), race(10, 21.1, "A half"), race(16, 10, "A close"),  # double peak with A2
              race(36, 42.195, "A marathon"), race(40, 21.1, "C mid", "C"),
              race(44, 30, "B trail", "B", kind="trail", elevation_gain_m=1500), race(48, 10, "C last", "C")]
    monkeypatch.setattr(service, "list_events", lambda db: events)
    names = [a["name"] for a in service.season_anchors(object(), events[-1], TODAY)]
    assert names == ["A close", "A marathon", "B trail", "C last"]


def test_race_asked_for_is_always_prepared(monkeypatch):
    """A B race chosen in the plan form gets its own preparation; the A race after it is left out (the plan ends
    with its race)."""
    events = [race(6, 10, "City 10 km", "B"), race(30, 42.195, "Marathon")]
    monkeypatch.setattr(service, "list_events", lambda db: events)
    assert [a["name"] for a in service.season_anchors(object(), events[0], TODAY)] == ["City 10 km"]


def test_plan_ends_with_its_race(monkeypatch):
    """A plan up to the marathon leaves the trail B after it out; a plan up to the trail covers both, the
    priorities building it (the A marathon gets its own preparation first)."""
    events = [race(20, 42.195, "Marathon"), race(26, 45, "Trail B", "B", kind="trail", elevation_gain_m=2500)]
    monkeypatch.setattr(service, "list_events", lambda db: events)
    assert [a["name"] for a in service.season_anchors(object(), events[0], TODAY)] == ["Marathon"]
    assert [a["name"] for a in service.season_anchors(object(), events[1], TODAY)] == ["Marathon", "Trail B"]


def test_two_races_in_the_same_week(monkeypatch):
    """Two races on the same day or the same week: a single preparation, that of the race asked for, else of the
    higher priority."""
    road, trail = race(20, 21.1, "Half", "B"), race(20, 35, "Trail", "B", kind="trail", elevation_gain_m=1500)
    monkeypatch.setattr(service, "list_events", lambda db: [road, trail])
    trail["id"] = 99
    for asked in (road, trail):
        anchors = service.season_anchors(object(), asked, TODAY)
        assert [a["name"] for a in anchors] == [asked["name"]]
        assert any(s["kind"] == "R" for s in sessions(season(anchors), asked["event_date"]))
    first, later = race(12, 21.1, "Half"), race(12, 10, "City 10 km", "B")
    first["event_date"] = (TODAY + timedelta(weeks=12, days=5)).isoformat()  # Saturday, then Sunday
    last = race(30, 42.195, "Marathon", "C")
    monkeypatch.setattr(service, "list_events", lambda db: [first, later, last])
    assert [a["name"] for a in service.season_anchors(object(), last, TODAY)] == ["Half", "Marathon"]


def test_plan_of_a_race_run_for_the_finish():
    """Plan asked for a race too close to the A race before it: it is built, the race on its day in the recovery."""
    races = [race(12, 42.195, "Marathon"), race(14, 10, "City 10 km", "C")]
    plan = season(races, main=1)
    assert plan["season_plan"]["races"][1]["finish_only"] and plan["goal"] == "10k"
    assert any(s.get("season_race") == "C" for s in sessions(plan, races[1]["event_date"]))
    assert plan["trajectory"]["n_weeks"] == len(plan["weeks"]) and plan["trajectory"]["version"]
    later = season(races, main=1, offset=4, trajectory=plan["trajectory"])  # computed again a month later
    assert [w["index"] for w in later["weeks"]] == list(range(5, len(plan["weeks"]) + 1))


def test_race_asked_for_and_cancelled():
    """The selected race was cancelled. Ask for a new selection even if another race is available."""
    assert service._requested_race([], 7, None, False, TODAY) is None
    assert service._requested_race([race(9, 10, "Next")], 7, None, False, TODAY) is None
    assert service._requested_race([race(9, 10, "Next")], None, None, False, TODAY)["name"] == "Next"


def test_priority_of_the_race_prepared_lightens_its_week_only():
    """B or C race prepared: a single taper week (70 % / 90 % of the peak); A: the taper of the distance."""
    assert sum(f.taper_step is not None for f in race_frames("marathon", 16)) == 3
    for priority, factor in (("B", 0.7), ("C", 0.9)):
        taper = [f for f in race_frames("marathon", 16, priority=priority) if f.taper_step is not None]
        assert [(f.race_week, f.taper_factor) for f in taper] == [(True, factor)]


def test_recovery_follows_the_race_length():
    """Reverse taper by race: a few days after a 10 km, about three weeks from a quarter of the peak after a
    marathon, longer still after a long trail; a C race recovers faster."""
    from app.plan.chain import recovery_shares
    assert len(recovery_shares("10k")) == 1 and len(recovery_shares("marathon")) == 3
    assert recovery_shares("marathon")[0] <= 0.25 and len(recovery_shares("trail-l")) >= 4
    assert recovery_shares("marathon", "C")[0] > recovery_shares("marathon")[0]


def test_recovery_is_not_shortened_by_the_next_race():
    """A half six weeks after a marathon: the three recovery weeks stay, rising, before its short preparation."""
    races = [race(12, 42.195, "Marathon"), race(18, 21.1, "Half", "B")]
    plan = season(races)
    rec = [w for w in plan["weeks"] if w.get("transition")]
    assert [w["recovery_share"] for w in rec] == [0.25, 0.45, 0.65]
    assert rec[0]["target_km"] < rec[1]["target_km"] < rec[2]["target_km"]
    assert quality(rec) == 0
    first_prep = next(w for w in plan["weeks"] if w.get("part") == 1)
    assert first_prep["target_km"] <= rec[-1]["target_km"] * 1.15  # no jump back to the old volume


def test_advice_flags_the_choices_to_check():
    """Three A races, strength off and a trail race without shock weekend each give a warning; a merged A race a note."""
    from app.plan.season_advice import advise
    base = {"priority": "A", "prep_start": "2026-03-02", "prep_weeks": 20, "coverage": None, "suggestions": []}
    races = [{**base, "name": "M", "date": "2026-07-19", "goal": "marathon"},
             {**base, "name": "T", "date": "2026-10-10", "goal": "trail-l", "prep_start": "2026-07-27", "prep_weeks": 11},
             {**base, "name": "H", "date": "2027-01-10", "goal": "half"}]
    out = advise(races, merged=[{"name": "X", "date": "2026-05-01"}], warnings=[], profile={"trips": []},
                 strength=False, today=TODAY)
    topics = [(a["level"], a["topic"]) for a in out]
    assert ("warn", "season") in topics and ("info", "season") in topics
    assert topics.count(("warn", "strength")) == 2  # marathon and trail, not the half
    assert ("warn", "shock") in topics and ("warn", "length") in topics  # trail L: 11 weeks, 20 advised


def test_marathon_is_followed_by_four_days_without_running():
    """After a Sunday marathon the recovery week has no run from Monday to Thursday (4 days of rest); a 10 km
    keeps its recovery week as built."""
    from app.plan.chain import rest_layout
    marathon = {"event_date": "2027-04-25", "goal": "marathon", "priority": "A"}
    layout = rest_layout(marathon, date(2027, 4, 26), 3)
    assert layout["easy_days"] == [4, 5, 6] and layout["runs_per_week"] == 3 and layout["long_day"] == 6
    assert rest_layout(marathon, date(2027, 5, 3), 3) == {}
    assert rest_layout({"event_date": "2027-04-25", "goal": "10k", "priority": "A"}, date(2027, 4, 26), 3) == {}


def test_update_option_switches_the_other_races():
    """"Other races" in Update options: stored in the settings, named in the version summary, and an
    unchanged option keeps the settings as they are."""
    from app.plan import saved_options
    plan = {"goal": "marathon", "runs_per_week": 4, "weeks": []}
    params = {"runs_per_week": 4}
    new = saved_options.with_options(params, plan, {"other_races": False}, TODAY)
    assert new["other_races"] is False
    before, after = saved_options.options_state(params, plan, TODAY), saved_options.options_state(new, plan, TODAY)
    assert before["other_races"] and not after["other_races"]
    assert "other races ignored" in saved_options.options_label(before, after)


def test_update_option_switches_strength():
    """Strength in Update options: stored in the settings, named in the version summary; on by default."""
    from app.plan import saved_options
    plan = {"goal": "marathon", "runs_per_week": 4, "weeks": []}
    params = {"runs_per_week": 4}
    new = saved_options.with_options(params, plan, {"strength": False}, TODAY)
    assert new["strength"] is False
    before, after = saved_options.options_state(params, plan, TODAY), saved_options.options_state(new, plan, TODAY)
    assert before["strength"] and not after["strength"]
    assert "strength off" in saved_options.options_label(before, after)


def test_strength_warning_links_to_the_option():
    """The "strength is switched off" warning of a marathon carries the action opening the Strength option."""
    from datetime import date
    from app.plan import season_advice
    race = {"name": "Annecy", "date": "2027-04-25", "priority": "A", "goal": "marathon", "prep_start": "2026-12-07",
            "prep_weeks": 20, "coverage": None, "suggestions": []}
    out = season_advice.advise([race], merged=[], warnings=[], profile=None, strength=False, today=date(2026, 12, 21))
    item = next(a for a in out if a["topic"] == "strength")
    assert item["action"] == {"label": "Switch strength on", "option": "strength"}
