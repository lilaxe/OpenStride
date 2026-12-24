"""Speed of the athlete by bike, for the time of a track drawn in the Map tab.

A ride is read as flat km: 100 m of D+ count for CLIMB_KM (about the energy of 3 km on the flat at 200 W and 85 kg, a
third of it given back downhill) [assumption]. Median over the outdoor rides of the last year of that kind of bike; too
few of them: the one of the road rides, slowed down by FACTORS; none: DEFAULT_KMH.
"""

from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy.orm import Session

from app.db.models import Activity

CLIMB_KM = 2.0
KINDS = {"road": "Ride", "gravel": "GravelRide", "mtb": "MountainBikeRide"}  # sport_type of each bike
FACTORS = {"road": 1.0, "gravel": 0.8, "mtb": 0.6}  # [assumption]
DEFAULT_KMH = 26.0
MIN_RIDES, MIN_KM = 3, 10


def flat_km(distance_km: float, gain_m: float) -> float:
    return distance_km + gain_m / 100 * CLIMB_KM


def ride_speed_kmh(db: Session, bike: str, today: date) -> float:
    since = datetime.combine(today - timedelta(days=365), datetime.min.time())
    rides = db.query(Activity.sport_type, Activity.distance_m, Activity.total_elevation_gain, Activity.moving_time_s).filter(
        Activity.type == "Ride", Activity.start_date_local >= since, Activity.distance_m >= MIN_KM * 1000, Activity.moving_time_s > 0)
    speeds: dict[str, list[float]] = {}
    for kind, metres, gain, seconds in rides:
        speeds.setdefault(kind or "Ride", []).append(flat_km(metres / 1000, gain or 0) / seconds * 3600)
    own = speeds.get(KINDS[bike], [])
    if len(own) >= MIN_RIDES:
        return median(own)
    road = speeds.get(KINDS["road"], [])
    return (median(road) if len(road) >= MIN_RIDES else DEFAULT_KMH) * FACTORS[bike]
