"""One-off: snap the demo routes to real Paris streets / paths (OpenStreetMap foot routing).

Waypoints (lat, lon) -> scripts/demo_routes.json, read by make_demo_db.py (no network needed
there). Only public landmarks are sent; no personal data. Re-run to change the routes.

    python scripts/fetch_demo_routes.py
"""

import json
import time
from pathlib import Path

import requests

URL = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/{}?overview=full&geometries=geojson"
OUT = Path(__file__).with_name("demo_routes.json")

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


if __name__ == "__main__":
    main()
