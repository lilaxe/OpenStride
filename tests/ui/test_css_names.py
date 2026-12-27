"""One class, one thing: the style sheets are all loaded on the same page, so a name taken again by another sheet changes
the blocks that already had it (the map of the passport once sent the stages of Help › Plan out of the window)."""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
# same element: its base in style.css, its place on the Overview tab in overview.css
SHARED = {".kpi-value", ".period-range", ".trend-line"}


def _own_classes(sheet: Path) -> set[str]:
    """Classes the sheet styles on their own (".card"), not inside another one (".map-card .card")."""
    text = re.sub(r"/\*.*?\*/", "", sheet.read_text(encoding="utf-8"), flags=re.S)
    while re.search(r"\([^(){}]*\)(?=[^{}]*\{)", text):  # commas inside :is(...) do not separate two selectors
        text = re.sub(r"\([^(){}]*\)(?=[^{}]*\{)", "", text)
    return {part.strip() for selector in re.findall(r"([^{}]+)\{", text) for part in selector.split(",")
            if re.fullmatch(r"\s*\.[\w-]+\s*", part)}


def test_no_class_is_defined_by_two_style_sheets():
    """A new sheet does not restyle a class of another one."""
    owner, twice = {}, []
    for sheet in sorted(STATIC.glob("*.css")):
        for name in sorted(_own_classes(sheet) - SHARED):
            if name in owner:
                twice.append(f"{name}: {owner[name]} and {sheet.name}")
            owner[name] = sheet.name
    assert not twice, "\n".join(twice)
