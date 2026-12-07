"""Every JavaScript file of the interface parses (a syntax error blanks the whole page)."""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize("script", sorted(p.name for p in STATIC.glob("*.js")))
def test_javascript_file_parses(script):
    """`node --check` accepts the file."""
    done = subprocess.run(["node", "--check", str(STATIC / script)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
