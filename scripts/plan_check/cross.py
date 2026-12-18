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


def main(argv):
    n_plans = int(argv[1])
    rng = random.Random(int(argv[2]) if len(argv) > 2 else 1)
    n_examples = int(argv[3]) if len(argv) > 3 else 2
    viol = collections.defaultdict(list)
    errs = collections.defaultdict(list)
    n = 0
    n_qd1 = 0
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
    print("plans ok", n, "errors", sum(len(x) for x in errs.values()))
    for k, lst in errs.items():
        print("ERR", k, len(lst), json.dumps(lst[0]))
    for k, lst in sorted(viol.items(), key=lambda x: -len(x[1])):
        print(f"{k}: {len(lst)} ({len({json.dumps(P) for _, P in lst})} plans)")
        for m, P in lst[:n_examples]:
            print("   ", m, json.dumps(P))
    if len(argv) > 4:
        for k in argv[4].split(","):
            c = collections.Counter((P["rd"],) for m, P in viol.get(k, []))
            print(k, "by race weekday", sorted(c.items()))
            c = collections.Counter((P["qd"], P["runs"]) for m, P in viol.get(k, []))
            print(k, "by (qd,runs)", sorted(c.items()))
    if len(argv) > 5:
        vj = [(m, P) for m, P in viol.get("volume_jump", []) if P["adjust"] == 0 and P["cap"] is None]
        print("volume_jump adjust=0:", len(vj))
        for m, P in vj[:3]:
            print("  ", m, json.dumps(P))
        lg = [(m, P) for m, P in viol.get("long_gt_50pct", []) if P["runs"] >= 5]
        print("long>50% runs>=5:", len(lg))
        for m, P in lg[:3]:
            print("  ", m, json.dumps(P))
    if len(argv) > 6:
        print("== too_many_runs: race weekday")
        for m, P in viol.get("too_many_runs", []):
            st = today + timedelta(days=P["start_off"])
            rdv = st + timedelta(weeks=P["weeks"], days=P["rd"])
            print("  ", rdv.strftime("%a"), m, P["runs"], P["goal"])
        print("== volume_jump adjust0 by prior/start/ week idx/goal")
        c = collections.Counter()
        for m, P in viol.get("volume_jump", []):
            if P["adjust"] == 0 and P["cap"] is None:
                c[("prior" if P["prior"] else "noprior", "wk" + m.split()[0][1:])] += 1
        print(sorted(c.items()))
        print("== hard_adjacent qd1 weekdays pattern, runs 6")
        seen = set()
        for m, P in viol.get("hard_adjacent", []):
            if P["runs"] == 6 and len(seen) < 3 and (P["goal"], P["weeks"]) not in seen:
                seen.add((P["goal"], P["weeks"]))
                print("  ", m, json.dumps(P))
    if len(argv) > 7:
        vj = [(m, P) for m, P in viol.get("volume_jump", []) if P["adjust"] == 0 and P["cap"] is None]
        print("jump cases", len(vj), "runs", sorted(collections.Counter(P["runs"] for m, P in vj).items()),
              "qd", sorted(collections.Counter(P["qd"] for m, P in vj).items()),
              "start", sorted(collections.Counter(P["start"] for m, P in vj).items()))
        big = [m for m, P in vj if _ratio(m) > 1.3]
        print("jump >30%:", len(big))
        h = viol.get("hard_adjacent", [])
        print("hard_adj plans by runs", sorted(collections.Counter(json.dumps(P) for m, P in h).values())[:3],
              "n plans", len({json.dumps(P) for m, P in h}), "of qd=+1 plans", n_qd1)
    if len(argv) > 8:
        with open(argv[8], "w") as f:
            json.dump({json.dumps(P): m for m, P in viol.get("taper_not_decreasing", [])}, f)


if __name__ == "__main__":
    main(sys.argv)
