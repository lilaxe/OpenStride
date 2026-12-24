"""Result shared by the requests of one display (app.fitness.cache.same_moment)."""

from concurrent.futures import ThreadPoolExecutor
import time

import pytest

from app.fitness import cache


@pytest.fixture
def computed(monkeypatch):
    """Runs a slow computation through the shared result; the count of its real runs."""
    saved, runs = [0], []
    monkeypatch.setattr(cache, "commits", lambda: saved[0])
    cache.invalidate()

    def compute():
        runs.append(1)
        time.sleep(0.05)
        return {"weeks": [1, 2]}
    yield lambda key=("coach", 8): cache.same_moment(key, compute), runs, saved
    cache.invalidate()


def test_two_requests_at_once_compute_once(computed):
    """Analysis tab: its panels and the AI text ask for the same analysis at the same time; each gets its own copy."""
    ask, runs, _ = computed
    with ThreadPoolExecutor(2) as pool:
        a, b = [f.result() for f in [pool.submit(ask), pool.submit(ask)]]
    a["weeks"].append(3)
    assert len(runs) == 1 and b == ask() == {"weeks": [1, 2]}


def test_a_change_or_a_delay_computes_again(computed, monkeypatch):
    """A setting saved, another period, a sync or ten seconds later: never an older result."""
    ask, runs, saved = computed
    ask()
    saved[0] += 1
    ask()
    ask(("coach", 24))
    cache.invalidate()
    ask(("coach", 24))
    assert len(runs) == 4
    now = time.monotonic()
    monkeypatch.setattr(cache.time, "monotonic", lambda: now + cache.SAME_MOMENT_S + 1)
    ask(("coach", 24))
    assert len(runs) == 5
