"""Golden plans: the 1.x plan generator frozen before the 2.0.0 season / trail work (ticket V2-1.1).

A fixed set of road and maintenance plans is built with `build_plan` on a fixed date. For each case the
reference file keeps a digest of the whole plan (any change fails) and a compact week summary (to locate the
change). Pure module apart from `main`: the test (`tests/plan/test_golden_plans.py`) imports `CASES`,
`build_case`, `digest` and `summary`.

Regenerate after an intended change of the plans (then review the summary diff in git):
    .venv/Scripts/python scripts/plan_check/golden.py
"""

import hashlib
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.plan import tuning  # noqa: E402
from app.plan.generator import build_plan  # noqa: E402

GOLDEN_FILE = ROOT / "tests" / "plan" / "golden" / "plans.json"
TODAY = date(2026, 11, 30)  # a Monday
DIST = {"5k": 5.0, "10k": 10.0, "half": 21.0975, "marathon": 42.195}

# name -> parameters. Race weeks / weekday "rd" from TODAY; "preset": Tuning preset; "replay": built again
# `offset` weeks later on the frozen trajectory (saved plan with past weeks).
CASES: dict[str, dict] = {
    "5k-beginner-3runs": dict(goal="5k", level="beginner", runs=3, weeks=10, rd=5, start=20, vdot=38),
    "5k-advanced-6runs-target": dict(goal="5k", level="advanced", runs=6, weeks=12, rd=6, start=60, vdot=58, tgt=2),
    "10k-beginner-4runs": dict(goal="10k", level="beginner", runs=4, weeks=12, rd=6, start=25, vdot=40),
    "10k-intermediate-5runs-adjust-": dict(goal="10k", level="intermediate", runs=5, weeks=14, rd=6, start=40,
                                           vdot=48, adjust=-2),
    "10k-advanced-6runs-adjust+": dict(goal="10k", level="advanced", runs=6, weeks=10, rd=5, start=65, vdot=60,
                                       adjust=2, tgt=1),
    "half-beginner-3runs": dict(goal="half", level="beginner", runs=3, weeks=16, rd=6, start=20, vdot=37),
    "half-intermediate-4runs-notests": dict(goal="half", level="intermediate", runs=4, weeks=12, rd=6, start=35,
                                            vdot=46, tests=False),
    "half-advanced-6runs-cap": dict(goal="half", level="advanced", runs=6, weeks=14, rd=6, start=70, vdot=57,
                                    cap=75, tgt=2),
    "marathon-beginner-4runs": dict(goal="marathon", level="beginner", runs=4, weeks=20, rd=6, start=30, vdot=40),
    "marathon-intermediate-5runs": dict(goal="marathon", level="intermediate", runs=5, weeks=18, rd=6, start=50,
                                        vdot=48, tgt=1, lr=20, prior=55),
    "marathon-advanced-6runs-target": dict(goal="marathon", level="advanced", runs=6, weeks=16, rd=6, start=70,
                                           vdot=58, tgt=2, lr=26, prior=75),
    "marathon-short-prep": dict(goal="marathon", level="intermediate", runs=5, weeks=8, rd=6, start=55, vdot=50,
                                lr=24),
    "marathon-long-prep-qd+": dict(goal="marathon", level="advanced", runs=5, weeks=30, rd=6, start=45, vdot=52,
                                   qd=1, tgt=3),
    "marathon-cautious-preset": dict(goal="marathon", level="intermediate", runs=5, weeks=18, rd=6, start=50,
                                     vdot=48, preset="cautious"),
    "half-ambitious-preset": dict(goal="half", level="advanced", runs=5, weeks=12, rd=6, start=55, vdot=55,
                                  preset="ambitious"),
    "marathon-replay-4w": dict(goal="marathon", level="advanced", runs=5, weeks=18, rd=6, start=60, vdot=52, tgt=1,
                               lr=24, prior=60, replay=4),
    "half-replay-7w": dict(goal="half", level="intermediate", runs=4, weeks=14, rd=6, start=35, vdot=46,
                           replay=7),
    "maintenance-4runs": dict(goal="10k", level="intermediate", runs=4, start=40, vdot=48, maintenance=8),
    "maintenance-6runs": dict(goal="10k", level="advanced", runs=6, start=70, vdot=58, maintenance=12),
}


def _build(P: dict, today: date, offset: int = 0, trajectory: dict | None = None) -> dict:
    race = None
    if not P.get("maintenance"):
        race = {"event_date": (TODAY + timedelta(weeks=P["weeks"], days=P["rd"])).isoformat(), "name": "x",
                "distance_km": DIST[P["goal"]]}
    tv = None if P.get("tgt") is None else P["vdot"] + P["tgt"]
    kwargs = dict(
        today=today, race=race, goal=P["goal"], level=P["level"], runs_per_week=P["runs"], start_km=P["start"],
        vdot=P["vdot"], target_vdot=tv, prior_km=P.get("prior"), capacity_km=P.get("prior"),
        longest_recent_run_km=P.get("lr"), max_week_km=P.get("cap"), quality_delta=P.get("qd", 0),
        test_races=P.get("tests", True), adjust=P.get("adjust", 0), week_offset=offset, trajectory=trajectory)
    if P.get("maintenance"):
        kwargs["maintenance_weeks"] = P["maintenance"]
    overrides = tuning.PRESETS[P["preset"]]["overrides"] if P.get("preset") else None
    with tuning.using(overrides):
        return build_plan(**kwargs)


def build_case(name: str) -> dict:
    """Plan of the case `name` (for a replay case: the plan rebuilt `replay` weeks later on its frozen trajectory)."""
    P = CASES[name]
    plan = _build(P, TODAY)
    if P.get("replay"):
        n = P["replay"]
        plan = _build(P, TODAY + timedelta(weeks=n), offset=n, trajectory=plan["trajectory"])
    return plan


def _canonical(plan: dict) -> str:
    return json.dumps(plan, sort_keys=True, default=str, ensure_ascii=False)


def digest(plan: dict) -> str:
    return hashlib.sha256(_canonical(plan).encode("utf-8")).hexdigest()


def summary(plan: dict) -> list[str]:
    """One line per week: index, phase, target / planned km, long km, then each session as kind:id:km."""
    lines = []
    for w in plan["weeks"]:
        sessions = [f"{s.get('kind')}:{s.get('id') or s.get('name') or ''}:{s.get('total_km')}"
                    for d in w.get("days") or [] for s in d.get("sessions") or []]
        lines.append(f"{w.get('index')} {w.get('phase')} target={w.get('target_km')} planned={w.get('planned_km')} "
                     f"long={w.get('long_km')} | " + " ".join(sessions))
    return lines


def snapshot() -> dict:
    return {name: {"digest": digest(p), "summary": summary(p)} for name in CASES for p in [build_case(name)]}


def main() -> None:
    GOLDEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN_FILE.write_text(json.dumps(snapshot(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(CASES)} golden plans written into {GOLDEN_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
