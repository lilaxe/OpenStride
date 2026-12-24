"""Every JavaScript file of the interface parses (a syntax error blanks the whole page), and every function is used."""

import re
import shutil
import subprocess
from collections import Counter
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


def test_every_function_is_used():
    """A function that nothing calls is dead code, or a button that lost its click (the Save button of the Map tab, 2.2.0)."""
    scripts = [re.sub(r"^\s*//.*$", "", f.read_text(encoding="utf-8"), flags=re.M) for f in sorted(STATIC.glob("*.js"))]
    words = Counter(re.findall(r"\w+", "\n".join([*scripts, (STATIC / "index.html").read_text(encoding="utf-8")])))
    unused = [name for text in scripts for name in re.findall(r"^(?:async )?function (\w+)", text, re.M) if words[name] < 2]
    assert not unused, unused
