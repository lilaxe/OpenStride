"""Tabs opened after a change of theme (tabs.js), run with Node.js."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "app" / "web" / "static" / "tabs.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

PAGE = """
const log = [], hidden = new Set();
const document = { getElementById: () => ({ classList: { add: (c) => hidden.add(c), remove: (c) => hidden.delete(c) } }) };
const apiReplay = async (draw) => { log.push(`from memory, hidden: ${hidden.has("is-repainting")}`); await draw(); };
const TAB_RELOADERS = { plan: async () => { log.push("plan drawn"); if (broken) throw new Error("no answer"); } };
const tabLoad = (tab) => log.push(`${tab} loaded, hidden: ${hidden.has("is-repainting")}`);
let currentTab = "dashboard", broken = false;
"""


def _run(steps: str):
    source = SOURCE.read_text(encoding="utf-8")
    parts = [re.search(r"^const tabsSeen = .*?^const TAB_REPAINT_MS.*?$", source, re.S | re.M)[0],
             *(re.search(rf"^(?:async )?function {name}\(.*?\n}}\n", source, re.S | re.M)[0] for name in ("tabsThemeChanged", "tabRepaint"))]
    script = "\n".join([PAGE, *parts, "(async () => {", steps, "process.exit(0); })();"])
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_only_hidden_tabs_already_drawn_are_repainted():
    """Theme changed: the tabs drawn before are redrawn at their next display, not the open one nor the map, which follow it."""
    assert _run("""["dashboard", "plan", "map"].forEach((t) => tabsSeen.add(t)); tabsThemeChanged();
        console.log(JSON.stringify([...tabsToRepaint]));""") == ["plan"]


@pytest.mark.parametrize("broken", ["false", "true"])
def test_old_colours_stay_out_of_sight(broken):
    """The tab is hidden while it is redrawn from memory, then shown and loaded as usual, also when the redraw fails."""
    log = _run(f"""currentTab = "plan"; broken = {broken}; await tabRepaint("plan"); console.log(JSON.stringify(log));""")
    assert log == ["from memory, hidden: true", "plan drawn", "plan loaded, hidden: false"]
