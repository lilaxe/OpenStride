"""Maintenance plan: what is missing in the last weeks, to steer the cycle.

Reads the zone distribution and the days since the last threshold / speed workout
(app.fitness.coach_analysis.intensity_needs, same numbers as the Analysis tab):
- insufficient easy volume (less than 70 % of the time in Z1-Z2) or too much grey zone (Z3 above
  20 %), Seiler's polarised guidelines: a single quality workout per week over the cycle,
  the other runs as easy runs;
- threshold or speed not trained for more than 10 days: the cycle starts with this type of
  workout (the older of the two if both are missing);
- otherwise the usual alternation (threshold then speed).
Without heart rate zones nor any run with HR: usual alternation.
"""

NEEDS_WEEKS = 4  # weeks analysed (the period of a maintenance cycle)
QUALITY_KINDS = ("threshold", "interval")
EASY_SHORT_VERDICTS = ("not_enough_easy", "grey_zone_excess")


def maintenance_focus(needs: dict) -> dict:
    """Maintenance cycle instructions from `intensity_needs`: `single_quality` (a single
    quality per week), `first` (quality type of the 1st week: threshold / interval /
    None) and the numbers that justify them."""
    if not needs.get("available"):
        return {"available": False, "reason": needs.get("reason"), "single_quality": False,
                "first": None, "missing": []}
    dist = needs["distribution"]
    gaps = {g["kind"]: g for g in needs.get("gaps", [])}
    easy_short = dist["verdict"] in EASY_SHORT_VERDICTS
    late = [k for k in QUALITY_KINDS if k in gaps and gaps[k]["severity"] != "green"]

    def days(kind: str) -> float:
        d = gaps[kind]["days_since"]
        return float("inf") if d is None else d

    first = max(late, key=days) if late else None  # tie: threshold first
    return {
        "available": True,
        "weeks": NEEDS_WEEKS,
        "verdict": dist["verdict"],
        "easy_pct": dist["easy_pct"],
        "moderate_pct": dist["moderate_pct"],
        "hard_pct": dist["hard_pct"],
        "threshold_days": gaps.get("threshold", {}).get("days_since"),
        "interval_days": gaps.get("interval", {}).get("days_since"),
        "single_quality": easy_short,
        "first": first,
        "missing": (["easy"] if easy_short else []) + late,
    }
