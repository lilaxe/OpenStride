"""Done vs planned D+ / D- (2.0.0, V2-3.8): a trail session compares its D+ / D- targets with the run (recorded D+,
else the D+ entered by hand), a gap of 20 % or more is reported; a trail week sums the D+ / D- of its runs against
its targets."""

from datetime import date

from app.plan import tracking

DAY = date(2026, 12, 13)


def _plan(session, run):
    return {"weeks": [{"monday": "2026-12-07", "vertical": {"gain_m": 1500, "descent_m": 1500},
                       "days": [{"date": DAY.isoformat(), "sessions": [session], "done": [run]}]}]}


def _long(gain=600, descent=None):
    return {"kind": "L", "name": "Long trail", "total_km": 20.0, "total_s": 3 * 3600, "gain_m": gain,
            **({"descent_m": descent} if descent else {})}


def _run(gain, descent=None):
    return {"id": 7, "sport": "run", "distance_km": 20.0, "moving_time_s": 3 * 3600, "gain_m": gain,
            "descent_m": descent}


def test_long_run_30_percent_short_on_d_plus_is_reported():
    """A long run planned with 600 m of D+ and done with 420 m: the gap (-30 %) is flagged on its tracking."""
    plan = _plan(_long(600), _run(420))
    tracking.attach_tracking(plan, DAY)
    gap = plan["weeks"][0]["days"][0]["sessions"][0]["tracking"]["vertical"]["gain"]
    assert gap == {"planned_m": 600, "done_m": 420, "delta_pct": -30, "short": True}


def test_small_gap_and_descent():
    """10 % short on D+ is not flagged; the D- target of a big-descent long run is compared too."""
    plan = _plan(_long(600, descent=1200), _run(540, descent=800))
    tracking.attach_tracking(plan, DAY)
    v = plan["weeks"][0]["days"][0]["sessions"][0]["tracking"]["vertical"]
    assert not v["gain"]["short"] and v["descent"]["short"] and v["descent"]["delta_pct"] == -33


def test_no_target_or_no_altitude_no_comparison():
    """A road session (no D+ target) or a run without altitude gets no vertical comparison."""
    road = {"kind": "E", "name": "Easy", "total_km": 10.0, "total_s": 3000}
    plan = _plan(road, _run(200))
    tracking.attach_tracking(plan, DAY)
    assert "vertical" not in plan["weeks"][0]["days"][0]["sessions"][0]["tracking"]
    plan = _plan(_long(600), _run(None))
    tracking.attach_tracking(plan, DAY)
    assert "vertical" not in plan["weeks"][0]["days"][0]["sessions"][0]["tracking"]


def test_week_sums_its_runs():
    """The week sums the D+ / D- of its runs (unknown ones skipped) and compares them with its targets."""
    runs = [_run(400, 380), _run(300, None), _run(None, None)]
    v = tracking.week_vertical(runs, {"gain_m": 1500, "descent_m": 1500})
    assert v["gain_m"] == 700 and v["descent_m"] == 380 and v["gain"]["short"] and v["gain"]["delta_pct"] == -53
