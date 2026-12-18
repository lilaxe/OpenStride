"""Terrain profile (2.0.0, V2-4.1): defaults (nature terrain every day), validation of each field, canonical order,
dated trips."""

from datetime import date

from app.terrain.profile import MEANS, clean, default_profile, is_default, means_of


def test_default_is_nature_terrain_every_day():
    """Every weekday has nature trails only, road hills accepted, no stairs / treadmill / trip known."""
    p = default_profile()
    assert all(p["days"][str(d)] == ["nature"] for d in range(7)) and p["road_hills"] is True
    assert p["treadmill"] is None and p["stairs_height_m"] is None and p["trips"] == [] and is_default(p)


def test_paris_profile_is_kept_in_canonical_form():
    """Weekday means in the MEANS order without duplicates, weekend D+ ordered, trips sorted by date."""
    p, errors = clean({"days": {"0": ["treadmill", "stairs", "flat", "stairs"], "6": ["nature"]},
                       "longest_climb": {"duration_s": 200, "grade_pct": 35}, "stairs_height_m": 36,
                       "treadmill": {"incline_max_pct": 15}, "weekend_gain_m": [700, 400], "road_hills": False,
                       "trips": [{"start": "2027-06-01", "days": 2, "gain_m": 2500},
                                 {"start": "2027-04-10", "days": 1, "place": " Vosges ", "gain_m": 900}]})
    assert not errors
    assert p["days"]["0"] == ["flat", "stairs", "treadmill"] and p["days"]["1"] == ["nature"]
    assert p["treadmill"] == {"incline_max_pct": 15.0, "decline_max_pct": 0.0} and p["weekend_gain_m"] == [400, 700]
    assert [t["start"] for t in p["trips"]] == ["2027-04-10", "2027-06-01"] and p["trips"][0]["place"] == "Vosges"
    assert means_of(p, date(2026, 12, 14)) == ["flat", "stairs", "treadmill"]  # a Monday


def test_invalid_fields_are_errors():
    """Unknown field or means, out-of-range numbers, NaN, a non-boolean switch and a bad trip date are errors."""
    _, errors = clean({"nope": 1, "days": {"0": ["cliff"], "9": ["flat"]}, "stairs_height_m": float("nan"),
                       "longest_climb": {"duration_s": 5, "grade_pct": 35}, "treadmill": {"incline_max_pct": 80},
                       "road_hills": "no", "weekend_gain_m": [100], "trips": [{"start": "June", "days": 2}]})
    text = " | ".join(errors)
    for part in ("unknown field: nope", "weekday 0", "weekday 9", "stairs height", "longest climb duration",
                 "treadmill incline", "road_hills", "weekend D+", "trip 1"):
        assert part in text, part
    assert set(MEANS) >= {"stairs", "treadmill", "nature"}
