"""Round the corners of the README screenshots (screen/*.png), in place.

GitHub ignores CSS in a README, so the corners are cut in the images themselves (transparent pixels).
Run after retaking screenshots; running it twice changes nothing. The title images are left as they are.

Usage: python scripts/round_screens.py [radius_px]   (default 28 px on a 1440 px wide capture)
"""

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

SCREEN_DIR = Path(__file__).resolve().parent.parent / "screen"
SKIP = ("title_",)
SUPERSAMPLE = 4  # mask drawn 4x larger then reduced: smooth edge


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    w, h = size
    big = Image.new("L", (w * SUPERSAMPLE, h * SUPERSAMPLE), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * SUPERSAMPLE, fill=255)
    return big.resize(size, Image.Resampling.LANCZOS)


def round_corners(path: Path, radius: int) -> bool:
    """Rounds one image; False if it was already rounded the same way."""
    image = Image.open(path).convert("RGBA")
    mask = rounded_mask(image.size, radius)
    alpha = ImageChops.darker(image.getchannel("A"), mask)  # min: a second run changes nothing
    if alpha.tobytes() == image.getchannel("A").tobytes():
        return False
    image.putalpha(alpha)
    image.save(path, optimize=True)
    return True


if __name__ == "__main__":
    radius = int(sys.argv[1]) if len(sys.argv) > 1 else 28
    for path in sorted(SCREEN_DIR.glob("*.png")):
        if path.name.startswith(SKIP):
            continue
        print(f"{path.name}: {'rounded' if round_corners(path, radius) else 'unchanged'}")
