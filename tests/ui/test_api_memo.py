"""Answers replayed when the colour set changes (api_memo.js), run with Node.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def _run(steps):
    """Requests that reached the server, and the values pushed in `out`, after `steps`."""
    code = """
const sent = [], out = [];
let n = 0;
globalThis.fetch = async (url, init) => {
  sent.push(`${init?.method || "GET"} ${url}`);
  return new Response(JSON.stringify(++n), { headers: { "Content-Type": "application/json" } });
};
""" + (STATIC / "api_memo.js").read_text(encoding="utf-8") + """
const get = async (url) => (await fetch(url)).json();
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
(async () => {
""" + steps + """
  console.log(JSON.stringify({ sent, out }));
})();"""
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


def test_colour_change_sends_no_request():
    """A redraw reads the answers on screen; a normal load afterwards asks the server again."""
    got = _run("""
  await get("/api/a"); await settle();
  await apiReplay(async () => out.push(await get("/api/a"), await get("/api/a")));
  out.push(await get("/api/a"));""")
    assert got == {"sent": ["GET /api/a", "GET /api/a"], "out": [1, 1, 2]}


def test_a_write_forgets_the_answers():
    """After a change of the data, a redraw reads the new values."""
    got = _run("""
  await get("/api/a"); await settle();
  await fetch("/api/b", { method: "PUT" });
  await apiReplay(async () => out.push(await get("/api/a")));""")
    assert got == {"sent": ["GET /api/a", "PUT /api/b", "GET /api/a"], "out": [3]}


def test_a_preview_keeps_the_answers():
    """A preview stores nothing on the server: a redraw after it asks nothing again."""
    got = _run("""
  await get("/api/a"); await settle();
  await fetch("/api/workouts/preview?vo2=53", { method: "POST" });
  await apiReplay(async () => out.push(await get("/api/a")));""")
    assert got == {"sent": ["GET /api/a", "POST /api/workouts/preview?vo2=53"], "out": [1]}


def test_answer_asked_before_a_write_is_not_kept():
    """A slow answer that arrives after a write is not replayed."""
    got = _run("""
  const slow = get("/api/a");
  await fetch("/api/b", { method: "DELETE" });
  await slow; await settle();
  await apiReplay(async () => out.push(await get("/api/a")));""")
    assert got["sent"][-1] == "GET /api/a" and got["out"] == [3]


def test_page_needs_no_remote_file_to_start():
    """Scripts and style sheets of the page are served by the application (first start offline), the request memory
    before the other scripts."""
    import re

    page = (STATIC / "index.html").read_text(encoding="utf-8")
    files = re.findall(r'<script src="([^"]+)"', page) + re.findall(r'<link rel="stylesheet" href="([^"]+)"', page)
    assert files and all(f.startswith("/static/") and (STATIC / f[8:]).is_file() for f in files)
    scripts = re.findall(r'<script src="/static/([^"]+)"', page)
    calls = [f for f in scripts if not f.startswith("vendor/") and " fetch(" in (STATIC / f).read_text(encoding="utf-8")]
    assert calls and scripts.index("api_memo.js") < scripts.index(calls[0])
