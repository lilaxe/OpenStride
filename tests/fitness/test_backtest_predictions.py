"""Backtest of the race predictions (scripts/backtest_predictions.py): reference formulas and error summary."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backtest_predictions.py"
spec = importlib.util.spec_from_file_location("backtest_predictions", SCRIPT)
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)


def test_reference_formulas():
    """Riegel: 10 km in 40:00 gives a half marathon in 1:28:15; Vickers: a marathon slower than Riegel, faster with more km a week."""
    assert bt.riegel(2400, 10, 21.0975) == pytest.approx(5295, abs=2)
    low, high = bt.vickers_marathon(2400, 10, 40), bt.vickers_marathon(2400, 10, 100)
    assert bt.riegel(2400, 10, 42.195) < high < low


def test_summary_of_the_errors():
    """Mean absolute error, bias and shares within 3 and 5 %; None without a race."""
    assert bt.summary([0.02, -0.04, 0.06]) == {"n": 3, "mae": 4.0, "bias": 1.3, "within_3": 33, "within_5": 67}
    assert bt.summary([]) is None
