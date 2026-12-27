"""Warnings of the plan reduced to one line (plan_warnings.js), run with Node.js."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "app" / "web" / "static" / "plan_warnings.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")

# just enough of a page for planRenderAdvice: nodes with children, classes and a click
PAGE = """
const kept = {}, localStorage = { getItem: (k) => kept[k] ?? null, setItem: (k, v) => { kept[k] = v; } };
const el = (tag, cls = "", text = "") => {
  const n = { tag, text, children: [], attributes: {}, classes: new Set((cls || "").split(" ")), append(...x) { n.children.push(...x); }, appendChild(x) { n.children.push(x); },
    replaceChildren() { n.children = []; }, setAttribute(k, v) { n.attributes[k] = v; }, addEventListener(_, f) { n.click = f; } };
  n.classList = { toggle: (c, on) => (on ? n.classes.add(c) : n.classes.delete(c)) };
  return n;
};
const box = el("div"), document = { getElementById: () => box };
const textIcon = () => el("svg"), helpLink = () => el("a"), adviceRow = () => el("div");
let items; const planWarnings = () => items;
const draw = (...levels) => { items = levels.map((level) => ({ level })); planRenderAdvice({}); const [head, body] = box.children; const [toggle] = head.children;
  return { toggle, state: () => [!body.hidden, box.classes.has("is-warn"), toggle.children[1].text] }; };
"""


def _run(steps: str):
    source = SOURCE.read_text(encoding="utf-8")
    parts = re.findall(r"^const PLAN_ADVICE_FOLD_KEY.*?$", source, re.M)
    parts += [re.search(rf"^function {name}\(.*?\n}}\n", source, re.S | re.M)[0] for name in ("planFolded", "planKeepFolded", "planRenderAdvice")]
    done = subprocess.run(["node", "-"], input="\n".join([PAGE, *parts, steps]), capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_warnings_closed_without_amber():
    """Two warnings to check: closed at first, their number written, no amber. Opened by a click, the frame is amber; closed
    again and drawn again, it stays closed."""
    closed, opened, again = _run("""const a = draw("warn", "warn"), first = a.state(); a.toggle.click(); const second = a.state(); a.toggle.click();
        console.log(JSON.stringify([first, second, draw("warn").state()]));""")
    assert closed == [False, False, "2 to check"]
    assert opened == [True, True, "2 to check"]
    assert again == [False, False, "1 to check"]


def test_urgent_warning_opens_until_closed():
    """A warning to act on opens the list at first; once closed by the runner, it stays closed and its number stays written."""
    first, after = _run("""const a = draw("alert", "info"), first = a.state(); a.toggle.click();
        console.log(JSON.stringify([first, draw("alert", "info").state()]));""")
    assert first == [True, True, "1 to act on · 1 note"]
    assert after == [False, False, "1 to act on · 1 note"]
