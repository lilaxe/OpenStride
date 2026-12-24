"""Monte Carlo check of the plan-update margins (budget margin, stored workouts kept, easy-run
absorption, quality pace shift).

Part 1, stability: for random plans (invariants.random_params), a plan is built, then rebuilt on its frozen
trajectory with slightly perturbed inputs (level ± VDOT_NOISE, longest recent run ± LR_NOISE_KM), as a plan
update does after a few runs. Measured per configuration of the margins (none -> all): share of quality
workouts changed, weekly km changes, weeks losing 2 km or more.
Part 2, safety: the crosscheck invariants on the rebuilt plans, quality share of the weeks, easy runs within
their weekly cap, week volume against the trajectory.
Part 3, responsiveness: a quality pace shift of ±0.5 VDOT must still change the workouts (re-pick, paces).
Part 4, quality shift classifier: closed loop over simulated athletes (true rep-pace gap, noise on the reps,
completion and RPE), share of steps up / down per update and drift after 12 weeks.

    .venv/Scripts/python scripts/plan_check/update_mc.py [--plans 120] [--seed 11]
"""

import argparse
import json
import random
import statistics
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from invariants import TODAY, build, check, random_params  # noqa: E402

from app.plan import easy_runs as er  # noqa: E402
from app.plan import quality_shift as qs  # noqa: E402
from app.plan import sessions as ss  # noqa: E402
from app.plan import tuning  # noqa: E402
from app.plan.generator import build_plan  # noqa: E402
from app.plan.trajectory import MIN_EASY_KM  # noqa: E402
from app.workouts.intensities import estimation_pace_s  # noqa: E402

MARGIN_KM = ss.BUDGET_TOLERANCE_KM  # as shipped (the configurations below patch the module value)
VDOT_NOISE = 0.4  # level re-estimated from the last runs
LR_NOISE_KM = 1.5  # longest recent run
STRUCTURAL = ("bad_km", "pace_insane", "too_many_runs", "session_after_race", "no_race_on_date", "long_too_long",
              "taper_above_peak", "volume_jump", "planned_vs_sessions", "long_gt_50pct")
CONFIGS = {  # name: (budget margin km, absorption km, stored workouts kept)
    "none": (0.0, 0.0, False),
    "margin": (ss.BUDGET_TOLERANCE_KM, 0.0, False),
    "margin+absorb": (ss.BUDGET_TOLERANCE_KM, er.ABSORB_MAX_KM, False),
    "all": (ss.BUDGET_TOLERANCE_KM, er.ABSORB_MAX_KM, True),
}


@contextmanager
def margins(tol: float, absorb: float):
    old = ss.BUDGET_TOLERANCE_KM, er.ABSORB_MAX_KM
    ss.BUDGET_TOLERANCE_KM, er.ABSORB_MAX_KM = tol, absorb
    try:
        yield
    finally:
        ss.BUDGET_TOLERANCE_KM, er.ABSORB_MAX_KM = old


def rebuild(P, plan, race, *, vdot_shift=0.0, lr_shift=0.0, keep=True, quality_shift=0.0):
    """The plan rebuilt on its frozen trajectory with perturbed inputs (same day, as an update)."""
    tv = None if P["tgt"] is None else P["vdot"] + P["tgt"]
    lr = None if P["lr"] is None else max(P["lr"] + lr_shift, 3.0)
    previous = None
    if keep:
        previous = {d["date"]: {"ids": [s["id"] for s in d["sessions"] if s["kind"] == "Q"], "q_vdot": w["quality_vdot"]}
                    for w in plan["weeks"] if w.get("quality_vdot") is not None
                    for d in w["days"] if any(s["kind"] == "Q" for s in d["sessions"])}
    from datetime import timedelta
    st = TODAY + timedelta(days=P["start_off"])
    return build_plan(
        today=st, race=race, goal=P["goal"], level=P["level"], runs_per_week=P["runs"], start_km=P["start"],
        vdot=P["vdot"] + vdot_shift, target_vdot=tv, quality_start_vdot=P["vdot"] + vdot_shift,
        prior_km=P["prior"], capacity_km=P["prior"], longest_recent_run_km=lr, max_week_km=P["cap"],
        quality_delta=P["qd"], test_races=P["tests"], adjust=P["adjust"], trajectory=plan.get("trajectory"),
        previous_quality=previous, quality_shift=quality_shift)


def q_by_day(plan):
    return {d["date"]: tuple(s["id"] for s in d["sessions"] if s["kind"] == "Q")
            for w in plan["weeks"] for d in w["days"] if any(s["kind"] == "Q" for s in d["sessions"])}


def compare(a, b):
    """(quality workouts, changed ones, weekly km deltas)."""
    qa, qb = q_by_day(a), q_by_day(b)
    changed = sum(1 for d, ids in qa.items() if qb.get(d) != ids)
    deltas = [wb["planned_km"] - wa["planned_km"] for wa, wb in zip(a["weeks"], b["weeks"])]
    return len(qa), changed, deltas


def safety(P, plan, race):
    """Violations: crosscheck structural + quality share + easy runs over cap + week over trajectory."""
    out = Counter(kind for kind, _ in check(P, plan, race) if kind in STRUCTURAL)
    vols = (plan.get("trajectory") or {}).get("volumes") or []
    qmax = tuning.get("quality_max_share")
    for i, w in enumerate(plan["weeks"]):
        target = w.get("target_km") or 0
        sessions = [s for d in w["days"] for s in d["sessions"]]
        q_km = sum(s["total_km"] for s in sessions if s["kind"] == "Q")
        long_km = max((s["total_km"] for s in sessions if s["kind"] in ("L", "T")), default=None)
        if target >= 25 and q_km > qmax * target + 2 * MARGIN_KM + 0.5:
            out["quality_over_budget"] += 1
        hard_cap = min(tuning.get("easy_max_km"), tuning.get("easy_max_long_ratio") * long_km) if long_km else tuning.get("easy_max_km")
        if any(s["kind"] == "E" and s["total_km"] > max(hard_cap, MIN_EASY_KM) + 0.51
               for s in sessions):
            out["easy_over_hard_cap"] += 1
        if i < len(vols) and vols[i] and w["planned_km"] > vols[i] * 1.03 + 1.5 and not w.get("race_week"):
            out["week_over_trajectory"] += 1
            WEEK_OVER.append((w["index"], vols[i], w["planned_km"], w.get("target_km")))
    return out


WEEK_OVER = []
BIG_DROPS = []
OVER_KEYS = {name: set() for name in CONFIGS}


def over_weeks(plan):
    vols = (plan.get("trajectory") or {}).get("volumes") or []
    return [(w["index"], vols[i], w["planned_km"]) for i, w in enumerate(plan["weeks"])
            if i < len(vols) and vols[i] and w["planned_km"] > vols[i] * 1.03 + 1.5 and not w.get("race_week")]


def absorption_diff(a, b):
    """Easy runs of `b` (absorption on) against `a` (off), same inputs: (max extra km, recovery runs grown)."""
    worst, recovery = 0.0, 0
    for wa, wb in zip(a["weeks"], b["weeks"]):
        for da, db in zip(wa["days"], wb["days"]):
            ea = [s for s in da["sessions"] if s["kind"] == "E"]
            eb = [s for s in db["sessions"] if s["kind"] == "E"]
            if len(ea) == 1 and len(eb) == 1:
                extra = eb[0]["total_km"] - ea[0]["total_km"]
                worst = max(worst, extra)
                recovery += eb[0].get("role") == "recovery" and extra > 0.01
    return worst, recovery


def part_stability(n, seed):
    rng = random.Random(seed)
    cases = []
    while len(cases) < n:
        P = random_params(rng)
        if P["start_off"]:
            P["start_off"] = 0
        cases.append((P, rng.uniform(-VDOT_NOISE, VDOT_NOISE), rng.uniform(-LR_NOISE_KM, LR_NOISE_KM)))
    results = {}
    worst, recovery = 0.0, 0
    for P, _, _ in cases:  # absorption alone: same inputs, on / off
        with margins(ss.BUDGET_TOLERANCE_KM, 0.0):
            off, _ = build(P)
        with margins(ss.BUDGET_TOLERANCE_KM, er.ABSORB_MAX_KM):
            on, _ = build(P)
        w, r = absorption_diff(off, on)
        worst, recovery = max(worst, w), recovery + r
    results["_absorption"] = {"max extra km per easy run": worst, "recovery runs grown": recovery}
    for name, (tol, absorb, keep) in CONFIGS.items():
        WEEK_OVER.clear()
        n_q = n_changed = 0
        deltas, drops, plans_changed, violations, errors = [], 0, 0, Counter(), 0
        with margins(tol, absorb):
            for P, dv, dl in cases:
                try:
                    a, race = build(P)
                    b = rebuild(P, a, race, vdot_shift=dv, lr_shift=dl, keep=keep)
                except Exception as exc:  # noqa: BLE001 - counted and reported
                    errors += 1
                    print("  error", type(exc).__name__, exc, P)
                    continue
                q, ch, dk = compare(a, b)
                if dk and min(dk) <= -6:
                    BIG_DROPS.append((name, min(dk), dk.index(min(dk)) + 1, P, round(dv, 2), round(dl, 2)))
                OVER_KEYS[name] |= {(json.dumps(P, sort_keys=True), x[0]) for x in over_weeks(b)}
                n_q, n_changed = n_q + q, n_changed + ch
                deltas += dk
                drops += sum(1 for x in dk if x <= -2)
                plans_changed += any(abs(x) >= 1 for x in dk) or ch > 0
                violations += safety(P, b, race)
                violations += Counter({f"creation:{k}": v for k, v in safety(P, a, race).items()})
        absd = [abs(x) for x in deltas]
        results[name] = {
            "quality changed %": 100 * n_changed / max(n_q, 1),
            "plans changed %": 100 * plans_changed / n,
            "mean |dkm|": statistics.mean(absd), "p95 |dkm|": sorted(absd)[int(0.95 * len(absd))],
            "max drop km": -min(deltas), "weeks -2 km %": 100 * drops / len(deltas),
            "violations": dict(violations), "errors": errors, "week_over": list(WEEK_OVER[:6]),
        }
    return results


def part_responsiveness(n, seed):
    rng = random.Random(seed + 1)
    out = {}
    for shift in (0.5, -0.5):
        n_q = changed = faster = slower = 0
        for _ in range(n):
            P = random_params(rng)
            P["start_off"] = 0
            a, race = build(P)
            b = rebuild(P, a, race, quality_shift=shift)
            q, ch, _ = compare(a, b)
            n_q, changed = n_q + q, changed + ch
            for wa, wb in zip(a["weeks"], b["weeks"]):
                if wa.get("quality_vdot") is None or wb.get("quality_vdot") is None:
                    continue
                if wb["quality_vdot"] > wa["quality_vdot"]:
                    faster += 1
                elif wb["quality_vdot"] < wa["quality_vdot"]:
                    slower += 1
        out[shift] = {"quality re-picked %": 100 * changed / max(n_q, 1), "weeks faster": faster, "weeks slower": slower}
    return out


def part_classifier(seed, athletes=4000, weeks=12, per_week=2):
    """Closed loop: the athlete's reps are `true_gap` s/km off the plan's paces at shift 0; each 0.5 VDOT of
    shift makes the planned paces ~`s_per_step` s/km faster. Noise: rep gap N(0, 4), RPE N(0, 1), 30 % unrated."""
    rng = random.Random(seed + 2)
    s_per_step = (estimation_pace_s(55, "threshold") - estimation_pace_s(55.5, "threshold"))
    out = {}
    for true_gap in (-8, -5, -3, 0, 3, 5, 8):
        ups = downs = updates = 0
        finals = []
        for _ in range(athletes):
            state = None
            days = []  # the plan's days so far: workouts not counted yet stay for the next update
            for week in range(weeks):
                for k in range(per_week):
                    gap = true_gap + state_vdot(state) / qs.STEP * s_per_step + rng.gauss(0, 4)
                    completion = min(1.0, max(0.3, 1 - max(gap, 0) / 40 + rng.gauss(0, 0.05)))
                    rpe = None if rng.random() < 0.3 else min(10, max(1, round(7 + gap / 4 + rng.gauss(0, 1))))
                    rid = week * 10 + k
                    t = {"status": "done", "run_id": rid, "pace_delta_s": round(gap),
                         "at_pace": {"planned_km": 6.0, "done_km": 6.0 * completion}}
                    days.append({"date": f"2027-{1 + week // 4:02d}-{1 + (week % 4) * 7 + k:02d}",
                                 "sessions": [{"kind": "Q", "tracking": t}], "done": [{"id": rid, "rpe": rpe, "pain": False}]})
                state, step = qs.update(state, {"weeks": [{"days": list(days)}]}, TODAY)
                updates += 1
                if step:
                    ups += step["step"] > 0
                    downs += step["step"] < 0
            finals.append(state_vdot(state))
        out[true_gap] = {"up %/update": 100 * ups / updates, "down %/update": 100 * downs / updates,
                         "final shift mean": statistics.mean(finals),
                         "residual gap s/km": true_gap + statistics.mean(finals) / qs.STEP * s_per_step}
    return out, s_per_step


def state_vdot(state):
    return (state or {}).get("vdot", 0.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plans", type=int, default=120)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()

    print(f"== Part 1-2: stability and safety, {args.plans} plans, level ±{VDOT_NOISE} VDOT, longest run ±{LR_NOISE_KM} km")
    for name, r in part_stability(args.plans, args.seed).items():
        if name.startswith("_"):
            print(f"absorption alone (same inputs, on vs off): {r}")
            continue
        print(f"{name:14s} quality changed {r['quality changed %']:5.1f} % | plans changed {r['plans changed %']:5.1f} % | "
              f"mean |dkm| {r['mean |dkm|']:.2f} | p95 {r['p95 |dkm|']:.1f} | max drop {r['max drop km']:.1f} | "
              f"weeks -2 km {r['weeks -2 km %']:.1f} % | errors {r['errors']}")
        print(f"{'':14s} violations {r['violations'] or 'none'}")
        print(f"{'':14s} week over trajectory (index, trajectory, planned, target): {r['week_over']}")
    extra = OVER_KEYS["all"] - OVER_KEYS["none"]
    print(f"weeks over trajectory with all margins, not without: {len(extra)}")
    for key, idx in sorted(extra)[:8]:
        print("   ", idx, key)
    print(f"drops of 6 km or more: {len(BIG_DROPS)}")
    for d in BIG_DROPS[:8]:
        print("   ", d)
    print(f"\n== Part 3: responsiveness, {args.plans // 2} plans")
    for shift, r in part_responsiveness(args.plans // 2, args.seed).items():
        print(f"shift {shift:+.1f}: {r}")
    res, s = part_classifier(args.seed)
    print(f"\n== Part 4: quality shift classifier (1 step ≈ {s:.1f} s/km at threshold), 4000 athletes x 12 weeks x 2 workouts")
    for gap, r in res.items():
        print(f"true gap {gap:+d} s/km: up {r['up %/update']:5.1f} %/update | down {r['down %/update']:5.1f} %/update | "
              f"final shift {r['final shift mean']:+.2f} VDOT | residual gap {r['residual gap s/km']:+.1f} s/km")


if __name__ == "__main__":
    main()
