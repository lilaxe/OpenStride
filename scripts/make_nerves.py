"""Nerves of the 3D body, drawn by the project (BodyParts3D has none): tubes through landmarks of the bones and muscles.

    python scripts/make_nerves.py      # changes app/web/static/anatomy/body.bin and body.json, numpy and scipy needed

Simplified courses: the main trunks and a few branches, a little thicker than real so that they can be seen. The landmarks
are found on the shapes themselves (`Body.mid`: middle of a section), so that they follow a new version of the body. The
cards are in app/strength/anatomy/nerves.py. Lengths in mm, axes of the page: x to the left of the body (right side
negative), y up, z to the front.
"""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_anatomy import OUT, normals, octahedral  # noqa: E402

BLOCKS = {"position": ("<u2", 3), "normal": ("i1", 2), "fibre": ("i1", 2), "shade": ("u1", 4)}
SIDES = 6
STEP = 8.0  # between two rings


class Body:
    """Shapes of the page, nerves left out."""

    def __init__(self):
        self.header = json.loads((OUT / "body.json").read_text(encoding="utf-8"))
        raw, at, count = (OUT / "body.bin").read_bytes(), 0, self.header["vertices"]
        self.blocks = {}
        for name, (kind, width) in BLOCKS.items():
            self.blocks[name] = np.frombuffer(raw, kind, count * width, at).reshape(-1, width)
            at += self.blocks[name].nbytes
        self.triangles = np.frombuffer(raw, "<u2", self.header["indices"], at)
        self.parts = [p for p in self.header["parts"] if p["kind"] != "nerve"]
        end = self.parts[-1]
        self.count, self.corners = sum(end["v"]), sum(end["i"])
        self.points = self.blocks["position"][:self.count] / 65535 * self.header["size"] + self.header["low"]
        found = [p for p in self.parts if p["kind"] == "bone"]
        self.bones = np.concatenate([self.of(p) for p in found])
        turned = [normals(self.of(p), self.triangles[p["i"][0]:sum(p["i"])].reshape(-1, 3).astype(int)) for p in found]
        self.outwards = np.concatenate(turned)
        self.tree = cKDTree(self.bones)
        self.skin, self.skin_out = self.outer_skin()
        self.skin_tree = cKDTree(self.skin)

    def outer_skin(self):
        """Points of the outer layer of the skin (it has two) and their directions to the outside."""
        part = next(p for p in self.parts if p["kind"] == "skin")
        v, f = self.of(part), self.triangles[part["i"][0]:sum(part["i"])].reshape(-1, 3).astype(int)
        same = np.unique(v.round(2), axis=0, return_inverse=True)[1].ravel()
        edges = np.concatenate([same[f[:, :2]], same[f[:, 1:]]])
        layer = connected_components(coo_matrix((np.ones(len(edges)), edges.T), shape=(same.max() + 1,) * 2))[1][same]
        volume = np.bincount(layer[f[:, 0]], np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])))
        outer = layer == np.argmax(volume)
        return v[outer], normals(v, f)[outer]

    def of(self, part):
        return self.points[part["v"][0]:sum(part["v"])]

    def shape(self, name):
        """Points of a card (key) or of one part (name in the source)."""
        return np.concatenate([self.of(p) for p in self.parts if name in (p["key"], p["name"])])

    def cut(self, name, y, half=9.0):
        points = self.shape(name)
        out = points[np.abs(points[:, 1] - y) < half]
        if not len(out):
            raise SystemExit(f"{name}: nothing at the height {y}")
        return out

    def mid(self, y, *names, dx=0.0, dz=0.0):
        """Middle of the sections of these structures at the height y, moved by dx, dz."""
        boxes = [self.cut(n, y) for n in names]
        centre = np.mean([(b.min(0) + b.max(0)) / 2 for b in boxes], axis=0)
        return centre[0] + dx, y, centre[2] + dz

    def edge(self, y, name, side, gap=4.0, dx=0.0, dz=0.0):
        """Against a structure at the height y: behind, in front, on its inner or outer side."""
        b = self.cut(name, y)
        x, z = (b[:, 0].min() + b[:, 0].max()) / 2, (b[:, 2].min() + b[:, 2].max()) / 2
        spot = {"back": (x, b[:, 2].min() - gap), "front": (x, b[:, 2].max() + gap), "inner": (b[:, 0].max() + gap, z), "outer": (b[:, 0].min() - gap, z)}[side]
        return spot[0] + dx, y, spot[1] + dz

    def tip(self, name, dx=0.0, dy=0.0, dz=0.0):
        """Middle of a part."""
        p = self.shape(name)
        return tuple((p.min(0) + p.max(0)) / 2 + [dx, dy, dz])

    def canal(self, y):
        """Middle of the spinal canal: behind the disks, read at the heights of the disks."""
        disks = [self.of(p) for p in self.parts if p["name"].startswith("intervertebral disk")]
        at = sorted(((d[:, 1].min() + d[:, 1].max()) / 2, d[:, 2].min() - 8, (d[:, 0].min() + d[:, 0].max()) / 2) for d in disks)
        heights, depth, across = np.array(at).T
        return float(np.interp(y, heights, across)), y, float(np.interp(y, heights, depth))

    def between(self, line, radius):
        """Line moved out of the bones it would cross and under the skin."""
        for _ in range(20):
            near, at = self.tree.query(line)
            deep = radius + 1.0 - np.einsum("ij,ij->i", line - self.bones[at], self.outwards[at])
            push = np.where((near < 25) & (deep > 0), np.minimum(deep, 6.0), 0.0)
            push[[0, -1]] = 0
            line = line + self.outwards[at] * push[:, None]
            line[1:-1] += 0.25 * (line[:-2] + line[2:] - 2 * line[1:-1])
            at = self.skin_tree.query(line)[1]
            over = np.einsum("ij,ij->i", line - self.skin[at], self.skin_out[at]) + radius + 1.5
            over[line[:, 1] > 1130] = 0  # above, the arm joins the trunk: the nearest skin says nothing
            line = line - self.skin_out[at] * np.clip(over, 0, 8)[:, None]
        return line


def smooth_line(points):
    points = np.array(points, dtype=float)
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))])
    line = PchipInterpolator(along, points)(np.linspace(0, along[-1], max(3, int(along[-1] / STEP))))
    for _ in range(4):  # rounds the turns
        line[1:-1] += 0.5 * ((line[:-2] + line[2:]) / 2 - line[1:-1])
    return line


def cord(line, radius):
    """Round tube along a line, `radius` at each point; its frame turns with it, without twist."""
    along = np.gradient(line, axis=0)
    along /= np.linalg.norm(along, axis=1, keepdims=True)
    side = np.cross(along[0], [0, 0, 1.0] if abs(along[0][2]) < 0.9 else [1.0, 0, 0])
    angles = np.linspace(0, 2 * np.pi, SIDES, endpoint=False)
    rings = []
    for p, t, r in zip(line, along, radius, strict=True):
        side = side - t * (side @ t)
        side /= np.linalg.norm(side)
        rings.append(p + r * (np.outer(np.cos(angles), side) + np.outer(np.sin(angles), np.cross(t, side))))
    v = np.concatenate([*rings, line[:1], line[-1:]])
    f = []
    for i in range(len(line) - 1):
        for j in range(SIDES):
            a, b = i * SIDES + j, i * SIDES + (j + 1) % SIDES
            f += [[a, b, a + SIDES], [b, b + SIDES, a + SIDES]]
    first, last, end = len(v) - 2, len(v) - 1, (len(line) - 1) * SIDES
    for j in range(SIDES):
        f += [[first, (j + 1) % SIDES, j], [last, end + j, end + (j + 1) % SIDES]]
    return v, np.array(f)


def paths(b: Body) -> dict[str, list[tuple]]:
    """Key of the card -> [(points, radius at the start, radius at the end, kept between bones and skin)]."""
    mid, edge, tip, canal = b.mid, b.edge, b.tip, b.canal
    disk = {"C5": 1426, "C6": 1410, "C7": 1396, "C8": 1383, "T1": 1366, "L2": 1019, "L3": 984, "L4": 951, "L5": 918}
    out = {}

    def way_out(root, *then):  # root from the canal through its opening between two vertebrae
        x, y, z = canal(disk[root])
        return [(x, y + 6, z), (x - 17, y, z + 1), *then]

    # --- spinal cord, down to L1-L2, then the bundle of the last roots
    heights = [1484, *sorted((1457, 1442, 1426, 1410, 1396, 1383, 1366, 1346, 1327, 1304, 1280, 1254, 1226, 1200, 1172, 1145, 1115, 1083, 1052), reverse=True)]
    cord_end = canal(1050)
    out["spinal_cord"] = [([canal(y) for y in heights], 5.5, 4.0, False)]
    for dx in (-3.5, 0, 3.5):
        x, y, z = cord_end
        out["spinal_cord"].append(([(x, y + 4, z), *[(canal(h)[0] + dx, h, canal(h)[2]) for h in (1019, 984, 951, 918)]], 1.6, 1.2, False))

    # --- arm
    under_clavicle = tuple(np.array(tip("clavicle")) + [0, -22, -6])
    armpit = edge(1262, "humerus", "inner", 9, dz=6)
    out["brachial_plexus"] = [(way_out(root, (-46, 1392 - 6 * i, 78 - 2 * i), (under_clavicle[0] + 6, under_clavicle[1] + 8 - 4 * i, under_clavicle[2] + 2 - 2 * i), (armpit[0] + 14, 1286 - 3 * i, armpit[2] + 3 - 2 * i)), 1.9, 2.1, False)
                              for i, root in enumerate(("C5", "C6", "C7", "C8", "T1"))]
    start = (armpit[0] + 14, 1282, armpit[2])
    out["axillary"] = [([start, (armpit[0] + 2, 1264, armpit[2] - 22), edge(1262, "humerus", "back", 5), edge(1264, "humerus", "outer", 5), edge(1262, "humerus", "front", 6, dx=-12)], 2.4, 1.4, True)]
    out["musculocutaneous"] = [([start, mid(1238, "coracobrachialis"), mid(1190, "biceps_brachii", "brachialis"), mid(1130, "biceps_brachii", "brachialis"),
                                edge(1062, "biceps_brachii", "outer", 3), edge(1010, "radius", "front", 24, dx=-6), edge(940, "radius", "front", 22, dx=-8), edge(870, "radius", "front", 10, dx=-6)], 2.3, 1.2, True)]
    hand = tip("flexor_retinaculum")
    palm = (hand[0] - 4, 768, hand[2] + 4)
    out["median"] = [([start, edge(1220, "humerus", "inner", 10, dz=8), edge(1150, "humerus", "inner", 9, dz=6), edge(1090, "brachialis", "inner", 3, dz=6), edge(1046, "humerus", "front", 12, dx=16), mid(1000, "pronator_teres"),
                       mid(950, "flexor_digitorum_superficialis", "flexor_digitorum_profundus"), mid(890, "flexor_digitorum_superficialis", "flexor_digitorum_profundus"),
                       mid(840, "flexor_digitorum_superficialis", "flexor_digitorum_profundus"), (hand[0], hand[1], hand[2] - 7), palm], 2.7, 2.2, True)]
    fingers = {"median": ("thumb", "index finger", "middle finger"), "ulnar": ("ring finger", "little finger")}
    for nerve, names in fingers.items():
        out.setdefault(nerve, [])
        for finger in names:
            near = tip(f"proximal phalanx of right {finger}", dz=9)
            far = tip(f"distal phalanx of right {finger}", dz=6)
            hub = palm if nerve == "median" else (hand[0] + 16, 772, hand[2] - 2)
            out[nerve].append(([hub, near, far], 1.4, 0.9, True))
    out["ulnar"].insert(0, ([start, edge(1220, "humerus", "inner", 9, dz=-2), edge(1150, "humerus", "inner", 9, dz=-8), edge(1090, "humerus", "inner", 6, dz=-14), edge(1052, "humerus", "inner", 1, dz=-16), mid(1010, "flexor_carpi_ulnaris", dz=3),
                             mid(950, "flexor_carpi_ulnaris", "flexor_digitorum_profundus"), mid(880, "flexor_carpi_ulnaris", "flexor_digitorum_profundus"), mid(830, "flexor_carpi_ulnaris", dx=-6, dz=-2), (hand[0] + 17, 800, hand[2] - 4), (hand[0] + 16, 772, hand[2] - 2)], 2.5, 1.8, True))
    fork = edge(1056, "humerus", "front", 7, dx=-22)
    out["radial"] = [([start, (armpit[0] + 2, 1244, armpit[2] - 16), edge(1205, "humerus", "back", 4, dx=6), edge(1165, "humerus", "back", 4, dx=-8), edge(1120, "humerus", "outer", 4), fork], 2.9, 2.4, True),
                     ([fork, mid(1000, "brachioradialis", dx=6), mid(930, "brachioradialis", dx=4), edge(860, "radius", "outer", 5), edge(815, "radius", "outer", 6, dz=-4), tip("proximal phalanx of right index finger", dz=-10)], 1.7, 1.0, True),
                     ([fork, mid(1010, "supinator"), edge(968, "supinator", "back", 3), edge(910, "radius", "back", 6, dx=14), edge(850, "radius", "back", 6, dx=10)], 1.9, 1.1, True)]

    # --- front of the thigh
    psoas = edge(905, "psoas_major", "outer", 3)
    groin = (tip("inguinal_ligament")[0] - 8, 822, tip("inguinal_ligament")[2] - 12)
    below = mid(765, "sartorius", "adductor_longus", dx=-4)
    out["femoral"] = [(way_out(root, (-46, 940 + 10 * i, 84), psoas, groin, below), 2.4, 3.0, True) for i, root in enumerate(("L4", "L3", "L2"))]
    out["femoral"] += [([below, mid(720, "rectus_femoris", dz=-6), mid(640, "rectus_femoris", dz=-10), mid(560, "rectus_femoris", dz=-12)], 1.9, 1.0, True),
                       ([below, mid(700, "vastus_lateralis", dx=10), mid(610, "vastus_lateralis"), mid(530, "vastus_lateralis")], 1.9, 1.0, True),
                       ([below, mid(690, "vastus_medialis", "adductor_longus"), mid(600, "vastus_medialis"), mid(500, "vastus_medialis")], 1.9, 1.0, True)]
    out["saphenous"] = [([below, mid(690, "sartorius", dz=-10), mid(600, "sartorius", dz=-8), mid(520, "sartorius", dz=-4), mid(450, "sartorius", dx=2), edge(385, "tibia", "inner", 5), edge(320, "tibia", "inner", 5),
                          edge(230, "tibia", "inner", 5), edge(140, "tibia", "inner", 5), edge(80, "tibia", "inner", 4, dz=12), tip("navicular", dx=16, dy=12), tip("right first metatarsal bone", dx=12, dy=8)], 1.8, 1.0, True)]
    foramen = tip("obturator_externus")
    out["obturator"] = [(way_out(root, (-38, 930, 84 + 4 * i), (-44, 880, 82), (-40, 832, 92), (foramen[0] + 6, 800, foramen[2] + 4), mid(765, "adductor_longus", "adductor_brevis"), mid(700, "adductor_longus", "adductor_brevis"), mid(650, "adductor_longus", "adductor_brevis")), 1.7, 1.2, True)
                        for i, root in enumerate(("L4", "L3"))]
    out["obturator"].append(([mid(765, "adductor_longus", "adductor_brevis"), mid(710, "adductor_magnus", dz=6), mid(620, "adductor_magnus", dz=4), mid(540, "adductor_magnus", dz=4)], 1.4, 0.9, True))
    spine = (-116, 902, 146)
    out["lateral_femoral_cutaneous"] = [(way_out("L3", (-62, 960, 88), (-96, 935, 108), spine, (-128, 850, 146), edge(760, "rectus_femoris", "front", 7, dx=-26), edge(660, "vastus_lateralis", "front", 6, dx=-14), edge(550, "vastus_lateralis", "front", 6, dx=-14)), 1.7, 1.0, True)]

    # --- back of the thigh, leg, foot
    joined, exit_ = (-62, 846, 42), edge(822, "piriformis", "back", 0, dx=6)
    roots = {"L4": (-42, 912, 74), "L5": (-44, 890, 62)}
    split = mid(492, "biceps_femoris", "semimembranosus", dx=2, dz=4)
    trunk = [joined, exit_, (-91, 788, 38), mid(735, "biceps_femoris", "adductor_magnus", dx=-12, dz=-8), mid(660, "biceps_femoris", "adductor_magnus", dx=-6), mid(570, "biceps_femoris", "semimembranosus", dx=-4, dz=8), split]
    out["sciatic"] = [(trunk, 5.4, 4.6, True)]
    out["sciatic"] += [(way_out(root, by, (-53, 866, 52), joined), 2.4, 3.0, True) for root, by in roots.items()]
    sacrum = b.shape("sacrum")
    for y, x in ((884, -24), (862, -20), (842, -17)):
        front = sacrum[(np.abs(sacrum[:, 1] - y) < 8) & (np.abs(sacrum[:, 0] - x) < 9)][:, 2].max()
        out["sciatic"].append(([(x, y, front - 2), (x - 18, y - 6, front + 5), joined], 2.0, 2.6, False))
    knee = edge(425, "femur", "back", 9, dx=2)
    ankle = edge(66, "tibia", "inner", 0, dx=2, dz=-20)
    heel = tip("calcaneus", dx=22, dy=2, dz=10)
    out["tibial"] = [([split, knee, mid(375, "popliteus", dz=-12), mid(300, "soleus", "tibialis_posterior", dx=2), mid(220, "soleus", "tibialis_posterior", dx=4), mid(150, "soleus", "tibialis_posterior", dx=8), ankle, heel], 4.2, 2.8, True)]
    first, fifth = tip("right first metatarsal bone", dy=-14), tip("right fifth metatarsal bone", dy=-10)
    out["plantar"] = [([heel, tip("navicular", dx=6, dy=-20), first, tip("proximal phalanx of right big toe", dy=-10)], 1.9, 1.0, True),
                      ([tip("navicular", dx=6, dy=-20), tip("right second metatarsal bone", dy=-14), tip("proximal phalanx of right second toe", dy=-8)], 1.4, 0.9, True),
                      ([heel, tip("calcaneus", dx=4, dy=-20, dz=30), fifth, tip("proximal phalanx of right little toe", dy=-8)], 1.8, 1.0, True)]
    neck = edge(362, "fibula", "outer", 5)
    front = edge(345, "fibula", "front", 8, dx=2)
    out["common_fibular"] = [([split, mid(440, "biceps_femoris", dx=8, dz=-2), edge(395, "fibula", "back", 5, dx=2), neck, front], 3.4, 2.8, True)]
    out["deep_fibular"] = [([front, mid(300, "tibialis_anterior", "extensor_digitorum_longus", dz=-8), mid(220, "tibialis_anterior", "extensor_digitorum_longus", dz=-8), mid(140, "tibialis_anterior", "extensor_digitorum_longus", dz=-6), edge(72, "tibia", "front", 6, dx=-6),
                             tip("navicular", dx=-6, dy=20, dz=4), tip("right first metatarsal bone", dx=-11, dy=10), tip("proximal phalanx of right big toe", dx=-12, dy=6)], 2.2, 1.1, True)]
    out["superficial_fibular"] = [([front, mid(300, "fibularis_longus", "extensor_digitorum_longus"), mid(230, "fibularis_longus", "extensor_digitorum_longus"), edge(150, "extensor_digitorum_longus", "front", 5, dx=-8), edge(78, "fibula", "front", 14, dx=8),
                                    tip("cuboid", dx=8, dy=20), tip("right third metatarsal bone", dy=14), tip("proximal phalanx of right third toe", dy=8)], 2.0, 1.0, True),
                                  ([tip("cuboid", dx=8, dy=20), tip("right second metatarsal bone", dy=14), tip("proximal phalanx of right second toe", dy=8)], 1.2, 0.9, True)]
    out["sural"] = [([knee, edge(370, "gastrocnemius", "back", 3), edge(300, "gastrocnemius", "back", 3), edge(210, "soleus", "back", 7, dx=-4), edge(120, "calcaneal_tendon", "outer", 6), edge(52, "fibula", "back", 9), tip("cuboid", dx=-20, dy=2), tip("right fifth metatarsal bone", dx=-9, dy=2)], 1.8, 1.0, True)]
    return out


def main() -> None:
    body = Body()
    header, low, size = body.header, np.array(body.header["low"]), body.header["size"]
    new = {name: [body.blocks[name][:body.count]] for name in BLOCKS}
    triangles, parts, at, corner = [body.triangles[:body.corners]], [], body.count, body.corners
    for key, lines in paths(body).items():
        v_all, f_all, u_all, base = [], [], [], 0
        for points, r0, r1, kept in lines:
            line = smooth_line(points)
            s = np.linspace(0, 1, len(line))
            radius = r0 + (r1 - r0) * s
            if kept:
                line = body.between(line, radius)
            v, f = cord(line, radius)
            v_all.append(v)
            f_all.append(f + base)
            u_all.append(np.concatenate([np.repeat(s, SIDES), [0, 1]]))
            base += len(v)
        v, f, u = np.concatenate(v_all), np.concatenate(f_all), np.concatenate(u_all)
        new["position"].append(np.round(np.clip((v - low) / size, 0, 1) * 65535).astype("<u2"))
        new["normal"].append(octahedral(normals(v, f)))
        new["fibre"].append(np.zeros((len(v), 2), "i1"))
        new["shade"].append(np.stack([np.full(len(v), 255), np.zeros(len(v)), np.round(u * 255), np.zeros(len(v))], 1).astype("u1"))
        triangles.append(f.astype("<u2").ravel())
        centre = (v.min(0) + v.max(0)) / 2
        parts.append({"name": f"{key} (drawn)", "key": key, "kind": "nerve", "mirror": key != "spinal_cord", "v": [at, len(v)], "i": [corner, int(f.size)],
                      "centre": centre.round(1).tolist(), "radius": round(float(np.linalg.norm(v - centre, axis=1).max()), 1), "face": FACES.get(key, [0.0, 0.0, 1.0])})
        at, corner = at + len(v), corner + int(f.size)
    with open(OUT / "body.bin", "wb") as out:
        for blocks in [*new.values(), triangles]:
            out.write(np.concatenate(blocks).tobytes())
    changes = header["changes"].replace(", nerves drawn (scripts/make_nerves.py)", "") + ", nerves drawn (scripts/make_nerves.py)"
    header.update(vertices=at, indices=corner, parts=body.parts + parts, changes=changes)
    (OUT / "body.json").write_text(json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(len(parts), "nerves,", at - body.count, "points")


# side each nerve is best seen from: behind, in front (the others)
FACES = {k: [0.0, 0.0, -1.0] for k in ("sciatic", "tibial", "sural", "axillary", "radial", "spinal_cord")} | {
    "common_fibular": [-1.0, 0.0, 0.0], "superficial_fibular": [-0.8, 0.0, 0.6], "plantar": [0.0, -1.0, 0.0], "saphenous": [0.8, 0.0, 0.6]}


if __name__ == "__main__":
    main()
