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
    assert vdot_from_mas(easy) == pytest.approx(3.5 + (vdot_from_mas(12) * 10 / 12 - 3.5) / 0.70)
    old = rl.mas_from_effort(10 / 3.6, 0.70, previous=True)
    assert vdot_from_mas(old) == pytest.approx(3.5 + (vdot_from_mas(10) - 3.5) / 0.70)
    assert rl.mas_from_effort(10 / 3.6, 1.0) == pytest.approx(10)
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


@pytest.fixture
def history():
    """Five easy runs, and two later efforts that must stay out of today's estimate."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.db.base import Base
    from app.fitness import cache
    from tests.fitness._scenario import _activity

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    cache.invalidate()
    with Session(engine) as db:
        db.add_all(_activity(i, DAY + timedelta(days=i), 8, 48, 150 if i <= 0 else 185) for i in range(-4, 3))
        db.commit()
        yield db
    cache.invalidate()
    engine.dispose()


def test_resting_hr_coverage_and_override(history):
    """Three watch days in seven enable the median. Profile overrides it for both estimates until cleared."""
    from datetime import datetime

    from app.db.models import DailyWellness
    from app.fitness import cache, physio_settings, training_status

    def level():
        return cache.fitness_reference(history, DAY)["runs"]

    first = level()
    assert first["hr_rest_source"] == "config"
    history.add_all(DailyWellness(date=DAY + timedelta(days=i), source="garmin", resting_hr=66, fetched_at=datetime.now())
                    for i in (-4, -3, 1))
    history.add(DailyWellness(date=DAY, source="garmin", resting_hr=0, fetched_at=datetime.now()))
    history.commit()
    assert level() == first
    history.add(DailyWellness(date=DAY - timedelta(days=2), source="garmin", resting_hr=90, fetched_at=datetime.now()))
    history.commit()
    mixed = level()
    assert mixed["hr_rest_source"] == "mixed" and mixed["hr_rest_measured"] == 3
    assert mixed["hr_rest"] == 66 and mixed["mas"] > first["mas"]
    trend = training_status.estimate_vo2max(history, datetime.combine(DAY, datetime.max.time()), 8)
    assert trend["hr_rest_source"] == "mixed" and trend["hr_rest_measured"] == 3
    assert trend["hr_rest"] == 66 and trend["recent_samples"] == 5
    physio_settings.save(history, {"hr_rest": 58})
    assert level()["hr_rest"] == 58 and level()["hr_rest_source"] == "profile"
    vo2 = training_status.estimate_vo2max(history, datetime.combine(DAY, datetime.max.time()), 8)
    assert vo2["hr_rest_source"] == "profile" and vo2["hr_rest"] == 58
    physio_settings.save(history, {})
    assert level() == mixed


def test_automatic_heart_rates_name_their_source(history, monkeypatch):
    """Empty profile fields: value in use and its source, also with a value entered; Analysis shows the resting HR of the same week."""
    from datetime import datetime

    from app.db.models import DailyWellness
    from app.fitness import cache, physio_auto, physio_settings, training_status

    monkeypatch.setattr(physio_auto, "source_hr_zones", lambda db: None)
    monkeypatch.setattr(physio_auto, "HR_MAX", 0)
    auto = physio_auto.automatic(history, DAY)
    assert (auto["hr_rest"], auto["hr_rest_source"], auto["zones"]) == (physio_auto.HR_REST, "default", None)
    history.add_all(DailyWellness(date=DAY - timedelta(days=i), source="garmin", resting_hr=44 + i, fetched_at=datetime.now()) for i in range(3))
    history.commit()
    auto = physio_auto.automatic(history, DAY)
    assert (auto["hr_rest"], auto["hr_rest_source"]) == (45, "watch")
    now = datetime.combine(DAY, datetime.max.time())
    shown = cache.fitness_reference(history, DAY)["runs"], training_status.estimate_vo2max(history, now, 8)
    assert all(x["hr_rest_week"] == 45 and x["hr_rest_week_watch"] for x in shown)  # same figure in Analysis
    physio_settings.save(history, {"hr_rest": 58})
    assert physio_auto.automatic(history, DAY) == auto
    assert cache.fitness_reference(history, DAY)["runs"]["hr_rest_week"] == 58
    assert (auto["hr_max"] is None) == (auto["hr_max_source"] is None)


def test_no_future_hr_and_reused_curve(history, monkeypatch):
    """Later peaks stay out. An overlapping slider request only computes missing weeks."""
    from app.fitness import cache, physio_settings

    monkeypatch.setattr(physio_settings, "hr_max_override", lambda db: None)
    assert rl.recent_runs_level(history, DAY)["hr_max"] == 170
    assert rl.recent_runs_level(history, DAY + timedelta(days=2))["hr_max"] == 205
    calls = []
    original = rl.level_on

    def counted(levels, day):
        calls.append(day)
        return original(levels, day)

    monkeypatch.setattr(rl, "level_on", counted)
    yesterday = DAY - timedelta(days=1)
    first = cache.level_series(history, DAY, (DAY,))
    assert cache.level_series(history, DAY, (yesterday, DAY, DAY)) == [None, *first, *first]
    assert calls == [DAY, yesterday]


def test_curve_expands_without_decoding_the_same_runs(history, monkeypatch):
    """Expand the curve in both directions. Each run is decoded once until resting HR changes."""
    from app.fitness import cache, physio_settings

    seen = []
    original = rl._run_level

    def counted(activity, *args):
        seen.append(activity.id)
        return original(activity, *args)

    monkeypatch.setattr(rl, "_run_level", counted)
    dates = (DAY - timedelta(days=1), DAY, DAY + timedelta(days=1))
    first = cache.level_series(history, DAY, (DAY,))
    expanded = cache.level_series(history, DAY, dates)
    assert len(set(seen)) == len(seen) == 6 and expanded[1] == first[0]
    cache.invalidate()
    assert cache.level_series(history, DAY, dates) == expanded
    physio_settings.save(history, {"hr_rest": 65})
    assert cache.level_series(history, DAY, (DAY,))[0] > first[0]


def test_coach_uses_the_same_calibrated_level_as_workouts(history):
    """A faster historic record cannot override current paces, and a fallback is calibrated once."""
    from app.fitness import coach_analysis, physio_settings
    from app.fitness.vdot import training_paces

    physio_settings.save(history, {"vo2max_pct": 10})
    bests = {"bests": {"5k": {"name": "Old race", "distance_km": 5, "moving_time_s": 1200}}}
    tile = {"level_source": {"vdot": 40}, "current": 42}
    current = coach_analysis._training_paces_block(history, bests, tile)
    assert current["source"] == "level" and current["paces"] == training_paces(40)
    record = coach_analysis._training_paces_block(history, bests, {})
    assert record["source"] == "records" and record["source_activity"] == "Old race"
    assert record["vdot"] == round(round(vdot_from_mas(15 / 0.95), 1) * 1.1, 1)
    trend = coach_analysis._training_paces_block(history, {"bests": {}}, {"current": 42})
    assert trend["source"] == "vo2max" and trend["vdot"] == 42


def test_legacy_calibration_until_reset(history):
    """A pre-existing non-zero adjustment keeps the old model through profile edits. Reset opts in once."""
    from app.db.models import AppSetting
    from app.fitness import cache, physio_settings

    history.add(AppSetting(key="physio", value='{"vo2max_pct": 5}'))
    history.commit()
    old = cache.fitness_reference(history, DAY)["runs"]
    assert old["previous_model"]
    physio_settings.save(history, {"vo2max_pct": 5, "weight_kg": 70})
    assert physio_settings.previous_run_model(history)
    physio_settings.save(history, {"vo2max_pct": 0})
    new = cache.fitness_reference(history, DAY)["runs"]
    assert not new["previous_model"] and new["mas"] > old["mas"]
    physio_settings.save(history, {"vo2max_pct": 5})
    assert not physio_settings.previous_run_model(history)


def test_fast_effort_is_evidence_only():
    """A sustained faster split is visible. An excluded run, a long pause or ordinary pace gives no warning."""
    import json

    from app.db.models import ActivityStream
    from tests.fitness._scenario import _activity

    run = _activity(1, DAY, 8, 32, 170)
    t, d, h = _stream([(1920, 8 / 1.92, 170)])
    row = ActivityStream(activity_id=run.id, time_json=json.dumps(t), distance_json=json.dumps(d),
                         heartrate_json=json.dumps(h))
    levels = [rl.RunLevel(DAY, 15, 1, activity_id=run.id, peak_ms=8 / 1.92)]
    args = (levels, [run], {run.id: row})
    found = rl._faster_effort(*args, 14, set())
    assert found["km"] == 5 and found["seconds"] == 1200 and found["fast_s"] > 1200
    assert rl._faster_effort(*args, 14, {run.id}) is None
    assert rl._faster_effort(*args, 16, set()) is None
    run.elapsed_time_s += 180
    assert rl._faster_effort(*args, 14, set()) is None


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
