"""Climbing circuits of a saved trail plan across its updates (seeded database, subprocess)."""

import pytest

from tests.fitness.conftest import run_scenario


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    pytest.importorskip("sqlalchemy")
    return run_scenario("tests/plan/_trail_circuits_scenario.py", tmp_path_factory.mktemp("circuits_db"))


@pytest.fixture(scope="module")
def steps(out):
    return out["steps"]


def test_circuits_go_on_after_an_update(steps):
    """Two updates during the plan: climb, descent, mixed stay in turn and the dose stays that of the D+ missing, none being logged."""
    for step in steps:
        versions = [v for _, v, _ in step["circuits"]]
        assert len(versions) >= 5 and versions == [("climb", "descent", "mixed")[i % 3] for i in range(len(versions))]
        assert min(m for _, _, m in step["circuits"]) >= 150


def test_past_circuits_stay_as_planned(steps):
    """The circuits of the days gone keep their content through an update."""
    for before, after in zip(steps, steps[1:], strict=False):
        gone = [c for c in before["circuits"] if c[0] < after["today"]]
        assert gone and [c for c in after["circuits"] if c[0] < after["today"]] == gone


def test_circuit_done_early_stays_as_done(out):
    """A circuit logged the day before its day keeps its content through an update that would resize it."""
    before, after = out["done_early"]
    assert before and after == before


def test_updated_plan_keeps_terrain(steps):
    """Both updates retain the terrain inputs so later edits can refresh coverage and circuit sizes."""
    assert steps[1]["recent"] is not None
    assert steps[2]["recent"] is None  # less than 60 km left in the 12-week history
    for step in steps[1:]:
        assert step["terrain"]["days"]["0"] == []  # a flat day holds no climbing means
        assert not step["estimated"]
