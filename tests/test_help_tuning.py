"""Help values that follow the Tuning tab (data-tune, data-zone in index.html) against the registry and the code."""

import re
from pathlib import Path

from app.plan import tuning, tuning_tab
from app.workouts.intensities import INTENSITIES

INDEX = (Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "index.html").read_text(encoding="utf-8")


def test_tuned_values_of_the_help_name_known_parameters():
    """Each data-tune of the Help names a registered parameter, a known goal when given, and a known format."""
    found = re.findall(r'<span data-tune="([a-z0-9_]+)" data-fmt="([a-z]+)"(?: data-goal="([a-z0-9]+)")?>', INDEX)
    assert len(found) >= 10
    for key, fmt, goal in found:
        assert key in tuning.BY_KEY, key
        assert fmt in ("pct", "over", "weeks", "km", "less", "gh"), fmt
        assert not goal or goal in tuning.BY_KEY[key].goals, (key, goal)


def test_help_pace_zones_are_the_zones_of_the_code():
    """Help > Paces lists the pace zones of the Tuning tab, with the default range of the code."""
    rows = re.findall(r'data-zone="([a-z0-9_]+)" style="--a:(\d+);--b:(\d+);', INDEX)
    assert sorted(k for k, _, _ in rows) == sorted(tuning_tab.zone_keys())
    for key, a, b in rows:
        lo, hi = INTENSITIES[key][2]
        assert (int(a), int(b)) == (round(lo * 100), round(hi * 100)), key
