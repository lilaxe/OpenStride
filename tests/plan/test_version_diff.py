"""Detailed comparison of two plan versions: each changed week carries its days with the workouts before / after,
so a change hidden behind an identical workout name (an easy run lengthened, another library variant) can be read."""

from datetime import date

from app.plan.versions import plan_diff

TODAY = date(2026, 12, 14)  # Monday


def run(kind, name, km, wid="w"):
    return {"kind": kind, "name": name, "id": wid, "total_km": km, "total_text": f"{km} km"}


def payload(friday_km, past_km=10):
    days = [{"date": f"2026-12-{d:02d}", "sessions": []} for d in range(14, 21)]
    days[1]["sessions"] = [run("Q", "5 × 6 min at sub-threshold", 13.3)]
    days[4]["sessions"] = [run("E", "Easy run", friday_km)]
    past = [{"date": f"2026-12-{d:02d}", "sessions": [run("E", "Easy run", past_km)] if d == 9 else []} for d in range(7, 14)]
    return {"plan": {"weeks": [
        {"index": 1, "monday": "2026-12-07", "planned_km": past_km, "phase": "base", "days": past},
        {"index": 2, "monday": "2026-12-14", "planned_km": 13.3 + friday_km, "phase": "base", "days": days},
    ]}}


def test_changed_week_lists_its_days_before_and_after():
    """An easy run lengthened from 9.5 to 12 km: the week lists its 7 days, Friday marked as changed with both
    workouts, the other days unchanged; past weeks are not compared."""
    diff = plan_diff(payload(9.5, past_km=10), payload(12.0, past_km=14), TODAY)
    assert [w["index"] for w in diff["weeks"]] == [2]
    days = diff["weeks"][0]["days"]
    assert len(days) == 7
    friday = next(d for d in days if d["date"] == "2026-12-18")
    assert friday["changed"] and friday["before"][0]["km"] == 9.5 and friday["after"][0]["km"] == 12.0
    assert [d["date"] for d in days if d["changed"]] == ["2026-12-18"]


def test_peak_is_that_of_the_coming_weeks():
    """Week of 60 km already run, then weeks lowered: the peak announced is that of the weeks to come, not 60 km."""
    diff = plan_diff(payload(20.0, past_km=60), payload(12.0, past_km=60), TODAY)
    assert diff["peak_km"] == {"before": 33.3, "after": 25.3}


def test_identical_weeks_have_no_detail():
    """Same plan on both sides: no week, nothing to detail."""
    assert plan_diff(payload(9.5), payload(9.5), TODAY)["weeks"] == []
