"""One-off: snap the demo routes to real Paris streets / paths (OpenStreetMap foot routing).

Waypoints (lat, lon) -> scripts/demo_routes.json, read by make_demo_db.py (no network needed
there). Only public landmarks are sent; no personal data. Re-run to change the routes.
`--trail`: the mountain race of the demo (loop around Mont Blanc, UTMB checkpoints) ->
scripts/demo_trail.json (3D map screenshot).

    python scripts/fetch_demo_routes.py
    python scripts/fetch_demo_routes.py --trail
"""

import json
import time
from pathlib import Path

import requests

URL = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/{}?overview=full&geometries=geojson"
OUT = Path(__file__).with_name("demo_routes.json")
TRAIL_OUT = Path(__file__).with_name("demo_trail.json")

# Loop around Mont Blanc through the public checkpoints of the UTMB (Chamonix, anticlockwise). Mountain
# paths are routed by BRouter ("hiking-mountain"): the OSRM foot profile leaves out alpine trails.
TRAIL_URL = "https://brouter.de/brouter?lonlats={}&profile=hiking-mountain&alternativeidx=0&format=geojson"
TRAIL_ROUTE = ("Ultra-Trail du Mont-Blanc", [
    (45.9237, 6.8694), (45.8906, 6.7989), (45.8768, 6.7598), (45.8925, 6.7130), (45.8213, 6.7276),
    (45.7967, 6.7300), (45.7154, 6.7251), (45.6969, 6.7325), (45.7512, 6.8063), (45.7735, 6.8497),
    (45.7915, 6.9720), (45.8085, 6.9805), (45.8640, 7.0410), (45.8890, 7.0520), (45.9140, 7.0790),
    (45.9330, 7.0960), (46.0270, 7.1170), (46.0560, 6.9930), (46.0330, 6.9330), (45.9800, 6.9230), (45.9690, 6.9020), (45.9600, 6.8880),
    (45.9237, 6.8694)])

# (name, closed loop?, waypoints lat/lon)
PARIS_ROUTES = [
    ("Seine quays", True, [(48.8641, 2.3012), (48.8640, 2.3190), (48.8590, 2.3330), (48.8580, 2.3440),
                           (48.8565, 2.3560), (48.8510, 2.3640), (48.8470, 2.3650), (48.8500, 2.3520),
                           (48.8560, 2.3400), (48.8590, 2.3220), (48.8612, 2.3100), (48.8625, 2.3010)]),
    ("Bois de Vincennes", True, [(48.8395, 2.4090), (48.8395, 2.4300), (48.8330, 2.4450), (48.8230, 2.4400),
                                 (48.8200, 2.4220), (48.8250, 2.4100), (48.8340, 2.4040)]),
    ("Canal Saint-Martin and La Villette", True, [(48.8676, 2.3636), (48.8760, 2.3665), (48.8818, 2.3727),
                                                  (48.8880, 2.3730), (48.8892, 2.3880), (48.8800, 2.3830),
                                                  (48.8760, 2.3760), (48.8700, 2.3700)]),
    ("Luxembourg, Montsouris, Italie", True, [(48.8480, 2.3320), (48.8440, 2.3375), (48.8330, 2.3390),
                                              (48.8225, 2.3380), (48.8185, 2.3410), (48.8190, 2.3520),
                                              (48.8300, 2.3560), (48.8390, 2.3510), (48.8460, 2.3450)]),
    ("Bois de Boulogne", True, [(48.8700, 2.2480), (48.8760, 2.2600), (48.8740, 2.2720), (48.8660, 2.2650),
                                (48.8590, 2.2520), (48.8610, 2.2440)]),
    ("Buttes-Chaumont, Pere Lachaise", True, [(48.8830, 2.3800), (48.8815, 2.3860), (48.8700, 2.3920),
                                              (48.8620, 2.3980), (48.8590, 2.3900), (48.8690, 2.3800)]),
    ("Coulee verte to Vincennes", False, [(48.8532, 2.3724), (48.8490, 2.3800), (48.8440, 2.3910),
                                          (48.8395, 2.4010), (48.8360, 2.4090), (48.8395, 2.4150)]),
    ("Champs-Elysees, Tuileries, Trocadero", True, [(48.8738, 2.2950), (48.8698, 2.3080), (48.8650, 2.3200),
                                                    (48.8640, 2.3320), (48.8620, 2.3200), (48.8610, 2.3050),
                                                    (48.8625, 2.2900), (48.8620, 2.2870)]),
    ("Grenelle and Parc Citroen", True, [(48.8555, 2.2870), (48.8510, 2.2790), (48.8420, 2.2730),
                                         (48.8345, 2.2780), (48.8360, 2.2900), (48.8450, 2.2950),
                                         (48.8520, 2.2960)]),
    ("Monceau and Montmartre", True, [(48.8795, 2.3090), (48.8870, 2.3150), (48.8860, 2.3410),
                                      (48.8800, 2.3400), (48.8760, 2.3300), (48.8760, 2.3180)]),
]


def main() -> None:
    routes = []
    for name, closed, pts in PARIS_ROUTES:
        pts = pts + [pts[0]] if closed else pts
        res = requests.get(URL.format(";".join(f"{lon},{lat}" for lat, lon in pts)), timeout=60).json()
        if res.get("code") != "Ok":
            raise SystemExit(f"{name}: {res}")
        path = [(lat, lon) for lon, lat in res["routes"][0]["geometry"]["coordinates"]]
        km = res["routes"][0]["distance"] / 1000
        print(f"{name}: {km:.1f} km, {len(path)} points")
        routes.append({"name": name, "closed": closed, "path": path})
        time.sleep(1)  # public server: be gentle
    OUT.write_text(json.dumps(routes), encoding="utf-8")


def trail() -> None:
    name, pts = TRAIL_ROUTE
    path, km = [], 0.0
    for a, b in zip(pts, pts[1:]):  # leg by leg: the public server stops long computations
        for attempt in range(3):
            res = requests.get(TRAIL_URL.format(f"{a[1]},{a[0]}|{b[1]},{b[0]}"), timeout=90)
            time.sleep(2)  # public server: be gentle
            if res.status_code == 200:
                break
        else:
            raise SystemExit(f"{name}, leg {a} -> {b}: {res.text[:200]}")
        feature = res.json()["features"][0]
        km += int(feature["properties"]["track-length"]) / 1000
        path += [(lat, lon) for lon, lat, *_ in feature["geometry"]["coordinates"]][1 if path else 0:]
    print(f"{name}: {km:.0f} km, {len(path)} points")
    TRAIL_OUT.write_text(json.dumps({"name": name, "km": round(km, 1), "path": path[::max(1, len(path) // 2500)]}),
                         encoding="utf-8")


if __name__ == "__main__":
    import sys
    trail() if "--trail" in sys.argv else main()
