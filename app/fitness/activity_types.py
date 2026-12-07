"""Common activity vocabulary, whatever the source.

Activities are stored with Strava types (Garmin is translated at import, see
app.garmin.mapping): all computations filter on these sets, defined only once here.
"""

# Activity `type` per sport. Trail running is a "Run" `type` with `sport_type` "TrailRun"
# (Strava convention); "TrailRun" remains listed for possible older data.
RUN_TYPES = {"Run", "TrailRun"}
RIDE_TYPES = {"Ride", "VirtualRide", "EBikeRide"}
# Walking counted with hiking: depending on the watch (and Strava), the same outing on foot is
# recorded as "hike" or "walk" (Garmin walking / casual_walking / speed_walking -> Walk).
HIKE_TYPES = {"Hike", "Walk"}
SWIM_TYPES = {"Swim"}

# Sport key of the interface filters ("run", "ride", "hike") -> activity types.
SPORT_TYPES = {"run": RUN_TYPES, "ride": RIDE_TYPES, "hike": HIKE_TYPES}

# Overview tab filters: the sports above, swimming, and "other" = everything else
# (strength, weights, yoga, pilates, HIIT, racket sports...: no notion of km).
OVERVIEW_SPORT_TYPES = {**SPORT_TYPES, "swim": SWIM_TYPES}
KNOWN_TYPES = RUN_TYPES | RIDE_TYPES | HIKE_TYPES | SWIM_TYPES


def overview_sport_of(activity_type: str | None) -> str:
    """Overview sport key: "run", "ride", "hike", "swim" or "other"."""
    return next((sport for sport, types in OVERVIEW_SPORT_TYPES.items() if activity_type in types), "other")


def matches_overview_sport(activity_type: str | None, sport: str) -> bool:
    """Activity kept by the Overview `sport` filter ("all" or unknown = all)."""
    if sport == "other" or sport in OVERVIEW_SPORT_TYPES:
        return overview_sport_of(activity_type) == sport
    return True

# `workout_type` (Strava convention, running): 1 = official race,
# 3 = structured training workout (intervals: average pace not representative).
WORKOUT_TYPE_RACE = 1
WORKOUT_TYPE_INTERVALS = 3


def sport_of(activity_type: str | None) -> str | None:
    """Sport key ("run", "ride", "hike") of an activity type, None for other sports."""
    return next((sport for sport, types in SPORT_TYPES.items() if activity_type in types), None)


def is_trail(activity) -> bool:
    return activity.sport_type == "TrailRun" or activity.type == "TrailRun"
