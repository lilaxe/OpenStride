"""Generates app/web/static/topo.svg: decorative contour lines of the interface background.

Each "relief" is a series of concentric closed curves, distorted by a sum
of sines to imitate a topographic map. The rendering is frozen (fixed seed): rerunning
the script only changes the file if the parameters change.

    python scripts/make_topo_texture.py
"""

import math
import random
from pathlib import Path

WIDTH, HEIGHT = 1600, 1000
OUT = Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "topo.svg"

# (centre x, centre y, max radius, number of curves)
RELIEFS = [
    (260, 180, 520, 14),
    (1250, 320, 600, 16),
    (700, 880, 480, 12),
    (1550, 950, 380, 9),
]


def contour(cx: float, cy: float, radius: float, phases: list[float], steps: int = 160) -> str:
    """Closed SVG path of a contour line around (cx, cy)."""
    points = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        wobble = (
            0.16 * math.sin(2 * t + phases[0])
            + 0.09 * math.sin(3 * t + phases[1])
            + 0.05 * math.sin(5 * t + phases[2])
        )
        r = radius * (1 + wobble)
        points.append((cx + r * math.cos(t), cy + 0.72 * r * math.sin(t)))
    head, *rest = points
    return f"M{head[0]:.1f} {head[1]:.1f}" + "".join(f"L{x:.1f} {y:.1f}" for x, y in rest) + "Z"


def main() -> None:
    rng = random.Random(7)
    paths = []
    for cx, cy, max_r, count in RELIEFS:
        base = [rng.uniform(0, 2 * math.pi) for _ in range(3)]
        for k in range(1, count + 1):
            # phases drift gently from one curve to the next: organic relief
            phases = [p + 0.08 * k * (j + 1) for j, p in enumerate(base)]
            paths.append(contour(cx, cy, max_r * k / count, phases))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        'preserveAspectRatio="xMidYMid slice">'
        '<g fill="none" stroke="#c6f24e" stroke-width="1">'
        + "".join(f'<path d="{d}"/>' for d in paths)
        + "</g></svg>\n"
    )
    OUT.write_text(svg, encoding="utf-8")
    print(f"{OUT} ({len(paths)} curves, {len(svg) // 1024} KB)")


if __name__ == "__main__":
    main()
