"""fitness/ computations: reference formulas, then results on a seeded database (see _scenario.py)."""

import pytest

pytest.importorskip("sqlalchemy")

from app.fitness import vdot  # noqa: E402
from tests.fitness._scenario import RACE_DAYS_AGO, RACE_KM, RACE_S, TODAY  # noqa: E402

# --- level / pace formulas (no database) -----------------------------------------------------


@pytest.mark.parametrize("km", [1.5, 5.0, 10.0, 21.0975, 42.195])
def test_race_time_inverts_compute_vdot(km):
    """The race time computed from a level gives back the performance that produced it, from 1.5 km to the marathon."""
    level = vdot.compute_vdot(km, 3000)
    assert vdot.race_time_s(level, km) == pytest.approx(3000, abs=1)


def test_mas_inverts_vdot_from_mas():
    """MAS and level (VDOT) are the inverse of each other."""
    for mas in (11.0, 14.0, 17.5):
        assert vdot.mas_kmh(vdot.vdot_from_mas(mas)) == pytest.approx(mas, abs=0.01)


def test_faster_race_gives_higher_level_and_mas():
    """A faster race gives a higher level and a higher MAS."""
    assert vdot.compute_vdot(10, 2400) > vdot.compute_vdot(10, 2700) > vdot.compute_vdot(10, 3000)
    assert vdot.mas_kmh(50) > vdot.mas_kmh(40)


def test_race_time_grows_with_distance_and_pace_slows():
    """Race time and pace both grow with the distance."""
    level = 48.0
    times = [vdot.race_time_s(level, km) for km in (5, 10, 21.0975, 42.195)]
    assert times == sorted(times)
    paces = [t / km for t, km in zip(times, (5, 10, 21.0975, 42.195), strict=True)]
    assert paces == sorted(paces)  # the longer the race, the slower the pace


def test_training_paces_ordered_from_easy_to_repetition():
    """Training paces are ordered from easy to repetition; in each range the fast bound is below the slow bound."""
    paces = vdot.training_paces(48.0)
    order = ["recovery", "easy", "marathon", "threshold", "interval", "repetition"]
    assert list(paces) == order
    fast = [paces[k]["pace_fast_min_km"] for k in order]
    assert fast == sorted(fast, reverse=True)  # each type is faster than the previous one
    assert all(p["pace_fast_min_km"] < p["pace_slow_min_km"] for p in paces.values())


@pytest.mark.parametrize("value, text", [(4.5, "4:30"), (5.0, "5:00"), (6.25, "6:15")])
def test_fmt_pace(value, text):
    """Pace display (m:ss)."""
    assert vdot.fmt_pace(value) == text


# --- seeded database ---------------------------------------------------------------------------


def test_daily_load_is_minutes_times_zone(scenario):
    """Daily load is moving minutes x HR zone: identical easy days have identical loads, no load after today."""
    loads = scenario["loads"]
    # easy runs: 48 min at HR 140; long runs: 100 min at HR 142 (the zone is that of the average HR)
    race_day = (TODAY.fromordinal(TODAY.toordinal() - RACE_DAYS_AGO)).isoformat()  # race (and the run of that day): not easy
    easy = {round(v, 1) for d, v in loads.items() if v < 200 and d != race_day}
    assert len(easy) == 1  # identical easy days -> identical load
    assert min(loads.values()) > 0 and max(loads.values()) > min(loads.values())
    assert not any(d > TODAY.isoformat() for d in loads)


def test_hard_day_is_the_race_only(scenario):
    """On the seeded history only the race counts as a hard day."""
    race_day = (TODAY.fromordinal(TODAY.toordinal() - RACE_DAYS_AGO)).isoformat()
    assert scenario["hard_days"] == [race_day]


def test_form_curve_state(scenario):
    """Form curve after 10 days of rest: fatigue below fitness, positive form (state fresh), fitness slipping, form of a day = fitness - fatigue of the day before."""
    form = scenario["form"]
    assert form["available"]
    last = form["series"][-1]
    assert last["date"] == TODAY.isoformat()
    assert 0 < last["atl"] < last["ctl"]  # 10 days of rest: fatigue (fast) below fitness (slow)
    assert last["tsb"] > 0 and form["today"]["state"] == "fresh"
    assert form["today"]["ctl_change_28d"] < 0  # fitness slips during the rest
    assert all(p["tsb"] == pytest.approx(prev["ctl"] - prev["atl"], abs=0.2)
               for prev, p in zip(form["series"], form["series"][1:], strict=False))


def test_level_is_read_on_the_last_runs(scenario):
    """The level comes from the last 30 runs with a heart rate, with a consistent MAS; no race sets it."""
    level = scenario["level"]
    assert level["fitness"]["runs"]["runs_used"] == 30 and level["fitness"]["method"] == "last 30 runs"
    assert level["raw_vdot"] == pytest.approx(vdot.vdot_from_mas(level["fitness"]["runs"]["mas"]), abs=0.1)
    assert level["mas"] == pytest.approx(vdot.mas_kmh(level["vdot"]), abs=0.1)


def test_without_heart_rate_the_level_comes_from_the_reference_race(scenario):
    """Runs without heart rate: the level comes from the reference race (10 km in 45:00), found among the races."""
    fitness = scenario["race_level"]
    assert fitness["runs"] is None
    assert fitness["vdot"] == pytest.approx(vdot.compute_vdot(RACE_KM, RACE_S), abs=1.5)
    assert fitness["detected"][0]["role"] == "reference"


def test_level_curve_matches_the_level_of_each_day(scenario):
    """The weekly level curve (one pass over the history) gives, every week, the level computed for that
    day alone; MAS and Léger VO2max follow the VDOT; today's point is today's level."""
    raw, curve, by_day = scenario["level_series_raw"], scenario["level_history"], scenario["level_by_day"]
    assert raw == [v and round(v, 1) for v in by_day]
    assert any(p is None for p in curve) and curve[-1] is not None  # no level before the first runs
    factor = scenario["level"]["vdot"] / scenario["level"]["raw_vdot"]  # calibration, applied to the whole curve
    assert [p and p["vdot"] for p in curve] == [v and pytest.approx(v * factor, abs=0.11) for v in raw]
    last = curve[-1]
    assert last["vdot"] == scenario["level"]["vdot"]
    assert last["mas"] == pytest.approx(vdot.mas_kmh(last["vdot"]), abs=0.1)
    assert last["leger"] == pytest.approx(vdot.vo2max_leger(vdot.mas_kmh(last["vdot"])), abs=0.1)


def test_prediction_ordered_and_coherent(scenario):
    """Race predictions grow with the distance, low <= middle <= high, and the 10 km prediction stays in the order of the real race time."""
    pred = scenario["prediction"]
    assert pred["available"] and pred["weekly_km"] > 0 and pred["longest_km"] == 16.0
    races = {r["key"]: r for r in pred["races"]}
    assert list(races) == ["5k", "10k", "half", "marathon"]
    for r in races.values():
        assert r["low_s"] <= r["mid_s"] <= r["high_s"]
    mids = [races[k]["mid_s"] for k in ("5k", "10k", "half", "marathon")]
    assert mids == sorted(mids)
    # read on easy runs, more cautious than the race run 3 weeks ago (45:00)
    assert races["10k"]["mid_s"] == pytest.approx(RACE_S, rel=0.15)


def test_prediction_history_matches_the_prediction_of_each_day(scenario):
    """The curve of a predicted time gives, every week, the three times computed for that day alone; nothing before the first level."""
    history, by_day = scenario["prediction_history"], scenario["prediction_by_day"]
    assert history["dates"] == sorted(history["dates"]) and history["dates"][-1] == scenario["prediction"]["date"]
    assert not by_day[0]["available"] and by_day[-1]["available"]
    for k, race in enumerate(history["races"]):
        for time in ("low_s", "mid_s", "high_s"):
            alone = [p["races"][k][time] if p["available"] else None for p in by_day]
            assert race[time] == [v and pytest.approx(v, rel=0.002) for v in alone], (race["key"], time)
            assert race[time][-1] == alone[-1]


def test_prediction_says_what_the_level_was_read_on(scenario):
    """The prediction gives the runs read, their MAS range around the estimate and the days since the last run."""
    pred, runs = scenario["prediction"], scenario["prediction"]["runs"]
    assert 5 <= runs["runs_used"] <= 30 and runs["idle_days"] == 11
    assert pred["mas_low"] < pred["mas"] <= pred["mas_high"]
    assert pred["confidence"] == "high"


def test_training_week_without_plan(scenario):
    """Without a saved plan there is no training week."""
    assert scenario["training_week"] == {"available": False}


def test_pace_zones_are_the_same_in_every_tab():
    """The % of MAS of each zone is defined once: the Analysis / coach paces and the plan workouts use the same ranges."""
    from app.workouts.intensities import INTENSITIES
    for key, (_, family, pct) in INTENSITIES.items():
        if family == "mas_range":
            assert tuple(pct) == vdot.PACE_PCT_MAS[key], key
    assert set(vdot.ZONE_LABELS) <= set(INTENSITIES)
