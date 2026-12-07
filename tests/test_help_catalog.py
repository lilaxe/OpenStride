"""Help > Tests against the test files (catalogue written by scripts/test_catalog.py)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import test_catalog  # noqa: E402


@pytest.fixture(scope="module")
def cases():
    pytest.importorskip("sqlalchemy")  # without it the suites needing it are skipped at collection: the totals would differ
    return test_catalog.collect_cases()


def test_every_test_has_a_description(cases):
    """Every test function has a one-line docstring: it is the description shown in the Help."""
    assert test_catalog.undocumented(cases) == []


def test_help_lists_every_test(cases):
    """Help > Tests and the totals of Help > Plan > Test metrics match the tests; fix with scripts/test_catalog.py."""
    current = test_catalog.INDEX.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert test_catalog.apply(current, cases) == current, "Help out of date: run .venv/Scripts/python scripts/test_catalog.py"
