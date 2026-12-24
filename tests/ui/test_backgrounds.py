"""Backgrounds of the theme menu (colors.js, BACKGROUNDS): drawings behind the cards, used as masks."""

import re

from app.config import BASE_DIR
from scripts import make_backgrounds

STATIC = BASE_DIR / "app" / "web" / "static"
SOURCE = (STATIC / "colors.js").read_text(encoding="utf-8")
BACKGROUNDS = SOURCE.split("const BACKGROUNDS = {")[1].split("\n};")[0]


def test_every_background_has_its_drawing_and_its_icon():
    """The files named in the menu exist, and each entry has its line icon."""
    keys = re.findall(r"^  (\w+): \{", BACKGROUNDS, re.M)
    icons = (STATIC / "icons.js").read_text(encoding="utf-8")
    assert {"topo", "none"} <= set(keys)
    assert not [f for f in re.findall(r'pageDrawing\("([^"]+)"\)', BACKGROUNDS) if not (STATIC / f).is_file()]
    assert not [k for k in keys if not re.search(rf"^  {k}: '<", icons, re.M)]


def test_drawings_are_those_of_the_script(monkeypatch):
    """The drawings are frozen: the script gives the files of the repository."""
    drawn = {}
    monkeypatch.setattr(make_backgrounds, "write", lambda name, body: drawn.update({name: body}))
    make_backgrounds.main()
    assert set(drawn) == {"relief.svg", "waves.svg", "ridges.svg"}
    for name, body in drawn.items():
        assert body in (STATIC / name).read_text(encoding="utf-8"), name
