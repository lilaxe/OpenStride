"""Shapes of the 3D anatomy (Strength tab): app/web/static/anatomy/body.bin and body.json.

Source: BodyParts3D 3.0, © The Database Center for Life Science, licensed under CC BY 4.0
(https://dbarchive.biosciencedbc.jp/data/bodyparts3d/20110915/): body of an adult man, from MRI and drawings.
The parts kept are those named by the cards (app/strength/anatomy/). Changes made here:

- right side and midline only (the left side is mirrored by the page), simplified meshes;
- light received by each point (ambient occlusion), computed layer by layer, so that a deep muscle is not black once
  the muscles above it are hidden;
- direction of the fibres and share of tendon, from the origin and insertion bones of the card;
- patellar ligament and plantar fascia, missing in the source, drawn between their bones;
- skin without genitals: a plain surface from the pubis to the perineum.

These libraries are only needed here, never by the application: use a separate environment.

    python -m venv <folder> && <folder>/Scripts/python -m pip install numpy scipy fast-simplification
    <folder>/Scripts/python scripts/make_anatomy.py <BodyParts3D_3.0_obj_99.zip> <parts_list_e.txt>
"""

import csv
import json
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
from fast_simplification import simplify
from scipy import sparse
from scipy.sparse import csgraph
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.strength import anatomy  # noqa: E402

OUT = ROOT / "app" / "web" / "static" / "anatomy"
SKIN = "skin"
CONTACT_MM = 4.0  # a muscle touches a bone within this distance
AO_DIRECTIONS = 128
AO_PIXEL_MM = 3.0
VIEW_PIXEL_MM = 3.0

# flat muscles whose tendon is a sheet: share of tendon from the position (mm; x across, y to the back, z up).
# `edge` = lateral edge of the rectus abdominis at each height (semilunar line).
SHEETS = {
    "right external oblique": lambda p, edge: (1 - step(8, 24, np.abs(p[:, 0]) - edge(p[:, 2]))) * (p[:, 1] < -90),
    "right internal oblique": lambda p, edge: (1 - step(4, 18, np.abs(p[:, 0]) - edge(p[:, 2]))) * (p[:, 1] < -90),
    "right transversus abdominis": lambda p, edge: (1 - step(-6, 10, np.abs(p[:, 0]) - edge(p[:, 2]))) * (p[:, 1] < -90),
    # thoracolumbar fascia: narrow at the ribs, wide on the pelvis
    "right latissimus dorsi": lambda p, edge: 1 - step(-10, 10, np.abs(p[:, 0]) - np.interp(p[:, 2], [930, 1130, 1230], [74, 34, 4])),
    # three tendinous bands across the rectus
    "right rectus abdominis": lambda p, edge: np.max([1 - step(2.5, 7, np.abs(p[:, 2] - z - 5 * np.sin(p[:, 0] / 10)))
                                                      for z in (972, 1050, 1128)], axis=0),
}
# front of the rectus sheath, left out: the rectus abdominis shows between the obliques, as in the atlases
OPENED = ("right external oblique", "right internal oblique")
# muscles with a long tendon to the fingers or toes: place along the muscle where the flesh ends
LONG_TENDONS = {
    "right palmaris longus": 0.42, "right plantaris": 0.28, "right extensor digitorum": 0.55,
    "right extensor digiti minimi": 0.55, "right flexor digitorum profundus": 0.55,
    "humeroulnar head of right flexor digitorum superficialis": 0.58, "radial head of right flexor digitorum superficialis": 0.5,
    "right flexor pollicis longus": 0.6, "right extensor pollicis longus": 0.55, "right extensor pollicis brevis": 0.6,
    "right extensor indicis": 0.55, "right abductor pollicis longus": 0.68, "right flexor carpi radialis": 0.56,
    "right extensor carpi radialis longus": 0.45, "right extensor carpi radialis brevis": 0.55,
    "right extensor digitorum longus": 0.6, "right extensor hallucis longus": 0.62, "right fibularis tertius": 0.62,
    "right flexor digitorum longus": 0.6, "right flexor hallucis longus": 0.62, "right tibialis posterior": 0.72,
    "right tibialis anterior": 0.66, "right fibularis longus": 0.52, "right fibularis brevis": 0.68,
    "right semitendinosus": 0.6, "right gracilis": 0.76, "right extensor digitorum brevis": 0.55, "right extensor hallucis brevis": 0.55,
}
# fleshy from end to end: their thin sections are not tendons
FLESHY = ("lumbrical", "interosse", "temporoparietalis", "stylohyoid", "sternocleidomastoid", "abductor digiti minimi", "platysma",
          "pronator", "sternothyroid", "sternohyoid", "flexor hallucis brevis", "flexor pollicis brevis", "flexor digiti minimi brevis",
          "opponens", "semispinalis", "subscapularis", "obliquus capitis", "rectus capitis", "orbicularis", "pubococcygeus", "pterygoid",
          "corrugator", "internal oblique", "psoas", "levatores", "intercostal", "masseter", "supinator", "depressor")


# --- meshes ---------------------------------------------------------------------------------------------------------

def read_models(archive: Path, parts_list: Path, wanted: list[str]) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Vertices (mm) and triangles of each part, welded."""
    z = zipfile.ZipFile(archive)
    path_of = {n.split("/")[-1][:-4]: n for n in z.namelist() if n.endswith(".obj")}
    with open(parts_list, encoding="utf-8") as f:
        id_of = {}
        for row in csv.reader(f, delimiter="\t"):
            if row[0] in path_of:
                id_of.setdefault(row[1], row[0])
    models = {}
    for name in wanted:
        if name not in id_of:
            raise SystemExit(f"part missing in the source: {name}")
        v, f = [], []
        for line in z.read(path_of[id_of[name]]).decode("ascii", "replace").splitlines():
            if line.startswith("v "):
                v.append(line[2:].split()[:3])
            elif line.startswith("f "):
                f.append([p.split("/")[0] for p in line[2:].split()[:3]])
        models[name] = weld(np.array(v, dtype=np.float64), np.array(f, dtype=np.int64) - 1)
    return models


def weld(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    _, first, back = np.unique(np.round(v, 2), axis=0, return_index=True, return_inverse=True)
    f = back.reshape(-1)[f]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    return v[first], f


def areas(v, f):
    return 0.5 * np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)


def adjacency(n: int, f: np.ndarray) -> sparse.csr_matrix:
    a = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    m = sparse.coo_matrix((np.ones(len(a)), (a[:, 0], a[:, 1])), shape=(n, n)).tocsr()
    m = ((m + m.T) > 0).astype(float)
    return m


def smooth(values: np.ndarray, neighbours: sparse.csr_matrix, rounds: int, k: float = 0.5) -> np.ndarray:
    degree = np.maximum(np.asarray(neighbours.sum(1)).ravel(), 1)
    for _ in range(rounds):
        mean = neighbours @ values
        mean = mean / (degree if values.ndim == 1 else degree[:, None])
        values = values + k * (mean - values)
    return values


def fair(v: np.ndarray, f: np.ndarray, rounds: int) -> np.ndarray:
    """Taubin smoothing: removes the steps of the scan without shrinking the shape."""
    neighbours = adjacency(len(v), f)
    for _ in range(rounds):
        v = smooth(v, neighbours, 1, 0.5)
        v = smooth(v, neighbours, 1, -0.52)
    return v


def normals(v, f):
    n = np.zeros_like(v)
    face = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for k in range(3):
        np.add.at(n, f[:, k], face)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


def lighter(v, f, target: int):
    if len(f) <= target:
        return v, f
    v2, f2 = v, f
    for force in (7, 9, 10):  # the gentlest setting that reaches the number wanted
        if len(f2) > 1.1 * target:
            v2, f2 = simplify(v2.astype(np.float32), f2.astype(np.int32), target_count=int(target), agg=force)
            v2, f2 = weld(v2.astype(np.float64), f2.astype(np.int64))
    used = np.unique(f2)
    back = np.full(len(v2), -1)
    back[used] = np.arange(len(used))
    return v2[used], back[f2]


# --- skin without genitals ------------------------------------------------------------------------------------------

def without_genitals(v, f, margin=10.0):
    """Genitals cut along the fold around them, replaced by the smoothest surface between the pubis, the thighs and the
    perineum. The skin has two layers, 1 mm apart: both are changed. Places in mm (x across, y to the back, z up)."""
    links = adjacency(len(v), f)
    _, layer = csgraph.connected_components(links, directed=False)
    volume = np.bincount(layer[f[:, 0]], np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])))
    n = normals(v, f) * np.sign(volume)[layer][:, None]  # to the outside, whatever the layer
    here = np.flatnonzero(np.all((v > [-75, -230, 640]) & (v < [75, -60, 850]), axis=1))
    near = sparse.triu(links[here][:, here]).tocoo()
    a, b = here[near.row], here[near.col]
    # a value of 1 on them and 0 around spreads along the surface, but hardly crosses a fold: it drops there
    hollow = np.einsum("ij,ij->i", n[a] - n[b], v[a] - v[b]) < -0.01 * np.sum((v[a] - v[b]) ** 2, axis=1)
    w = sparse.coo_matrix((np.where(hollow, 0.01, 1.0), (near.row, near.col)), shape=near.shape).tocsr()
    w = w + w.T
    spread = sparse.diags(np.asarray(w.sum(1)).ravel() + 1e-9) - w
    x, y, z = v[here].T
    inside = (y < -165) & (np.abs(x) < 38) & (z > 685) & (z < 765)
    free = ~(inside | (z > 815) | (np.abs(x) > 60) | (y > -100) | (z < 660))
    value = inside.astype(float)
    value[free] = spsolve(spread[free][:, free].tocsc(), -(spread[free][:, inside] @ np.ones(inside.sum())))
    cut = here[cKDTree(v[here[value > 0.5]]).query(v[here])[0] < margin]
    plain = sparse.diags(np.asarray(links.sum(1)).ravel()) - links
    rows = (plain @ plain).tocsr()[cut]
    kept = np.setdiff1d(np.arange(len(v)), cut)
    out = v.copy()
    out[cut] = spsolve(rows[:, cut].tocsc(), -(rows[:, kept] @ v[kept]))
    return out


def even_groin(v, f, rounds=60):
    """No fold left where the surface was replaced: smoothed there, less and less up to 9 cm around."""
    links = adjacency(len(v), f)
    share = 0.5 * (1 - step(35, 90, np.linalg.norm((v - [0, -135, 765]) * [1, 1, 0.8], axis=1)))[:, None]
    count = np.asarray(links.sum(1)).ravel()[:, None]
    for _ in range(rounds):
        v = v + share * (links @ v / count - v)
    return v


def target_triangles(name: str, v, f, kind: str) -> int:
    area = areas(v, f).sum()
    if name == SKIN:
        return 16000
    if kind == "bone":
        k = 1.7 if "vertebra" in name or name in ("atlas", "axis") else 1.0
        return int(k * (260 + area / 45)) if "tooth" not in name else 90
    return int(260 + area / (45 if kind == "muscle" else 70))


def tube(line: np.ndarray, across: np.ndarray, width: np.ndarray, depth: float, sides: int = 12):
    """Flat band along a line: `across` = direction of its width, `width` = half width at each point."""
    along = np.gradient(line, axis=0)
    along /= np.linalg.norm(along, axis=1, keepdims=True)
    side = across - along * np.sum(across * along, axis=1, keepdims=True)
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    up = np.cross(along, side)
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    rings = [line[i] + np.outer(np.cos(a) * width[i], side[i]) + np.outer(np.sin(a) * depth, up[i])
             for i in range(len(line))]
    v = np.concatenate([*rings, line[:1], line[-1:]])
    f = []
    for i in range(len(line) - 1):
        for j in range(sides):
            p, q = i * sides + j, i * sides + (j + 1) % sides
            f += [[p, q, p + sides], [q, q + sides, p + sides]]
    first, last = len(v) - 2, len(v) - 1
    end = (len(line) - 1) * sides
    for j in range(sides):
        f += [[first, (j + 1) % sides, j], [last, end + j, end + (j + 1) % sides]]
    f = np.array(f)
    if np.sum(np.cross(v[f[:, 0]], v[f[:, 1]]) * v[f[:, 2]]) < 0:  # triangles turned outwards
        f = f[:, ::-1]
    return v, f


def rectus_edge(models):
    """Distance from the midline to the lateral edge of the rectus abdominis, by height."""
    v = models["right rectus abdominis"][0]
    heights = np.arange(v[:, 2].min(), v[:, 2].max(), 12.0)
    widths = [np.abs(v[np.abs(v[:, 2] - h) < 12, 0]).max() for h in heights]
    return lambda z: np.interp(z, heights, widths)


def open_sheath(v, f, edge):
    """Triangles in front of the rectus abdominis removed."""
    c = v[f].mean(1)
    f = f[~((np.abs(c[:, 0]) < edge(c[:, 2]) - 5) & (c[:, 1] < -100))]
    used = np.unique(f)
    back = np.full(len(v), -1)
    back[used] = np.arange(len(used))
    return v[used], back[f]


def patellar_ligament(models):
    patella, tibia = models["right patella"][0], models["right tibia"][0]
    low = patella[patella[:, 2] < patella[:, 2].min() + 7]
    top = np.array([low[:, 0].mean(), low[:, 1].min() + 3, low[:, 2].mean() + 2])
    zone = tibia[(tibia[:, 2] < top[2] - 40) & (tibia[:, 2] > top[2] - 62)]
    front = zone[np.argsort(zone[:, 1])[:12]].mean(0)
    s = np.linspace(0, 1, 14)[:, None]
    line = top * (1 - s) + (front + [0, -1.5, 0]) * s + np.array([0, -3, 0]) * np.sin(np.pi * s)
    width = 13 - 2.5 * s[:, 0]
    return tube(line, np.tile([1.0, 0, 0], (len(line), 1)), width, 2.8, 14)


def plantar_fascia(models):
    heel = models["right calcaneus"][0]
    back = heel[heel[:, 1] > np.quantile(heel[:, 1], 0.6)]
    start = back[back[:, 2] < back[:, 2].min() + 5].mean(0) + [0, -4, -1.5]
    v_all, f_all, base = [], [], 0
    for i, ordinal in enumerate(["first", "second", "third", "fourth", "fifth"]):
        bone = models[f"right {ordinal} metatarsal bone"][0]
        head = bone[bone[:, 1] < bone[:, 1].min() + 14]
        end = np.array([head[:, 0].mean(), head[:, 1].min() - 9, head[:, 2].min() - 1.5])
        s = np.linspace(0, 1, 22)[:, None]
        # the five strips start side by side on the heel and part from two thirds of the sole
        first = start + [(2 - i) * 3.6, 0, 0]
        spread = np.where(s < 0.62, s * 0.8, 0.496 + (s - 0.62) / 0.38 * 0.504)
        line = first * (1 - s) + end * s
        line[:, 0] = first[0] * (1 - spread[:, 0]) + end[0] * spread[:, 0]
        width = np.interp(s[:, 0], [0, 0.6, 0.8, 1], [2.6, 5.4, 3.6, 3.2])
        v, f = tube(line, np.tile([1.0, 0, 0], (len(line), 1)), width, 1.1, 10)
        v_all.append(v)
        f_all.append(f + base)
        base += len(v)
    return np.concatenate(v_all), np.concatenate(f_all)


# --- fibres and tendons ---------------------------------------------------------------------------------------------

def inner_radius(v, n, dense: cKDTree) -> np.ndarray:
    """Radius of the largest ball inside the shape that touches each point: thin on a tendon, large on the flesh."""
    steps = [2, 2.6, 3.4, 4.4, 5.6, 7, 9, 11, 14, 17, 21, 26]
    radius = np.full(len(v), 1.5)
    alive = np.ones(len(v), bool)
    for s in steps:
        d, _ = dense.query(v - n * s)
        alive &= d >= 0.85 * s - 1.2  # 1.2 mm: the simplified surface is not exactly on the source
        radius[alive] = s
    return radius


def edge_graph(v, f):
    a = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    length = np.linalg.norm(v[a[:, 0]] - v[a[:, 1]], axis=1) + 1e-6
    m = sparse.coo_matrix((length, (a[:, 0], a[:, 1])), shape=(len(v), len(v))).tocsr()
    return m.maximum(m.T)


def far_from(graph, seeds):
    d = csgraph.dijkstra(graph, directed=False, indices=seeds, min_only=True)
    return np.where(np.isfinite(d), d, 0)


def harmonic(v, graph, zero, one):
    """Field from 0 (origin) to 1 (insertion) spread evenly on the surface: the fibres follow its slope."""
    w = graph.copy()
    w.data = 1 / w.data
    lap = sparse.diags(np.asarray(w.sum(1)).ravel()) - w
    fixed = np.zeros(len(v), bool)
    value = np.zeros(len(v))
    fixed[zero] = True
    fixed[one] = True
    value[one] = 1
    free = ~fixed
    if free.any():
        value[free] = spsolve(lap[free][:, free].tocsc() + 1e-9 * sparse.eye(int(free.sum())),
                              -lap[free][:, fixed] @ value[fixed])
    return np.clip(value, 0, 1)


def slope(v, f, u, reach):
    """Direction of increase of u at each point, along the surface; null where u is flat (broad attachment)."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    face = np.cross(b - a, c - a)
    double = np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-9)
    unit = face / double
    g = (np.cross(unit, c - b) * u[f[:, 0]][:, None] + np.cross(unit, a - c) * u[f[:, 1]][:, None]
         + np.cross(unit, b - a) * u[f[:, 2]][:, None]) / double
    steep = np.linalg.norm(g, axis=1, keepdims=True)
    g = np.where(steep > 0.04 / reach, g / np.maximum(steep, 1e-12), 0)
    out = np.zeros_like(v)
    for k in range(3):
        np.add.at(out, f[:, k], g * double)
    return out


def unit(t):
    return t / np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)


def spread(t, neighbours, rounds=60):
    """Fills the points without direction from their neighbours."""
    for _ in range(rounds):
        empty = np.linalg.norm(t, axis=1) < 0.2
        if not empty.any():
            break
        t[empty] = unit(neighbours @ t)[empty]
    return t


def step(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def fibres(name, card, v, f, n, dense, bones, edge):
    """Place along the muscle (0 origin, 1 insertion), direction of the fibres, share of tendon, attachments."""
    graph = edge_graph(v, f)
    count, label = csgraph.connected_components(graph, directed=False)
    u, along, tendon = np.zeros(len(v)), np.zeros(len(v)), np.zeros(len(v))
    longest = 1.0
    radius = inner_radius(v, n, cKDTree(dense))
    # a triangle turned over by the simplification looks outwards: its huge radius gives way to that of its neighbours
    around = graph.indptr
    middle_of = np.array([np.median(radius[graph.indices[around[i]:around[i + 1]]]) if around[i + 1] > around[i]
                          else radius[i] for i in range(len(v))])
    radius = np.minimum(radius, 1.6 * middle_of)
    near_from = bones_distance(v, card["from_bones"], bones)
    near_to = bones_distance(v, card["to_bones"], bones)
    same = set(card["from_bones"]) & set(card["to_bones"])
    origin_pts, insertion_pts = [], []
    for c in range(count):
        ids = np.flatnonzero(label == c)
        if len(ids) < 12:
            continue
        sub = graph[ids][:, ids]
        p = v[ids]
        height = p[:, 2]
        if same or near_to is None:
            if near_to is None and near_from is not None:  # no bone at the end: the far end
                start = ids[near_from[ids] <= near_from[ids].min() + CONTACT_MM]
                d = far_from(sub, np.flatnonzero(np.isin(ids, start)))
                end = np.flatnonzero(d >= 0.92 * d.max())
            else:  # spine to spine: upwards; hand to hand: towards the fingers
                up = "hand" not in same
                cut = np.quantile(height, 0.94 if up else 0.06)
                end = np.flatnonzero(height >= cut if up else height <= cut)
        else:
            end = np.flatnonzero(near_to[ids] <= near_to[ids].min() + CONTACT_MM)
        d = far_from(sub, end)
        reach = max(d.max(), 1e-6)
        longest = max(longest, reach)
        start = np.flatnonzero(d >= 0.9 * reach)
        if near_from is not None and not same:
            touch = near_from[ids] <= near_from[ids].min() + CONTACT_MM
            broad = np.flatnonzero(touch & (d >= 0.72 * reach))
            if len(broad) >= 3:
                start = broad
        start = np.setdiff1d(start, end)
        if not len(start):
            continue
        u[ids] = harmonic(p, sub, start, end)
        along[ids] = 1 - d / reach
        origin_pts.append((len(ids), p[start]))
        insertion_pts.append((len(ids), p[end]))
        # thickness of each cross-section: thin ones are tendon, the thin edges of the flesh are not
        e = sub.tocoo()
        width = max(reach / 28, 2.4 * float(np.median(e.data)))
        r = radius[ids]
        thick = np.zeros(len(ids))
        for shift in (0, 0.5):
            level = np.floor(d / width + shift).astype(int)
            keep = level[e.row] == level[e.col]
            cut = sparse.coo_matrix((e.data[keep], (e.row[keep], e.col[keep])), shape=sub.shape)
            slabs, slab = csgraph.connected_components(cut, directed=False)
            order = np.lexsort((r, slab))
            size = np.bincount(slab, minlength=slabs)
            first = np.cumsum(size) - size
            most_of = r[order][first + ((size - 1) * 0.8).astype(int)]  # 80th percentile of the section
            thick = np.maximum(thick, most_of[slab])
        most = np.quantile(thick, 0.8)
        if most >= 3.4:
            tendon[ids] = 1 - step(0.30, 0.62, thick / most)
    neighbours = adjacency(len(v), f)
    if name in LONG_TENDONS:
        tendon = step(LONG_TENDONS[name] - 0.05, LONG_TENDONS[name] + 0.05, along)
    elif any(word in name for word in FLESHY):
        tendon[:] = 0
    if name in SHEETS:
        tendon = np.maximum(tendon, SHEETS[name](v, edge))
    tendon = smooth(tendon, neighbours, 5)
    # a short pale end on both attachments, like every muscle
    ends = np.maximum(step(0.95, 1.0, along), 1 - step(0.0, 0.05, along))
    tendon = np.maximum(tendon, 0.6 * ends * (radius < 9))
    t = spread(unit(slope(v, f, u, longest)), neighbours)
    t = smooth(t, neighbours, 6)
    t = unit(t - n * np.sum(t * n, axis=1, keepdims=True))
    return along, t, np.clip(smooth(tendon, neighbours, 2), 0, 1), origin_pts, insertion_pts


def bones_distance(v, keys, bones):
    if not keys:
        return None
    return np.min([bones[k].query(v)[0] for k in keys], axis=0)


def attached(card, bones):
    """Points of the bones a muscle or tendon is fixed to."""
    keys = [*card.get("from_bones", []), *card.get("to_bones", []), *card.get("bones", [])]
    if not keys:
        return None
    points = np.concatenate([bones[k].data for k in keys])
    return np.concatenate([points, points * [-1, 1, 1]]) if card["midline"] else points


def middle(points: list[tuple[int, np.ndarray]]):
    """A point of the surface at the middle of the largest contact zone."""
    if not points:
        return None
    p = max(points, key=lambda x: x[0])[1]
    return p[np.argmin(np.linalg.norm(p - p.mean(0), axis=1))]


# --- light ----------------------------------------------------------------------------------------------------------

def sample(v, f, rng, per_mm2=0.5):
    a = areas(v, f)
    count = int(a.sum() * per_mm2) + 60
    tri = rng.choice(len(f), size=count, p=a / a.sum())
    r = np.sqrt(rng.random(count))[:, None]
    s = rng.random(count)[:, None]
    return (1 - r) * v[f[tri, 0]] + r * (1 - s) * v[f[tri, 1]] + r * s * v[f[tri, 2]]


def ambient(points, normal, level, clouds):
    """Share of the sky seen by each point. `clouds`: occluding points by level; a point is only shaded by the
    levels that remain visible with it (its own and the deeper ones)."""
    k = np.arange(AO_DIRECTIONS) + 0.5
    phi, theta = np.arccos(1 - 2 * k / AO_DIRECTIONS), np.pi * (1 + 5 ** 0.5) * k
    dirs = np.stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)], 1)
    seen, total = np.zeros(len(points)), np.zeros(len(points))
    raised = points + normal * 2.0
    size = 700
    for d in dirs:
        a = np.cross(d, [0, 0, 1.0] if abs(d[2]) < 0.9 else [1.0, 0, 0])
        a /= np.linalg.norm(a)
        b = np.cross(d, a)

        def cell(p):
            i = ((p @ a) / AO_PIXEL_MM + size / 2).astype(np.int32)
            j = (((p - [0, 0, 820]) @ b) / AO_PIXEL_MM + size / 2).astype(np.int32)
            return np.clip(i, 0, size - 1) * size + np.clip(j, 0, size - 1)

        front = np.full(size * size, -1e9)
        where = cell(raised)
        height = raised @ d
        weight = np.maximum(normal @ d, 0)
        for lv in sorted(clouds, reverse=True):  # from the bones up to the surface
            np.maximum.at(front, cell(clouds[lv]), clouds[lv] @ d)
            mine = level == lv
            clear = height[mine] >= front[where[mine]] - 3.5
            seen[mine] += weight[mine] * clear
            total[mine] += weight[mine]
    return seen / np.maximum(total, 1e-9)


def best_view(parts, bones):
    """Direction (page axes) from which these parts show most, the bones they are attached to being opaque."""
    points = np.concatenate([p["v"] for p in parts])
    normal = np.concatenate([p["n"] for p in parts])
    area = []
    for p in parts:
        a, b, c = (p["v"][p["f"][:, k]] for k in range(3))
        third = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 6
        # the side in the light first: a thin muscle has as much surface on its two faces
        area.append(np.bincount(p["f"].ravel(), np.repeat(third, 3), minlength=len(p["v"])) * (0.2 + p["ao"]))
    area = np.concatenate(area)
    low, high = points.min(0) - 5, points.max(0) + 5
    reach = np.linalg.norm(high - low) / 2
    middle_of = (low + high) / 2
    if bones is not None:
        bones = bones[np.linalg.norm(bones - middle_of, axis=1) < 2.5 * reach]
    size = int(2 * reach / VIEW_PIXEL_MM) + 4
    best = (-1.0, None)
    for pitch in (0.0, 0.61, -0.61):
        for yaw in np.arange(16) * np.pi / 8:
            d = np.array([np.sin(yaw) * np.cos(pitch), -np.cos(yaw) * np.cos(pitch), np.sin(pitch)])
            a = np.array([np.cos(yaw), np.sin(yaw), 0.0])
            b = np.cross(d, a)

            def cell(p):
                i = ((p - middle_of) @ a / VIEW_PIXEL_MM + size / 2).astype(np.int32)
                j = ((p - middle_of) @ b / VIEW_PIXEL_MM + size / 2).astype(np.int32)
                return np.clip(i, 0, size - 1) * size + np.clip(j, 0, size - 1)

            front = np.full(size * size, -1e9)
            if bones is not None and len(bones):
                np.maximum.at(front, cell(bones), bones @ d)
            clear = points @ d >= front[cell(points)] - 2.5
            shown = float((area * np.maximum(normal @ d, 0) * clear).sum()) * (1.0 if pitch == 0 else 0.88)
            if shown > best[0]:
                best = (shown, d)
    return page_axes(best[1])


# --- file -----------------------------------------------------------------------------------------------------------

def octahedral(n):
    n = n / np.maximum(np.abs(n).sum(1, keepdims=True), 1e-9)
    p = n[:, :2].copy()
    low = n[:, 2] < 0
    p[low] = (1 - np.abs(n[low][:, 1::-1])) * np.where(n[low][:, :2] >= 0, 1, -1)
    return np.round(np.clip(p, -1, 1) * 127).astype(np.int8)


def page_axes(p):
    """Source: x to the left of the body, y to the back, z up (mm). Page: x to the left, y up, z to the front."""
    p = np.asarray(p, dtype=np.float64)
    return np.stack([p[..., 0], p[..., 2], -p[..., 1]], -1)


DRAWN = {"patellar ligament (drawn)": patellar_ligament, "plantar fascia (drawn)": plantar_fascia}


def body_cards() -> list[tuple[str, dict]]:
    """(kind, card) of the parts shown, in the order of the file."""
    return [("muscle", c) for c in anatomy.MUSCLES] + [("tendon", c) for c in anatomy.TENDONS] \
        + [("bone", c) for c in anatomy.BONES]


def body_models(archive: Path, parts_list: Path, cards) -> tuple[dict, np.ndarray]:
    """(shapes of the parts by name, edge of the rectus abdominis): read, drawn when the source lacks them, corrected."""
    names = [p for _, c in cards for p in c["parts"]]
    models = read_models(archive, parts_list, [n for n in names if n not in DRAWN] + [SKIN])
    for name, draw in DRAWN.items():
        models[name] = draw(models)
    models[SKIN] = without_genitals(*models[SKIN]), models[SKIN][1]
    edge = rectus_edge(models)
    for name in OPENED:
        models[name] = open_sheath(*models[name], edge)
    return models, edge


def body_part(kind: str, card: dict, name: str, models, bones, edge, rng) -> dict:
    """A part as drawn: lighter mesh, normals, fibres and share of tendon."""
    v, f = models[name]
    if name not in DRAWN:
        v = fair(v, f, 6 if kind in ("muscle", "tendon") else 2)
    dense = v
    v, f = lighter(v, f, target_triangles(name, v, f, kind))
    if kind == "skin":
        v = even_groin(v, f)
    n = normals(v, f)
    part = {"name": name, "key": card["key"], "kind": kind, "v": v, "f": f, "n": n,
            "mirror": not card["midline"] or name.startswith("right "), "u": np.zeros(len(v)),
            "t": np.zeros_like(v), "tendon": np.zeros(len(v)), "from": None, "to": None}
    if kind == "muscle":
        cloud = np.concatenate([dense, sample(*models[name], rng, 0.5)])
        part["u"], part["t"], part["tendon"], a, b = fibres(name, card, v, f, n, cloud, bones, edge)
        part["from"], part["to"] = middle(a), middle(b)
    elif kind == "tendon":
        part["tendon"][:] = 1
        part["u"] = (v[:, 2].max() - v[:, 2]) / max(np.ptp(v[:, 2]), 1e-6)
        part["t"] = unit(slope(v, f, part["u"], max(float(np.ptp(v[:, 2])), 1.0)))
    part["level"] = {"bone": 4, "tendon": 1, "skin": 0}.get(kind) or (card.get("layer", 1) if kind == "muscle" else 0)
    return part


def body_parts(cards, models, bones, edge, rng) -> tuple[list[dict], dict[int, list]]:
    """(parts as drawn, points of their surface by layer, for the light)."""
    parts, clouds = [], {}
    for kind, card in cards + [("skin", {"key": SKIN, "parts": [SKIN], "midline": True})]:
        for name in card["parts"]:
            part = body_part(kind, card, name, models, bones, edge, rng)
            parts.append(part)
            if kind == "skin":
                continue
            cloud = sample(*models[name], rng, 0.4)
            clouds.setdefault(part["level"], []).append(cloud)
            if part["mirror"]:
                clouds[part["level"]].append(cloud * [-1, 1, 1])
    return parts, clouds


def light_parts(parts: list[dict], clouds: dict[int, list]) -> None:
    """Light received by each point, written in part["ao"]."""
    lit = [p for p in parts if p["kind"] != "skin"]
    light = ambient(np.concatenate([p["v"] for p in lit]), np.concatenate([p["n"] for p in lit]),
                    np.concatenate([np.full(len(p["v"]), p["level"]) for p in lit]),
                    {k: np.concatenate(c) for k, c in clouds.items()})
    at = 0
    for p in parts:
        p["ao"] = np.ones(len(p["v"]))
        if p["kind"] != "skin":
            p["ao"] = smooth(light[at:at + len(p["v"])], adjacency(len(p["v"]), p["f"]), 2)
            if p["kind"] == "tendon":  # white and thin between two muscles: never a black line
                p["ao"] = np.maximum(p["ao"], 0.5)
            at += len(p["v"])


def write_body(parts: list[dict], cards, bones) -> None:
    """body.bin and body.json."""
    everything = page_axes(np.concatenate([p["v"] for p in parts]))
    low, size = everything.min(0), float(np.ptp(everything, axis=0).max())
    index, v0, i0 = [], 0, 0
    views, cards_by_key = {}, {card["key"]: card for _, card in cards}
    blocks = {k: [] for k in ("position", "normal", "fibre", "shade", "triangles")}
    for p in parts:
        pos = page_axes(p["v"])
        blocks["position"].append(np.round((pos - low) / size * 65535).astype("<u2"))
        blocks["normal"].append(octahedral(page_axes(p["n"])))
        blocks["fibre"].append(octahedral(page_axes(p["t"])))
        blocks["shade"].append(np.stack([np.round(np.clip(x, 0, 1) * 255).astype(np.uint8)
                                         for x in (p["ao"], p["tendon"], p["u"], np.zeros(len(pos)))], 1))
        blocks["triangles"].append(p["f"].astype("<u2"))
        centre = (pos.min(0) + pos.max(0)) / 2
        entry = {"name": p["name"], "key": p["key"], "kind": p["kind"], "mirror": bool(p["mirror"]),
                 "v": [v0, len(pos)], "i": [i0, int(p["f"].size)], "centre": centre.round(1).tolist(),
                 "radius": round(float(np.linalg.norm(pos - centre, axis=1).max()), 1)}
        for field in ("from", "to"):
            if p[field] is not None:
                entry[field] = page_axes(p[field]).round(1).tolist()
        if p["key"] not in views:  # one view for the whole card
            own = [q for q in parts if q["key"] == p["key"]]
            views[p["key"]] = best_view(own, attached(cards_by_key.get(p["key"], {}), bones))
        entry["face"] = views[p["key"]].round(3).tolist()
        index.append(entry)
        v0 += len(pos)
        i0 += int(p["f"].size)
    OUT.mkdir(exist_ok=True)
    with open(OUT / "body.bin", "wb") as out:
        for block in blocks.values():
            out.write(np.concatenate(block).tobytes())
    header = {
        "source": "BodyParts3D 3.0, © The Database Center for Life Science, licensed under CC BY 4.0",
        "changes": "right side and midline kept, meshes simplified, shading and fibres computed, "
                   "patellar ligament and plantar fascia drawn, skin without genitals (scripts/make_anatomy.py)",
        "low": low.round(3).tolist(), "size": round(size, 3), "vertices": v0, "indices": i0, "parts": index,
    }
    (OUT / "body.json").write_text(json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n",
                                   encoding="utf-8", newline="\n")


def main() -> None:
    archive, parts_list = Path(sys.argv[1]), Path(sys.argv[2])
    began = time.time()
    rng = np.random.default_rng(7)
    cards = body_cards()
    models, edge = body_models(archive, parts_list, cards)
    print(len(models), "models read", round(time.time() - began), "s")
    bones = {c["key"]: cKDTree(np.concatenate([sample(*models[p], rng, 0.25) for p in c["parts"]]))
             for c in anatomy.BONES}
    parts, clouds = body_parts(cards, models, bones, edge, rng)
    print(sum(len(p["f"]) for p in parts), "triangles", sum(len(p["v"]) for p in parts), "vertices",
          round(time.time() - began), "s")
    light_parts(parts, clouds)
    print("light computed", round(time.time() - began), "s")
    write_body(parts, cards, bones)
    print("written", (OUT / "body.bin").stat().st_size // 1024, "KB +", (OUT / "body.json").stat().st_size // 1024,
          "KB,", round(time.time() - began), "s")


if __name__ == "__main__":
    main()
