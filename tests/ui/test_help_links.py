"""Links from the interface to the Help (help_links.js, data-help): each one opens an existing passage."""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
HELP = INDEX[INDEX.index('class="card help-page"'):]


def test_every_help_link_has_its_passage():
    """Each data-help of the page and each id given to helpOn / helpLink / helpOpen exists once, inside the Help tab."""
    ids = set(re.findall(r'data-help="([\w-]+)"', INDEX))
    for path in STATIC.glob("*.js"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"help(On|Link|Open)\(", line) or line.rstrip().endswith('"));'):
                ids |= set(re.findall(r'"((?:help|pp)-[\w-]+)"\)', line))
    # passages given to a function that builds a bubble: last value of a line
    for name in ("note_tips.js", "tuning.js"):
        ids |= set(re.findall(r'"((?:help|pp)-[\w-]+)"[\])]', (STATIC / name).read_text(encoding="utf-8")))
    assert len(ids) >= 25
    for name in sorted(ids):
        assert HELP.count(f'id="{name}"') == 1, name
