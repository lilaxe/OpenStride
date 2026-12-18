"""Golden plans (ticket V2-1.1): the 1.x road and maintenance plans must not change while the 2.0.0 season and
trail engine is built around them. Regenerate with `scripts/plan_check/golden.py` only for an intended change."""

import difflib
import json

import pytest
from golden import CASES, GOLDEN_FILE, build_case, digest, summary

GOLDEN = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))


def test_golden_file_lists_every_case():
    """The reference file and the case table list the same plans (a new case needs a regeneration)."""
    assert sorted(GOLDEN) == sorted(CASES)


@pytest.mark.parametrize("name", list(CASES))
def test_plan_matches_its_golden_copy(name):
    """Each frozen 1.x plan (road goals, levels, presets, replay of a saved plan, maintenance) is rebuilt identical:
    same digest of the whole plan; on a change, the week summary diff shows where it happened."""
    plan = build_case(name)
    if digest(plan) == GOLDEN[name]["digest"]:
        return
    diff = "\n".join(difflib.unified_diff(GOLDEN[name]["summary"], summary(plan), "golden", "now", lineterm="", n=0))
    pytest.fail(f"plan {name} changed (regenerate with scripts/plan_check/golden.py if intended)\n"
                f"{diff or 'same week summary: change in details (paces, texts, meta)'}")
