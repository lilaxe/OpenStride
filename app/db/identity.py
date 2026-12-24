"""Conservative identity checks shared by sync and file uploads."""
import json
from datetime import timedelta

from app.db.models import AppSetting

WINDOW = timedelta(seconds=120)
EXCLUDED_EFFORTS = "excluded_efforts"  # setting: ids of the runs removed by hand from the races (app.fitness.race_exclusions)


def move_exclusion(db, old_id: int, new_id: int) -> None:
    """A run removed by hand from the detected races stays removed under its new id (no commit)."""
    row = db.get(AppSetting, EXCLUDED_EFFORTS)
    ids = set(json.loads(row.value)) if row else set()
    if old_id in ids:
        row.value = json.dumps(sorted((ids - {old_id}) | {new_id}))


def compatible(a, b) -> bool:
    """Compare two candidate activities within WINDOW. Require closely aligned starts for sparse records."""
    family = {"TrailRun": "Run", "VirtualRide": "Ride", "EBikeRide": "Ride"}
    if not a.type or family.get(a.type, a.type) != family.get(b.type, b.type):
        return False
    comparable = False
    for field in ("distance_m", "elapsed_time_s", "moving_time_s"):
        x, y = getattr(a, field), getattr(b, field)
        if x and y:
            if abs(x - y) > max(x, y) * 0.15:
                return False
            comparable = True
    return comparable or abs(a.start_date - b.start_date) <= timedelta(seconds=30)
