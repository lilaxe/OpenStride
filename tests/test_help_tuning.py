"""Help values that follow the Tuning tab (data-tune, data-zone in index.html) against the registry and the code."""

import math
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


def test_help_dplus_conversions_are_those_of_the_code():
    """What 100 m of D+ is worth in the Help: steps, minutes, kcal and reps computed by the plan and the Strength tab."""
    from app.plan import terrain, urban
    from app.strength import vertical

    table = re.search(r'id="help-dplus-table">(.*?)</table>', INDEX, re.S)[1]
    minutes = round(100 / terrain.treadmill_vertical_m_h(5, 0.15) * 60)
    assert (f"<td>{round(100 / vertical.STAIR_M, -1):.0f} steps, "
            f"{round(100 / urban.climb_rate('stairs', None) * 60)} min with the way down</td>") in table
    assert (f"<td>{100 / terrain.STAIR_MACHINE_STEP_M:.0f} steps, "
            f"{round(100 / terrain.stair_machine_m_h(60) * 60)} min at 60 a minute</td>") in table
    assert f"Treadmill at 15 %, 5 km/h</td><td>{minutes} min</td>" in table
    kcal = vertical.CLIMB_KCAL_KG_100M
    assert f"{kcal:.2f} kcal per kg: {70 * kcal:.0f} kcal at 70 kg" in table
    assert f"energy of {math.ceil(100 / vertical.SQUAT_M)} squats, or {math.ceil(100 / vertical.step_up_m(0.35))} step-ups of 35 cm" in table
