"""Generates the drawings of the interface background made of dots or profiles, in app/web/static/:

- relief.svg: hills drawn by dots, bigger along their contour lines;
- waves.svg: swell of dots seen at an angle, bigger on the crests;
- ridges.svg: elevation profiles one behind the other, a front one hiding those behind it.

Used as masks (colors.js, BACKGROUNDS): only their shape counts, the colour comes from the theme. Each drawing repeats
downwards without a seam. Rendering frozen (fixed seed): rerunning the script only changes the files if the parameters
change. Contour lines: make_topo_texture.py; athletics track: make_track_texture.py.

    python scripts/make_backgrounds.py
"""

import math
import random
from pathlib import Path

WIDTH, HEIGHT = 1600, 1000
OUT = Path(__file__).resolve().parents[1] / "app" / "web" / "static"
TURN = 2 * math.pi

# (centre x, centre y, radius, height) of the hills of relief.svg
HILLS = [(260, 210, 300, 1.0), (1240, 330, 360, 1.15), (720, 800, 310, 0.95), (1540, 930, 220, 0.7), (40, 760, 200, 0.6)]


def write(name: str, body: str) -> None:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
           f'preserveAspectRatio="xMidYMid slice">{body}</svg>\n')
    (OUT / name).write_text(svg, encoding="utf-8")
    print(f"{name}: {len(svg) // 1024} KB")


def dots(points: list[tuple[float, float, float]]) -> str:
    """Round dots (x, y, diameter), one path per diameter (rounded to 0.2)."""
    by_size: dict[float, list[str]] = {}
    for x, y, size in points:
        by_size.setdefault(round(size * 5) / 5, []).append(f"M{x:.4g} {y:.4g}h0")
    return ('<g stroke="#000" stroke-linecap="round" fill="none">'
            + "".join(f'<path stroke-width="{size:g}" d="{"".join(path)}"/>' for size, path in sorted(by_size.items()) if size)
            + "</g>")


def relief() -> str:
    """Staggered grid: the diameter follows the height of the hills, in bands like contour lines."""
    step, bands = 14, 5.0
    row_height = HEIGHT / round(HEIGHT / (step * math.sqrt(3) / 2) / 2) / 2  # even number of rows: no seam
    points = []
    for row in range(round(HEIGHT / row_height)):
        y = (row + 0.5) * row_height
        for col in range(WIDTH // step + 1):
            x = (col + (0.5 if row % 2 else 0)) * step
            height = 0.0
            for cx, cy, radius, top in HILLS:
                dy = min(abs(y - cy), HEIGHT - abs(y - cy))
                angle = math.atan2(dy, x - cx)
                reach = radius * (1 + 0.16 * math.sin(2 * angle + cx) + 0.09 * math.sin(3 * angle + cy))
                height += top * math.exp(-((x - cx) ** 2 + (dy / 0.8) ** 2) / reach ** 2)
            band = 0.5 + 0.5 * math.cos(TURN * bands * height)
            points.append((x, y, min(1.0, height * 1.6) * (1.0 + 5.2 * band ** 2) if height > 0.06 else 0.0))
    return dots(points)


def waves() -> str:
    """Rows of dots lifted by a swell (sum of periodic waves), in parallel projection."""
    rows, columns = 60, 120
    points = []
    for row in range(rows):
        for col in range(columns + 1):
            u, v = col / columns, row / rows
            swell = (0.55 * math.sin(TURN * (1.5 * u + 2 * v)) + 0.3 * math.sin(TURN * (2.6 * u - 3 * v) + 1.3)
                     + 0.15 * math.sin(TURN * (4.1 * u + 1 * v) + 0.4))
            points.append((u * WIDTH, (v * HEIGHT - 30 * swell) % HEIGHT, 1.0 + 5.4 * max(0.0, 0.5 + 0.5 * swell) ** 2))
    return dots(points)


def ridges() -> str:
    """Profiles from front to back: the part of a profile lower than the ones in front of it is not drawn."""
    rng = random.Random(11)
    lines, step = 50, 8
    peaks = [[(rng.uniform(-0.05, 1.05), rng.uniform(0.012, 0.05), rng.uniform(8, 58)) for _ in range(12)] for _ in range(lines)]
    xs = range(0, WIDTH + step, step)

    def profile(line: int) -> list[float]:
        return [sum(h * math.exp(-(((x / WIDTH - c) / w) ** 2)) for c, w, h in peaks[line % lines])
                + 1.5 * math.sin(TURN * (x / 210 + line * 0.37)) for x in xs]

    skyline = [math.inf] * len(xs)
    drawn = ""
    for line in range(2 * lines - 1, -1, -1):  # two tiles: the front one hides the bottom of the one drawn
        base = (line + 1) * HEIGHT / lines
        last = None  # height of the point before, None when it was hidden
        for i, (x, up) in enumerate(zip(xs, profile(line))):
            y = round(base - up)
            seen = y < skyline[i]
            if seen and line < lines:
                drawn += f"M{x} {y}" if last is None else f"l{step} {y - last}"
            skyline[i] = min(skyline[i], y)
            last = y if seen else None
    # a profile above the top of the tile belongs to the bottom of the previous one
    return ('<g fill="none" stroke="#000" stroke-width="1.2"><path id="r" d="' + drawn + f'"/><use href="#r" y="{HEIGHT}"/></g>')


def main() -> None:
    write("relief.svg", relief())
    write("waves.svg", waves())
    write("ridges.svg", ridges())


if __name__ == "__main__":
    main()
