"""Random plan crosscheck report: `cross.py N SEED EXAMPLES [KINDS [DETAIL ...]] [--trail]`.

The invariants live in `invariants.py` (also run by `tests/plan/test_crosscheck.py`); with `--trail`, the trail
races of `trail_invariants.py` (`tests/plan/test_trail_crosscheck.py`).
"""

import collections
import json
import random
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, ".")  # the `app` package of the current directory
sys.path.insert(1, str(Path(__file__).resolve().parent))
if "--trail" in sys.argv:  # trail races XS-XXL (V2-3.9): trail_invariants.py instead of the road invariants
    sys.argv.remove("--trail")
    from trail_invariants import TODAY, build, check, random_params
else:
    from invariants import TODAY, build, check, random_params

today = TODAY


def _ratio(message):
    before, after = map(float, message.split()[1].split("->"))
    return after / before


def _run(n_plans, rng):
    """(plans built, violations by kind, errors by message, plans with 3 quality workouts)."""
    viol, errs = collections.defaultdict(list), collections.defaultdict(list)
    n = n_qd1 = 0
    for _ in range(n_plans):
        P = random_params(rng)
        try:
            p, race = build(P)
        except Exception as e:  # noqa: BLE001 - reported as ERR lines
            errs[type(e).__name__ + ": " + str(e)[:100]].append(P)
            continue
        n += 1
        n_qd1 += P.get("qd") == 1
        for k, m in check(P, p, race):
            viol[k].append((m, P))
    return n, viol, errs, n_qd1


def _summary(n, viol, errs, n_examples):
    print("plans ok", n, "errors", sum(len(x) for x in errs.values()))
    for k, lst in errs.items():
        print("ERR", k, len(lst), json.dumps(lst[0]))
    for k, lst in sorted(viol.items(), key=lambda x: -len(x[1])):
        print(f"{k}: {len(lst)} ({len({json.dumps(P) for _, P in lst})} plans)")
        for m, P in lst[:n_examples]:
            print("   ", m, json.dumps(P))


def _plain_jumps(viol):
    """Volume jumps of plans without slider nor cap."""
    return [(m, P) for m, P in viol.get("volume_jump", []) if P["adjust"] == 0 and P["cap"] is None]


def _by_kind(viol, kinds):
    for k in kinds.split(","):
        c = collections.Counter((P["rd"],) for m, P in viol.get(k, []))
        print(k, "by race weekday", sorted(c.items()))
        c = collections.Counter((P["qd"], P["runs"]) for m, P in viol.get(k, []))
        print(k, "by (qd,runs)", sorted(c.items()))


def _examples(viol):
    long_share = [(m, P) for m, P in viol.get("long_gt_50pct", []) if P["runs"] >= 5]
    for title, found in (("volume_jump adjust=0:", _plain_jumps(viol)), ("long>50% runs>=5:", long_share)):
        print(title, len(found))
        for m, P in found[:3]:
            print("  ", m, json.dumps(P))


def _patterns(viol):
    print("== too_many_runs: race weekday")
    for m, P in viol.get("too_many_runs", []):
        day = today + timedelta(days=P["start_off"] + P["rd"], weeks=P["weeks"])
        print("  ", day.strftime("%a"), m, P["runs"], P["goal"])
    print("== volume_jump adjust0 by prior/start/ week idx/goal")
    print(sorted(collections.Counter(("prior" if P["prior"] else "noprior", "wk" + m.split()[0][1:])
                                     for m, P in _plain_jumps(viol)).items()))
    print("== hard_adjacent qd1 weekdays pattern, runs 6")
    first = {}
    for m, P in viol.get("hard_adjacent", []):
        if P["runs"] == 6:
            first.setdefault((P["goal"], P["weeks"]), (m, P))
    for m, P in list(first.values())[:3]:
        print("  ", m, json.dumps(P))


def _counts(viol, n_qd1):
    jumps, hard = _plain_jumps(viol), viol.get("hard_adjacent", [])
    print("jump cases", len(jumps), *(x for k in ("runs", "qd", "start")
                                      for x in (k, sorted(collections.Counter(P[k] for m, P in jumps).items()))))
    print("jump >30%:", sum(_ratio(m) > 1.3 for m, P in jumps))
    print("hard_adj plans by runs", sorted(collections.Counter(json.dumps(P) for m, P in hard).values())[:3],
          "n plans", len({json.dumps(P) for m, P in hard}), "of qd=+1 plans", n_qd1)


def main(argv):
    n, viol, errs, n_qd1 = _run(int(argv[1]), random.Random(int(argv[2]) if len(argv) > 2 else 1))
    _summary(n, viol, errs, int(argv[3]) if len(argv) > 3 else 2)
    if len(argv) > 4:
        _by_kind(viol, argv[4])
    if len(argv) > 5:
        _examples(viol)
    if len(argv) > 6:
        _patterns(viol)
    if len(argv) > 7:
        _counts(viol, n_qd1)
    if len(argv) > 8:
        with open(argv[8], "w") as f:
            json.dump({json.dumps(P): m for m, P in viol.get("taper_not_decreasing", [])}, f)


if __name__ == "__main__":
    main(sys.argv)
