"""Backtest of the race predictions: each past race predicted with what was known the day before.

    .venv/Scripts/python scripts/backtest_predictions.py            # your database, read only on a temporary copy
    .venv/Scripts/python scripts/backtest_predictions.py --data private/demo

Races: runs tagged as a race by the source, races entered by hand (Analysis tab) and steady near-maximal runs over the
whole distance (same rule as "Identified reference races"; those removed there only with --with-removed), within 5 % of 5 km, 10 km, half marathon or marathon. Compared: the
application (app.fitness.race_prediction), the reference race it used before 2.1 ("race"), Riegel (T2 = T1 x (D2 / D1)^1.06) from the best earlier race of the last
26 weeks, and Vickers & Vertosick 2016, model 1 (marathon: Riegel 1.07 and weekly distance). Error: predicted / done - 1,
positive when the prediction is too slow. Nothing is sent anywhere; no run name is printed.
Limits: times use moving time without terrain or heat adjustments. Predictions cut off automatic max HR at the eve
of each race. Profile settings and calibration are today's. Race selection uses today's max HR.
"""

import argparse
import os
import sqlite3
import statistics
import sys
import tempfile
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DISTANCE_TOLERANCE = 0.05
REFERENCE_WEEKS = 26
MILES = 1.609344
METHODS = ("app", "race", "riegel", "vickers")


def riegel(time_s: float, km: float, target_km: float, k: float = 1.06) -> float:
    """Time over `target_km` from a time over `km`."""
    return time_s * (target_km / km) ** k


def vickers_marathon(time_s: float, km: float, weekly_km: float) -> float:
    """Marathon time from one race and the weekly distance (Vickers & Vertosick 2016, model 1, speeds in m/s)."""
    speed = 42195 / riegel(time_s, km, 42.195, 1.07)
    return 42195 / (0.16018617 + 0.83076202 * speed + 0.06423826 * weekly_km / MILES / 10)


def summary(errors: list[float]) -> dict | None:
    """Mean absolute error, bias and share of the races within 3 % and 5 % (all in %)."""
    if not errors:
        return None
    return {"n": len(errors), "mae": round(100 * statistics.mean(abs(e) for e in errors), 1),
            "bias": round(100 * statistics.mean(errors), 1),
            "within_3": round(100 * sum(abs(e) <= 0.03 for e in errors) / len(errors)),
            "within_5": round(100 * sum(abs(e) <= 0.05 for e in errors) / len(errors))}


def past_races(db, with_removed: bool = False) -> list[dict]:
    """Road races over a standard distance, by date: day, distance key, km, time scaled to the exact distance."""
    from app.fitness import aerobic_fitness as af
    from app.fitness import manual_races, race_exclusions
    from app.fitness.race_prediction import DISTANCES
    done = {date.fromisoformat(m["date"]): (m["distance_km"], m["time_s"]) for m in manual_races.get(db)}
    hr_max, removed = af._hr_max(db) or 0, race_exclusions.get(db)
    for a in af._road_runs(db, date(2000, 1, 1), date.today()):
        day, km = a.start_date_local.date(), a.distance_m / 1000
        if day in done or (a.id in removed and not with_removed):  # entered by hand and recorded: the entered time wins
            continue
        whole = tuple(d for d in af.ANCHOR_DISTANCES_KM if abs(km / d - 1) <= DISTANCE_TOLERANCE)
        if a.workout_type == af.WORKOUT_TYPE_RACE or (hr_max and any(af._race_like(e, hr_max) for e in af._efforts(a, db, whole))):
            done[day] = (km, a.moving_time_s)
    out = []
    for day, (km, time_s) in sorted(done.items()):
        match = next(((key, d) for key, _, d in DISTANCES if abs(km / d - 1) <= DISTANCE_TOLERANCE), None)
        if match:
            out.append({"day": day, "key": match[0], "km": match[1], "time_s": time_s / km * match[1]})
    return out


def backtest(db, with_removed: bool = False) -> list[dict]:
    """One row per race: predicted times of each method the day before (None: not available)."""
    from app.fitness import aerobic_fitness as af
    from app.fitness.race_prediction import predict_races
    from app.fitness.vdot import mas_kmh
    races, rows = past_races(db, with_removed), []
    for race in races:
        eve = race["day"] - timedelta(days=1)
        pred = predict_races(db, eve)
        mine = next((r for r in pred.get("races", []) if r["key"] == race["key"]), None)
        old = af.fitness_reference(db, eve).get("vdot")
        before = [r for r in races if eve - timedelta(weeks=REFERENCE_WEEKS) <= r["day"] <= eve]
        # the reference gives the fastest equivalent time
        ref = min(before, key=lambda r: riegel(r["time_s"], r["km"], race["km"]), default=None)
        methods = {"app": mine["mid_s"] if mine else None,
                   "race": race["km"] / mas_kmh(old) / mine["fraction"] * 3600 if old and mine else None,
                   "riegel": riegel(ref["time_s"], ref["km"], race["km"]) if ref else None}
        if race["key"] == "marathon":
            methods["vickers"] = vickers_marathon(ref["time_s"], ref["km"], pred["weekly_km"]) if ref and mine else None
        rows.append({**race, "methods": methods, "in_range": bool(mine) and mine["low_s"] <= race["time_s"] <= mine["high_s"]})
    return rows


def report(rows: list[dict]) -> str:
    """Table of the races, then the errors by method, overall and on the races that every method predicts."""
    def hms(s):
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{int(s % 60):02d}" if s else "-"

    lines = [f"{'Race':<22}{'Done':>9}{'App':>18}{'Ref. race':>18}{'Riegel':>18}{'Vickers':>18}"]
    for r in rows:
        cells = [f"{hms(t)} {100 * (t / r['time_s'] - 1):+.1f}%" if (t := r["methods"].get(m)) else "-" for m in METHODS]
        lines.append(f"{r['day'].isoformat()} {r['key']:<11}{hms(r['time_s']):>9}" + "".join(f"{c:>18}" for c in cells))
    common = [r for r in rows if all(r["methods"][m] for m in METHODS[:3])]
    for title, group, methods in (("All races", rows, METHODS), ("Races predicted by all three", common, METHODS[:3])):
        lines.append(f"\n{title}")
        for m in methods:
            s = summary([r["methods"][m] / r["time_s"] - 1 for r in group if r["methods"].get(m)])
            if s:
                lines.append(f"  {m:<8} {s['n']} races, mean error {s['mae']} %, bias {s['bias']:+} %, "
                             f"within 3 %: {s['within_3']} %, within 5 %: {s['within_5']} %")
    predicted = [r for r in rows if r["methods"]["app"]]
    if predicted:
        lines.append(f"\nInside the range shown by the application: {sum(r['in_range'] for r in predicted)} of {len(predicted)}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=ROOT / "private" / "data", help="folder of trainingapp.db")
    parser.add_argument("--with-removed", action="store_true", help="also the races removed in the Analysis tab")
    args = parser.parse_args()
    source = args.data / "trainingapp.db"
    if not source.exists():
        raise SystemExit(f"No database: {source}")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        # the application caches streams: it works on a copy, the original is opened read only
        with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(Path(tmp) / "trainingapp.db")) as dst:
            src.backup(dst)
        os.environ["OPENSTRIDE_DATA_DIR"] = tmp
        from app.db.database import SessionLocal, engine
        with SessionLocal() as db:
            rows = backtest(db, args.with_removed)
        engine.dispose()
    print(report(rows) if rows else "No road race over 5 km, 10 km, half marathon or marathon.")


if __name__ == "__main__":
    main()
