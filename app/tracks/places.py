"""Search of a place by its name (Photon, a free service of Komoot over OpenStreetMap) or by its coordinates."""

import re
import time

import requests

from app.maps.tiles import USER_AGENT

URL = "https://photon.komoot.io/api/"
LIMIT = 6
# the nearest places first, without hiding a town behind the hamlets around ("chamon" from Paris: Chamonix)
BIAS = {"location_bias_scale": 0.6, "zoom": 8}
TOO_MANY, RETRY_S = (429, 503), 1.0  # requests too close to each other
MAX_NAME = 80  # some places of OpenStreetMap have a sentence for a name
# "45.9237, 6.8694", "45.9237 6.8694", "N 45.9237 E 6.8694" (the form of the passport of a track)
NUMBER = r"(-?\d{1,3}(?:[.,]\d+)?)"
COORDINATES = re.compile(rf"^\s*([NS]?)\s*{NUMBER}\s*°?\s*([NS]?)\s*[,; ]\s*([EWO]?)\s*{NUMBER}\s*°?\s*([EWO]?)\s*$", re.I)

_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


class SearchError(Exception):
    """The service does not answer; the message is for the athlete."""


def coordinates(text: str) -> tuple[float, float] | None:
    """(latitude, longitude) of a text that gives them in degrees, None otherwise."""
    hit = COORDINATES.match(text)
    if not hit:
        return None
    lat, lng = (float(v.replace(",", ".")) for v in (hit[2], hit[5]))
    if (hit[1] or hit[3]).upper() == "S":
        lat = -abs(lat)
    if (hit[4] or hit[6]).upper() in ("W", "O"):
        lng = -abs(lng)
    return (lat, lng) if abs(lat) <= 90 and abs(lng) <= 180 else None


# kinds of OpenStreetMap that mean little to a walker
KINDS = {"yes": "", "trunk": "road", "primary": "road", "secondary": "road", "tertiary": "road", "unclassified": "road",
         "residential": "street", "local authority": "area", "administrative": "area"}


def _detail(p: dict) -> str:
    """Kind and place of a result: "peak · Chamonix-Mont-Blanc, Haute-Savoie, France"."""
    where = []
    for key in ("street", "city", "county", "state", "country"):
        value = p.get(key)
        if value and value != p.get("name") and value not in where:
            where.append(value)
    kind = str(p.get("osm_value") or "").replace("_", " ")
    return " · ".join(x for x in (KINDS.get(kind, kind), ", ".join(where[-3:])) if x)


def search(text: str, near: tuple[float, float] | None = None) -> list[dict]:
    """Places named `text`, those around `near` first: [{"name", "detail", "lat", "lng"}]. Coordinates are read without
    any request. SearchError when the service does not answer."""
    at = coordinates(text)
    if at:
        return [{"name": f"{at[0]:.5f}, {at[1]:.5f}", "detail": "coordinates", "lat": at[0], "lng": at[1]}]
    params = {"q": text, "limit": LIMIT}
    if near:  # about 1 km: enough to put the nearest places first
        params |= {"lat": round(near[0], 2), "lon": round(near[1], 2), **BIAS}
    try:
        answer = _session.get(URL, params=params, timeout=(4, 8))
        if answer.status_code in TOO_MANY:
            time.sleep(RETRY_S)
            answer = _session.get(URL, params=params, timeout=(4, 8))
        answer.raise_for_status()
        features = answer.json()["features"]
    except (requests.RequestException, ValueError, KeyError) as e:
        raise SearchError("place search not reachable") from e
    out = []
    for f in features:
        p, (lng, lat) = f.get("properties") or {}, f["geometry"]["coordinates"][:2]
        name = p.get("name") or " ".join(x for x in (p.get("housenumber"), p.get("street")) if x)
        found = {"name": name[:MAX_NAME].strip(), "detail": _detail(p), "lat": round(lat, 6), "lng": round(lng, 6)}
        if name and not any((o["name"], o["detail"]) == (found["name"], found["detail"]) for o in out):
            out.append(found)
    return out
