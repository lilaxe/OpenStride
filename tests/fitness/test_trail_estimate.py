"""Trail race estimate (2.0.0, V2-5.3): exponent calibrated on the owner's two trail races (Montcalm to Hautacam,
about 1.26), default exponent with one result, same-category speed path, finish wording without history, cut-off
margin. Figures: a case study, as plain numbers (no personal data)."""

from datetime import date

import pytest

from app.fitness import race_prediction
from app.fitness import trail_estimate as te

TODAY = date(2026, 6, 15)
MONTCALM = {"date": "2025-08-16", "km_effort": 69.3, "elapsed_s": 6 * 3600 + 19 * 60, "race": True, "category": "S"}
HAUTACAM = {"date": "2026-05-30", "km_effort": 117.2, "elapsed_s": 12 * 3600 + 15 * 60, "race": True, "category": "L"}
ACTUAL_S = HAUTACAM["elapsed_s"]
BEFORE_HAUTACAM = date(2026, 5, 29)


def test_exponent_calibrated_on_montcalm_and_hautacam():
    """Two results of different size give the exponent of the owner's case: 1.26."""
    cal = te.calibrate_exponent([MONTCALM, HAUTACAM], TODAY)
    assert cal["value"] == pytest.approx(1.26, abs=0.005) and cal["source"] == "calibrated" and cal["results"] == 2


def test_range_contains_the_actual_time_with_that_exponent():
    """Montcalm alone with the exponent 1.26 predicts Hautacam (117.2 km-effort): the range holds the 12 h 15 and
    the middle is within a minute of it."""
    est = te.estimate([MONTCALM], 117.2, BEFORE_HAUTACAM, exponent=1.26)
    assert est["kind"] == "range" and est["method"] == "extrapolation" and est["category"] == "L"
    assert est["low_s"] < ACTUAL_S < est["high_s"] and abs(est["mid_s"] - ACTUAL_S) < 60


def test_default_exponent_with_one_result():
    """One result cannot calibrate: the default 1.15 is used and says so; two results of the same size neither."""
    est = te.estimate([MONTCALM], 117.2, BEFORE_HAUTACAM)
    assert est["exponent"] == {"value": 1.15, "source": "default", "results": 1}
    twins = [MONTCALM, {**MONTCALM, "date": "2025-09-01", "km_effort": 70.0}]
    assert te.calibrate_exponent(twins, TODAY)["source"] == "default"
    expected = MONTCALM["elapsed_s"] * (117.2 / 69.3) ** 1.15
    assert est["mid_s"] == pytest.approx(expected, abs=1)
    assert est["spread_pct"] > te.SAME_CATEGORY_SPREAD * 100  # wider than a same-category estimate


def test_same_category_uses_km_effort_per_hour_recency_weighted():
    """A race of the same category: time = km-effort / v_ke; the recent result weighs more than the old one."""
    old = {**HAUTACAM, "date": "2023-05-30", "elapsed_s": 14 * 3600}
    est = te.estimate([old, HAUTACAM], 117.2, TODAY)
    assert est["method"] == "category" and est["results"] == 2
    assert ACTUAL_S < est["mid_s"] < 14 * 3600
    assert abs(est["mid_s"] - ACTUAL_S) < abs(est["mid_s"] - 14 * 3600)
    single = te.estimate([HAUTACAM], 117.2, TODAY)
    assert single["mid_s"] == pytest.approx(ACTUAL_S, abs=1) and single["spread_pct"] == 8


def test_finish_wording_without_trail_result():
    """No trail result: no time, "finish" kind, the cut-off is passed along; results dated after today are ignored."""
    est = te.estimate([], 117.2, TODAY, cutoff_h=24)
    assert est["kind"] == "finish" and "mid_s" not in est and est["cutoff_h"] == 24 and "finish" in est["reason"]
    assert te.estimate([HAUTACAM], 117.2, date(2026, 1, 1))["kind"] == "finish"
    assert te.estimate([], None, TODAY)["available"] is False


def test_mas_gives_a_wide_range_without_trail_result():
    """No trail result but a road level (3 h 30 over the marathon): the fast end is near the road time over the km-effort, the
    range is wide, the cut-off is read. A single trail result takes over."""
    road = {"km": 42.195, "seconds": 12600}
    est = te.estimate([], 60, TODAY, cutoff_h=12, road=road)
    flat = 12600 * (60 / 42.195) ** 1.15
    assert est["kind"] == "range" and est["method"] == est["basis"] == "level" and est["results"] == 0
    assert est["mid_s"] == pytest.approx(flat * te.UNTRAINED, abs=1)
    assert 0.9 * flat < est["low_s"] < flat < est["mid_s"] < est["high_s"] and est["spread_pct"] > 2 * te.SAME_CATEGORY_SPREAD * 100
    assert est["cutoff"]["cutoff_h"] == 12
    assert te.estimate([MONTCALM], 60, TODAY, road=road) == te.estimate([MONTCALM], 60, TODAY)


def test_road_time_behind_the_mas_estimate(monkeypatch):
    """Road time over the km-effort, at the marathon at most (no road model beyond); nothing without a level."""
    asked = []
    monkeypatch.setattr(race_prediction, "predict_distance", lambda db, goal, km, level, today: asked.append((goal, km)) or {"mid_s": 100})
    assert race_prediction.flat_time(None, 20, {"vdot": 50}, TODAY) == {"km": 20, "seconds": 100}
    assert race_prediction.flat_time(None, 117.2, {"vdot": 50}, TODAY)["km"] == 42.195
    assert asked == [("half", 20), ("marathon", 42.195)]
    assert race_prediction.flat_time(None, 20, None, TODAY) is None


def test_mas_estimate_grows_with_the_race():
    """From the MAS: a longer or hillier race takes longer, and its range is wider beyond the marathon."""
    road = {"km": 42.195, "seconds": 12600}
    times = [te.estimate([], effort, TODAY, road=road) for effort in (45, 80, 150, 270)]
    assert [t["mid_s"] for t in times] == sorted(t["mid_s"] for t in times)
    assert [t["spread_pct"] for t in times] == sorted(t["spread_pct"] for t in times) and times[-1]["spread_pct"] <= 35


def test_long_outings_serve_when_there_is_no_race():
    """Without a trail race, the long trail outings are the results (basis "outings"); a race takes precedence."""
    outing = {**MONTCALM, "race": False}
    assert te.estimate([outing], 117.2, TODAY)["basis"] == "outings"
    assert te.estimate([outing, HAUTACAM], 117.2, TODAY)["basis"] == "races"


def test_cutoff_margin_levels():
    """Margin at the slow end of the range: comfortable from 15 %, tight under it, at risk beyond the cut-off."""
    h = 3600
    assert te.cutoff_margin(9 * h, 10 * h, 11 * h, 14)["level"] == "comfortable"
    tight = te.cutoff_margin(9 * h, 10 * h, 12 * h, 13)
    assert tight["level"] == "tight" and tight["margin_slow_s"] == 3600 and tight["margin_mid_pct"] == 23
    assert te.cutoff_margin(9 * h, 10 * h, 12 * h, 11)["level"] == "at_risk"
    est = te.estimate([MONTCALM], 117.2, BEFORE_HAUTACAM, cutoff_h=13.5, exponent=1.26)
    assert est["cutoff"]["cutoff_h"] == 13.5 and est["cutoff"]["margin_mid_s"] == round(13.5 * h - est["mid_s"])
