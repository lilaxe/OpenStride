"""Names coming from a source or an imported file (activities, races) are never written as HTML: inside an HTML
template (a line with a tag) or a Leaflet tooltip they go through escHtml (format.js); elsewhere textContent."""

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
RAW_NAME = re.compile(r"\$\{\s*(?!escHtml\()[\w.?]*\bname\b[^}]*\}")


@pytest.mark.parametrize("script", sorted(p.name for p in STATIC.glob("*.js")))
def test_no_raw_name_in_html(script):
    """No `${x.name}` on a line that builds HTML (holds a tag) or a Leaflet tooltip, unless escaped."""
    bad = []
    for n, line in enumerate((STATIC / script).read_text(encoding="utf-8").splitlines(), 1):
        if ("<" in line and ">" in line or "bindTooltip" in line) and RAW_NAME.search(line):
            bad.append(f"{script}:{n}: {line.strip()[:120]}")
    assert not bad, "\n".join(bad)
