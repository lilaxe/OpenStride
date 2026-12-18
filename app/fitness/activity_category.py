"""Category of an activity chosen by the athlete: run, trail, hike or other (indoor treadmill, stairs...).

The choice rewrites the activity's type in the Strava vocabulary (app.fitness.activity_types), so every
computation follows it; the type given by the source is kept in `type_original` ("type|sport_type") to return
to it ("auto"), and a later sync keeps the choice (`keep_category`). Rides and swims are not re-categorised.
"""

from sqlalchemy.orm import Session

from app.db.models import Activity
from app.fitness.activity_types import HIKE_TYPES, RUN_TYPES, is_trail

# category -> (type, sport_type); "other": a session without a running / hiking type (sport_type kept apart)
CATEGORY_TYPES = {"run": ("Run", "Run"), "trail": ("Run", "TrailRun"), "hike": ("Hike", "Hike"),
                  "other": ("Workout", "Other")}
OTHER_TYPES = {"Workout"}  # generic session: the category "other"


def category_of(a: Activity) -> str | None:
    """"run", "trail", "hike", "other" or None (ride, swim and the sports that are not re-categorised)."""
    if a.type in RUN_TYPES:
        return "trail" if is_trail(a) else "run"
    if a.type in HIKE_TYPES:
        return "hike"
    if a.type in OTHER_TYPES:
        return "other"
    return None


def _apply(a: Activity, category: str) -> None:
    type_, sport_type = CATEGORY_TYPES[category]
    if category == "other" and a.sport_type and a.sport_type not in ("Run", "TrailRun", "Hike", "Walk"):
        sport_type = a.sport_type  # keep the source's detail ("Treadmill", "indoor_cardio"...)
    a.type, a.sport_type = type_, sport_type


def set_category(a: Activity, category: str | None) -> None:
    """Category chosen for `a` (None: back to the type of the source)."""
    if category is None:
        if a.category_override and a.type_original:
            a.type, a.sport_type = (a.type_original.split("|", 1) + [None])[:2]
        a.category_override = None
        return
    if not a.category_override:
        a.type_original = f"{a.type}|{a.sport_type or ''}"
    a.category_override = category
    _apply(a, category)


def keep_category(db: Session, new: Activity) -> Activity:
    """Activity read again from its source (`new`, not yet merged): the category chosen earlier is kept, the
    source's type becomes the one to return to."""
    old = db.get(Activity, new.id)
    if old is not None and old.category_override:
        new.type_original = f"{new.type}|{new.sport_type or ''}"
        new.category_override = old.category_override
        _apply(new, old.category_override)
    return new
