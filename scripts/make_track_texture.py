"""Generates app/web/static/track.svg: lane lines of an athletics track seen in
perspective, decorative background of the interface (same spirit as the contour lines of topo.svg,
but evoking running).

400 m track with real proportions (straights 84.39 m, inner radius 36.5 m, lanes of
1.22 m) laid on the ground and viewed by a camera placed near a bend, slightly above: the
lanes widen and the lines thicken as they get closer, narrow and
fade in the distance. Radial mask: the lines fade towards the edges.
Frozen rendering: rerunning the script only changes the file if the parameters change.

    python scripts/make_track_texture.py
"""

import math
from pathlib import Path

WIDTH, HEIGHT = 1600, 1000
OUT = Path(__file__).resolve().parents[1] / "app" / "web" / "static" / "track.svg"

STRAIGHT_M, RADIUS_M, LANE_M, LANES = 84.39, 36.5, 1.22, 8
EXTRA_LINES, EXTRA_GAP_M = 3, 1.8  # lines beyond the track, paler and paler

# Camera (metres, degrees): ground position (x, z), height, viewing direction, tilt
CAM_X, CAM_Z, CAM_H = 95.0, -10.0, 6.0
YAW = -48.0  # 0: looking towards +z; -90: towards -x
PITCH = 12.0  # looking down
FOCAL = 1000.0  # px
CENTER_X, CENTER_Y = 700, 300  # optical centre (px)
# image rotated by a half turn: near lanes at the top right, left bend receding downwards
FLIP_Y = True
NEAR = 1.0  # m: closer points ignored

BASE_WIDTH = 30.0  # thickness (px) of a line 1 m from the camera, ∝ 1 / distance
MIN_W, MAX_W = 0.5, 6.0
STEPS = 1200  # points per line


def stadium_points(r: float, n: int = STEPS) -> list[tuple[float, float]]:
    """Ground points (x, z) of a lane line of radius `r`, bends centred at x = ±straight / 2."""
    half = STRAIGHT_M / 2
    perim = 4 * half + 2 * math.pi * r
    pts = []
    for i in range(n + 1):
        s = perim * i / n
        if s < 2 * half:  # bottom straight, from left to right
            pts.append((-half + s, -r))
            continue
        s -= 2 * half
        if s < math.pi * r:  # right bend
            a = -math.pi / 2 + s / r
            pts.append((half + r * math.cos(a), r * math.sin(a)))
            continue
        s -= math.pi * r
        if s < 2 * half:  # top straight, from right to left
            pts.append((half - s, r))
            continue
        s -= 2 * half
        a = math.pi / 2 + s / r  # left bend
        pts.append((-half + r * math.cos(a), r * math.sin(a)))
    return pts


def project(x: float, z: float) -> tuple[float, float, float] | None:
    """(screen x, screen y, depth) of a ground point, or None behind the camera."""
    dx, dz, dy = x - CAM_X, z - CAM_Z, -CAM_H
    yaw, pitch = math.radians(YAW), math.radians(PITCH)
    right = dx * math.cos(yaw) - dz * math.sin(yaw)
    fwd = dx * math.sin(yaw) + dz * math.cos(yaw)
    up = dy * math.cos(pitch) + fwd * math.sin(pitch)
    depth = -dy * math.sin(pitch) + fwd * math.cos(pitch)
    if depth < NEAR:
        return None
    return CENTER_X + FOCAL * right / depth, CENTER_Y - FOCAL * up / depth, depth


def line_segments(r: float, opacity: float) -> list[str]:
    """Projected line in segments of decreasing thickness with distance (perspective)."""
    out: list[str] = []
    run: list[tuple[float, float]] = []
    run_w = None
    margin = 400

    def flush() -> None:
        if len(run) > 1:
            d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in run)
            out.append(f'<path d="{d}" stroke-width="{run_w:.2f}" stroke-opacity="{opacity:.2f}"/>')

    for x, z in stadium_points(r):
        p = project(x, z)
        if not (p and -margin < p[0] < WIDTH + margin and -margin < p[1] < HEIGHT + margin):
            flush()
            run, run_w = [], None
            continue
        w = round(min(max(BASE_WIDTH / p[2], MIN_W), MAX_W) * 4) / 4  # steps of 0.25 px
        if run_w is not None and w != run_w:
            run.append((p[0], p[1]))
            flush()
            run = [run[-1]]
        run_w = w
        run.append((p[0], p[1]))
    flush()
    return out


def main() -> None:
    paths: list[str] = []
    for i in range(LANES + 1):
        paths += line_segments(RADIUS_M + i * LANE_M, 1.0 - 0.03 * i)
    for k in range(1, EXTRA_LINES + 1):
        paths += line_segments(RADIUS_M + LANES * LANE_M + k * EXTRA_GAP_M, max(0.15, 0.55 - 0.13 * k))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        'preserveAspectRatio="xMidYMid slice">'
        '<defs><radialGradient id="f" cx="55%" cy="40%" r="72%">'
        '<stop offset="0" stop-color="#fff"/><stop offset="0.6" stop-color="#fff" stop-opacity="0.8"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
        f'<mask id="m"><rect width="{WIDTH}" height="{HEIGHT}" fill="url(#f)"/></mask></defs>'
        '<g mask="url(#m)" fill="none" stroke="#c6f24e" stroke-linecap="round">'
        + (f'<g transform="translate({WIDTH} {HEIGHT}) scale(-1 -1)">' if FLIP_Y else "<g>")
        + "".join(paths)
        + "</g></g></svg>\n"
    )
    OUT.write_text(svg, encoding="utf-8")
    print(f"{OUT} ({len(paths)} segments, {len(svg) // 1024} KB)")


if __name__ == "__main__":
    main()
