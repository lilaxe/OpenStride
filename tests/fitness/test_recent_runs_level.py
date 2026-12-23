"""Level read on the last runs (app.fitness.recent_runs_level): pace and heart rate to MAS, steady blocks, median."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from app.fitness import recent_runs_level as rl
from app.fitness.vdot import mas_kmh, vdot_from_mas


def test_mas_from_pace_and_heart_rate():
    """The whole heart rate reserve gives the pace itself as MAS; the same pace at a lower heart rate gives a higher MAS."""
    assert rl.mas_from_effort(15 / 3.6, 1.0) == pytest.approx(15, abs=0.01)
    easy, easier = rl.mas_from_effort(10 / 3.6, 0.70), rl.mas_from_effort(10 / 3.6, 0.60)
    assert 10 < easy < easier
    assert vdot_from_mas(easy) == pytest.approx(3.5 + (vdot_from_mas(10) - 3.5) / 0.70)
    assert mas_kmh(vdot_from_mas(easy)) == pytest.approx(easy)


def _stream(speed_hr, step=5):
    """Stream of (seconds, m/s, bpm) segments."""
    t, d, h = [0], [0.0], [speed_hr[0][2]]
    for seconds, speed, hr in speed_hr:
        for _ in range(seconds // step):
            t.append(t[-1] + step)
            d.append(d[-1] + speed * step)
            h.append(hr)
    return t, d, h


def test_steady_blocks():
    """The warm-up is left out, a steady run gives blocks of 5 min, repetitions of 1 min give none."""
    blocks = rl.steady_blocks(*_stream([(480, 2.5, 110), (1200, 3.0, 140)]))
    assert len(blocks) in (3, 4)
    assert all(v == pytest.approx(3.0) and hr == pytest.approx(140, abs=1) for v, hr in blocks)
    assert rl.steady_blocks(*_stream([(480, 2.5, 120)] + [(60, 5.0, 170), (60, 2.0, 140)] * 10)) == []


def test_weighted_quantile():
    """Median of equal weights; a heavier run pulls it; quartiles in order."""
    equal = [(14.0, 1), (15.0, 1), (16.0, 1)]
    assert rl.weighted_quantile(equal, 0.5) == 15.0
    assert rl.weighted_quantile([(14.0, 1), (15.0, 1), (16.0, 6)], 0.5) > 15.0
    assert rl.weighted_quantile(equal, 0.25) < 15.0 < rl.weighted_quantile(equal, 0.75)


def test_share_moved_by_the_drift():
    """A drift above the guide lowers the share held over the half and marathon, within limits; a low drift and the 10 km change nothing."""
    assert rl.share_shift("marathon", 2.0) == rl.share_shift("half", 2.0) == 0.0
    assert rl.share_shift("marathon", 9.0) < rl.share_shift("half", 9.0) < 0
    assert rl.share_shift("marathon", 40.0) == -rl.SHIFT_MAX["marathon"]
    assert rl.share_shift("10k", 1.0) == rl.share_shift("marathon", None) == 0.0


def test_nothing_computed_by_the_watch():
    """The pace is adjusted to flat from the measured elevation: the adjusted pace and VO2max of the watch change nothing, and no level module reads them."""
    import json
    from pathlib import Path

    from app.db.models import Activity
    from app.fitness.aerobic_fitness import flat_factor

    run = Activity(id=1, distance_m=10000, moving_time_s=3000, total_elevation_gain=120, raw_json="{}")
    own = flat_factor(run)
    run.raw_json = json.dumps({"avgGradeAdjustedSpeed": 5.0, "vO2MaxValue": 70, "elevationLoss": 0})
    assert flat_factor(run) == own == pytest.approx(1 + (3.3 * 100 - 1.8 * 100) / 10000)
    sources = "".join(p.read_text(encoding="utf-8") for p in Path(rl.__file__).parent.glob("*.py"))
    assert "avgGradeAdjusted" not in sources and "vO2Max" not in sources


DAY = date(2026, 6, 1)


def _levels(n=30, every=2, mas=15.0):
    """`n` runs, one every `every` days up to DAY, their MAS spread by 1 km/h around `mas`."""
    return [rl.RunLevel(DAY - timedelta(days=every * k), mas + (k * 7 % n / n - 0.5), 0.4) for k in reversed(range(n))]


def test_a_gps_error_hardly_moves_the_level():
    """One hard run measured 10 % too fast moves the level of 30 runs by 1 % at most."""
    levels = _levels()
    wrong = [*levels[:-1], replace(levels[-1], mas=levels[-1].mas * 1.10, weight=0.9)]
    assert rl.level_on(wrong, DAY)["mas"] == pytest.approx(rl.level_on(levels, DAY)["mas"], rel=0.01)


def test_range_widens_with_the_age_of_the_last_run():
    """Each week without running widens the range, lowers the estimate half as much as the cautious bound and leaves the fast one; confidence drops."""
    levels = _levels()
    after = [rl.level_on(levels, DAY + timedelta(days=d)) for d in (0, 14, 21, 35)]
    widths = [(x["mas_high"] - x["mas_low"]) / x["mas"] for x in after]
    assert widths == sorted(widths) and widths[-1] > 2 * widths[0]
    assert [x["mas"] for x in after] == sorted((x["mas"] for x in after), reverse=True)
    assert after[-1]["mas_high"] == pytest.approx(after[0]["mas_high"], rel=0.02)
    assert [x["confidence"] for x in after] == ["high", "high", "medium", "low"]
    assert rl.detraining(7) == 0 and rl.detraining(21) == pytest.approx(0.07) and rl.detraining(200) == 0.16


def test_few_runs_widen_the_range_and_too_few_give_no_level():
    """8 runs give a wider range than 30 and a low confidence; 4 runs give no level."""
    many, few = rl.level_on(_levels(), DAY), rl.level_on(_levels(8), DAY)
    assert few["mas_high"] - few["mas_low"] > many["mas_high"] - many["mas_low"]
    assert few["confidence"] == "low" and rl.level_on(_levels(4), DAY) is None
