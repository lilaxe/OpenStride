"""Exact versions of the libraries (constraints.txt), read by both requirement files."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _lines(name: str) -> list[str]:
    return [line.strip() for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]


def _name(line: str) -> str:
    return re.match(r"[A-Za-z0-9._-]+", line)[0].lower().replace("_", "-")


def test_every_library_has_an_exact_version():
    """Each library of requirements.txt and requirements-dev.txt has one exact version, never a range."""
    fixed = _lines("constraints.txt")
    assert all(re.fullmatch(r"[A-Za-z0-9._-]+==[0-9.]+(; python_version (<|>=) \"3\.\d+\")?", line) for line in fixed)
    asked = [line for f in ("requirements.txt", "requirements-dev.txt") for line in _lines(f) if not line.startswith("-")]
    assert len(asked) > 8 and {_name(line) for line in asked} <= {_name(line) for line in fixed}


def test_requirements_read_the_exact_versions():
    """An installation from either file follows constraints.txt."""
    assert "-c constraints.txt" in _lines("requirements.txt") and "-r requirements.txt" in _lines("requirements-dev.txt")
