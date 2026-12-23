"""Every JavaScript file of the interface parses (a syntax error blanks the whole page)."""

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_every_javascript_file_parses():
    """`node --check` accepts every file."""
    def check(path):
        done = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True, timeout=60)
        return done.stderr[-1500:] if done.returncode else ""

    with ThreadPoolExecutor() as pool:
        errors = [e for e in pool.map(check, sorted(STATIC.glob("*.js"))) if e]
    assert not errors, "\n".join(errors)
