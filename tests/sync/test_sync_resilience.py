"""Garmin sync: partial work kept on a quota error, resume, longer period, percentage of the period."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy", reason="the sync needs the application environment (requirements.txt)")

ROOT = Path(__file__).resolve().parents[2]


def _run(tmp_path) -> dict:
    env = {**os.environ, "OPENSTRIDE_DATA_DIR": str(tmp_path), "ACTIVITY_SOURCE": "garmin", "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-m", "tests.sync._scenario"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_garmin_sync_resilience(tmp_path):
    """A quota error keeps the work done, the next sync resumes, a longer period fills the gap, and the progress percentage follows the period."""
    out = _run(tmp_path)
    assert out["interrupted"]
    assert out["kept_after_interruption"] == 120  # nothing lost when the quota stops the sync
    assert out["first_sync_after_interruption"] is False
    assert out["listed_from_after_interruption"] is None  # incomplete listing: not remembered as complete
    assert out["listed_from_after_complete"] is not None
    assert out["total_after_resume"] > 120
    assert out["longer_period_start"]  # a longer period lists the history again
    assert out["longer_period_added"] > 0
    assert out["percent_mid"] == 50
