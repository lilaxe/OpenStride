"""Draw the application icon: a running track (dark green outer lane, light green inner lane) with an
arrow on the top straight, on a white square with rounded corners.

Writes assets/icons/openstride.ico (16 to 256 px, used by the desktop shortcut, see
install/windows/create_shortcut.py, and by the window) and assets/icons/openstride.png (256 px). Drawn at 4x then reduced
(anti-aliasing).

Usage: .venv/Scripts/python scripts/make_icons.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets" / "icons"
S = 1024  # drawing size (4x the largest icon size)
BG = (255, 255, 255, 255)
DARK = (58, 92, 62, 255)  # outer lane
LIGHT = (92, 143, 92, 255)  # inner lane
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 16, S - 16, S - 16), radius=210, fill=BG)
    # stadium shapes stacked from the outside in: dark lane, white gap, light lane, white infield
    left, right, top, bottom = 140, S - 140, 272, S - 272
    for inset, colour in ((0, DARK), (70, BG), (112, LIGHT), (172, BG)):
        box = (left + inset, top + inset, right - inset, bottom - inset)
        d.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=colour)
    # arrow on the top straight, pointing right, white outline so it reads over the lane
    cx, cy, h = S / 2 + 40, top + 35, 76
    d.polygon([(cx - h, cy - h), (cx + h * 1.15, cy), (cx - h, cy + h)], fill=DARK, outline=BG, width=20)
    return img


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    icon = draw().resize((256, 256), Image.LANCZOS)
    icon.save(OUT / "openstride.png")
    icon.save(OUT / "openstride.ico", sizes=ICO_SIZES)
    print(f"Icon written to {OUT}")


if __name__ == "__main__":
    main()
