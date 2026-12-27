"""MAS test of an activity: value read on its recording, choice of the runner saved (rules: app.fitness.mas_test)."""

from bisect import bisect_right
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import Activity, ActivityFeedback
from app.fitness import cache
from app.fitness.aerobic_fitness import best_window
from app.fitness.mas_test import MAS_RANGE, PROTOCOLS, TEST_TYPES
from app.fitness.streams_cache import get_or_fetch_streams


def longest_in(time_s: list, dist_m: list, seconds: float) -> float | None:
    """Longest distance (m) covered in `seconds`, from any recorded point; None if the recording is shorter."""
    best = None
    for i, start in enumerate(time_s):
        end = start + seconds
        if end > time_s[-1]:
            break
        j = bisect_right(time_s, end) - 1
        reached = dist_m[j]
        if j + 1 < len(time_s) and time_s[j + 1] > time_s[j]:  # part of the next step, up to the exact second
            reached += (dist_m[j + 1] - dist_m[j]) * (end - time_s[j]) / (time_s[j + 1] - time_s[j])
        covered = reached - dist_m[i]
        best = covered if best is None else max(best, covered)
    return best


def fastest_over(time_s: list, dist_m: list, metres: float) -> float | None:
    """Shortest time (s) over `metres`; None if the recording is shorter."""
    found = best_window(time_s, dist_m, None, metres)
    return found[0] if found else None


def measure(key: str, time_s: list | None, dist_m: list | None) -> dict | None:
    """{"distance_m", "seconds", "mas"} read on a recording for this test; None if it has to be entered."""
    test = PROTOCOLS[key]
    if not time_s or not dist_m or len(time_s) != len(dist_m):
        return None
    if test.seconds:
        metres, seconds = longest_in(time_s, dist_m, test.seconds), test.seconds
    elif test.metres:
        metres, seconds = test.metres, fastest_over(time_s, dist_m, test.metres)
    else:
        return None
    if not metres or not seconds:
        return None
    mas = round(metres / seconds * 3.6 / test.share, 1)
    return {"distance_m": round(metres), "seconds": round(seconds), "mas": mas} if MAS_RANGE[0] <= mas <= MAS_RANGE[1] else None


def allowed(a: Activity) -> bool:
    """A run or a treadmill session can be a test."""
    return a.type in TEST_TYPES


def options(db: Session, a: Activity) -> dict:
    """Choices of the activity window: each test with what the recording gives, the test saved, and the MAS estimated
    that day without any test (a result far below: the run was not all-out)."""
    streams = get_or_fetch_streams(a, db) or {}
    row = db.get(ActivityFeedback, a.id)
    return {"estimated_mas": cache.estimated_mas(db, a.start_date_local.date()) if a.start_date_local else None, "test": row.mas_test if row else None, "mas": row.mas_test_kmh if row else None,
            "tests": [{"key": key, "label": test.label, "rule": test.rule,
                       "measured": measure(key, streams.get("time"), streams.get("distance"))}
                      for key, test in PROTOCOLS.items()]}


def save(db: Session, a: Activity, key: str | None, mas: float | None) -> str | None:
    """Tag the activity as a test (`mas` entered, None: read on the recording) or remove the tag (`key` None).
    Returns the reason of a refusal. The level follows: app.fitness.cache watches these columns."""
    if key and mas is None:
        streams = get_or_fetch_streams(a, db) or {}
        found = measure(key, streams.get("time"), streams.get("distance"))
        if not found:
            return "Enter the MAS: this recording does not give it."
        mas = found["mas"]
    row = db.get(ActivityFeedback, a.id)
    if row is None:
        if not key:
            return None
        row = ActivityFeedback(activity_id=a.id, pain=False)
        db.add(row)
    row.mas_test, row.mas_test_kmh, row.updated_at = key, mas if key else None, datetime.now()
    if row.is_empty():
        db.delete(row)
    db.commit()
    return None
