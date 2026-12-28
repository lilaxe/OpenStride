"""Terrain profile (app.terrain.profile): places to climb per weekday, starting points, validation, earlier versions, trips."""

from datetime import date

from app.terrain.profile import SCENARIOS, clean, default_profile, is_default, means_of, place_climb, place_outing, scenario_days


def test_not_described_is_hilly_routes_every_day():
    """Every weekday has hilly routes only, nothing else known; choosing "Mountains" gives the same days but is a description."""
    p = default_profile()
    assert all(p["days"][str(d)] == ["nature"] for d in range(7)) and is_default(p)
    assert p["treadmill"] is None and p["stairs_height_m"] is None and p["trips"] == []
    mountain = clean({"scenario": "mountain", "days": scenario_days("mountain")})[0]
    assert mountain["days"] == p["days"] and not is_default(mountain)
    for key in SCENARIOS:
        profile = {**p, "scenario": key, "days": scenario_days(key)}
        assert clean(profile) == (profile, [])


def test_size_of_a_place_told_or_assumed():
    """A hill or stairs count for ten climbs in a run and an assumed height until told; hilly routes have no limit."""
    p = clean({"climb_m": {"road_hills": 60}, "outing_m": {"stairs": 150}})[0]
    assert (place_climb(p, "nature"), place_climb(p, "road_hills"), place_climb(p, "stairs")) == (None, 60, 20)
    assert (place_outing(p, "nature"), place_outing(p, "road_hills"), place_outing(p, "stairs")) == (None, 600, 150)
    assert place_climb(default_profile(), "road_hills") == 40


def test_earlier_profile_is_read():
    """Climb in seconds, two weekend limits, hill switch off and means without effect: read in the present shape."""
    p, errors = clean({"days": {"0": ["treadmill", "stairs", "flat", "stairs"], "5": ["road_hills", "nature"], "6": ["nature"]},
                       "longest_climb": {"duration_s": 200, "grade_pct": 35}, "stairs_height_m": 36, "stair_machine": True,
                       "treadmill": {"incline_max_pct": 15}, "weekend_gain_m": [700, 400], "road_hills": False,
                       "trips": [{"start": "2027-06-01", "days": 2, "gain_m": 2500},
                                 {"start": "2027-04-10", "days": 1, "place": " Vosges ", "gain_m": 900}]})
    assert not errors and set(p) == set(default_profile())
    assert p["days"]["0"] == ["stairs", "treadmill"] and p["days"]["1"] == p["days"]["5"] == ["nature"]
    assert p["climb_m"] == {"nature": 50, "road_hills": 50} and p["outing_m"] == {"nature": 700, "road_hills": 700, "stairs": None}
    assert [t["start"] for t in p["trips"]] == ["2027-04-10", "2027-06-01"] and p["trips"][0]["place"] == "Vosges"
    assert means_of(p, date(2026, 12, 14)) == ["stairs", "treadmill"]  # a Monday
    assert clean({**p, "longest_climb_m": 300, "weekend_gain_m": [1, 2]})[0] == p  # the present fields win


def test_invalid_fields_are_errors():
    """Unknown field, place or starting point, out-of-range numbers, NaN and a bad trip date are errors."""
    _, errors = clean({"nope": 1, "scenario": "moon", "days": {"0": ["cliff"], "9": ["stairs"]}, "stairs_height_m": float("nan"),
                       "climb_m": {"nature": 2}, "outing_m": {"treadmill": 100}, "treadmill": {"incline_max_pct": 80},
                       "trips": [{"start": "June", "days": 2}]})
    text = " | ".join(errors)
    for part in ("unknown field: nope", "scenario", "weekday 0", "weekday 9", "stairs height", "longest climb, hilly loop",
                 "most D+ in one run", "treadmill incline", "trip 1"):
        assert part in text, part
