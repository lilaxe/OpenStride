import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fitness.frozen_date import FIXED_TODAY

ROOT = Path(__file__).resolve().parents[2]


def run_scenario(script: str, tmp_path: Path, **env_extra):
    """Run a scenario script (path relative to the repository) on a temporary data folder and return
    its JSON output (last line printed)."""
    env = {**os.environ, "OPENSTRIDE_DATA_DIR": str(tmp_path), "PYTHONPATH": str(ROOT),
           "OPENSTRIDE_FROZEN_DATE": FIXED_TODAY.isoformat(), **env_extra}
    proc = subprocess.run([sys.executable, "-W", "ignore", str(ROOT / script)],
                          cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="session")
def scenario(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/fitness/_scenario.py", tmp_path_factory.mktemp("fitness_db"))
