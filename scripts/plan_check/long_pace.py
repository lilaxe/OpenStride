"""Counts the long runs carrying a race-pace block (mp_km or rp_km > 0) of half and marathon plans.

Usage (from the root of the tree to measure, the `app` package of the current directory is used):
    python <path>/scripts/plan_check/long_pace.py [n_plans] [seed]
Compare two trees by running it from each root with the same arguments (same seeded profiles)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 3
sys.path.insert(0, ".")
sys.path.insert(1, HERE)
import random

import invariants as cross

rng = random.Random(SEED)
plans = pace_total = long_total = failed = 0
while plans < N:
    P = cross.random_params(rng)
    if P["goal"] not in ("half", "marathon"):
        continue
    try:
        plan, _ = cross.build(P)
    except Exception:  # noqa: BLE001
        failed += 1
        continue
    plans += 1
    for w in plan["weeks"]:
        for d in w["days"]:
            for s in d["sessions"]:
                if s["kind"] == "L":
                    long_total += 1
                    pace_total += bool(s.get("mp_km") or s.get("rp_km"))
print(f"plans {plans} (errors {failed}) long runs {long_total} with a pace block {pace_total}")
