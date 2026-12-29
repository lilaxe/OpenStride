"""Scroll smoothness of the longest page (Help > Plan, every block open) in a headless Chrome.

Guards against a repaint at every scroll step: the page background (halos) used to be a fixed body background,
which dropped frames under the blurred cards. The drawing now moves at half speed on a CSS scroll timeline.
The 95th percentile of the frame time must stay below the bound: ~18 ms (60 images/s) measured, ~35 ms with the
old fixed background. Skipped without Chrome / Edge (or the CHROME_PATH variable), `websockets` or the
application environment (requirements.txt).
"""

import asyncio
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy", reason="the application environment (requirements.txt) is needed")
websockets = pytest.importorskip("websockets", reason="installed with uvicorn[standard]")
pytestmark = pytest.mark.skipif("PYTEST_XDIST_WORKER" in os.environ, reason="a measure of time: run alone, -n0")

ROOT = Path(__file__).resolve().parents[2]
DEMO_DB = ROOT / "private" / "demo" / "trainingapp.db"
P95_BOUND_MS = 26.0  # measured ~18.4 ms (a frame every 1/60 s); ~35 ms with a repaint at each scroll step
RUNS = 5  # the mean of the runs: an old fixed background drops frames in most runs, not in every run

SCROLL_JS = """new Promise(res => {
  const el = document.scrollingElement, frames = [];
  let last = performance.now(), y = 0; const start = last;
  el.scrollTop = 0;
  function step(t) {
    frames.push(t - last); last = t; y += 40; el.scrollTop = y;
    if (t - start < 3000 && y < el.scrollHeight - 1000) requestAnimationFrame(step);
    else { frames.shift(); frames.sort((a, b) => a - b);
      res(JSON.stringify({n: frames.length, p95: frames[Math.floor(frames.length * 0.95)], height: el.scrollHeight})); }
  }
  requestAnimationFrame(step);
})"""


def _chrome() -> str | None:
    candidates = [os.environ.get("CHROME_PATH"), shutil.which("chrome"), shutil.which("google-chrome"),
                  shutil.which("chromium"), shutil.which("msedge"),
                  r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
                  r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
    return next((c for c in candidates if c and Path(c).exists()), None)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, timeout: float = 30) -> bytes:
    end = time.time() + timeout
    while time.time() < end:
        try:
            return urllib.request.urlopen(url, timeout=2).read()
        except OSError:
            time.sleep(0.3)
    raise TimeoutError(url)


async def _measure(ws_url: str, app_url: str, mode: str) -> list[dict]:
    async with websockets.connect(ws_url, max_size=None) as ws:
        counter = 0

        async def call(method, **params):
            nonlocal counter
            counter += 1
            await ws.send(json.dumps({"id": counter, "method": method, "params": params}))
            while True:
                reply = json.loads(await ws.recv())
                if reply.get("id") == counter:
                    return reply.get("result")

        async def run(expression):
            result = await call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
            return result.get("result", {}).get("value")

        await call("Page.enable")
        await call("Emulation.setDeviceMetricsOverride", width=1300, height=1000, deviceScaleFactor=1, mobile=False)
        await call("Page.navigate", url=app_url)

        async def until(condition, what, timeout=20):
            end = time.time() + timeout
            while time.time() < end:
                if await run(condition):
                    return
                await asyncio.sleep(0.3)
            raise TimeoutError(what)

        await until("!!document.querySelector('.tab-btn[data-tab=\"info\"]') && document.readyState === 'complete'", "page")
        await asyncio.sleep(2)  # the first requests of the page finish
        await run(f"applyMode({json.dumps(mode)})")
        await run("document.querySelector('.tab-btn[data-tab=\"info\"]').click()")
        await until("!!document.getElementById('help-plan-pipeline')", "help page")
        await run("document.getElementById('help-plan-pipeline').closest('details').open = true;"
                  "document.querySelectorAll('.pp-stage, .pp-block').forEach(d => d.open = true)")
        await until("document.scrollingElement.scrollHeight > 5000", "Help > Plan content")
        await asyncio.sleep(1)
        if mode == "liquid-dark":
            # Measure the large panel with its lens active, not the opaque accessibility fallback.
            if await run("matchMedia('(prefers-reduced-transparency: reduce), (forced-colors: active)').matches"):
                pytest.skip("transparency disabled by the system")
            assert await run("getComputedStyle(document.querySelector('.help-page')).backdropFilter.includes('#liquid-')")
        runs = []
        for _ in range(RUNS):
            await asyncio.sleep(0.5)
            runs.append(json.loads(await run(SCROLL_JS)))
        return runs


@pytest.mark.parametrize("mode", ["paper", "liquid-dark"])
def test_help_plan_scroll_is_smooth(tmp_path, mode):
    """Scrolling Help > Plan in Light paper and Liquid Glass Dark keeps the 95th percentile of frame times under 26 ms in headless Chrome."""
    chrome = _chrome()
    if chrome is None:
        pytest.skip("no Chrome / Edge found (set CHROME_PATH)")
    if not DEMO_DB.exists():
        pytest.skip("demo database missing (private/demo/trainingapp.db)")
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(DEMO_DB, data / "trainingapp.db")
    app_port, debug_port = _free_port(), _free_port()
    env = {**os.environ, "OPENSTRIDE_DATA_DIR": str(data), "ACTIVITY_SOURCE": "garmin", "PYTHONPATH": str(ROOT)}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(app_port)], cwd=ROOT,
                              env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = None
    try:
        _wait(f"http://127.0.0.1:{app_port}/")
        browser = subprocess.Popen([chrome, "--headless=new", "--enable-gpu-rasterization", f"--remote-debugging-port={debug_port}",
                                    "--remote-allow-origins=*", "--window-size=1300,1000",
                                    "--disable-extensions",  # An interrupted Acrobat install can leave 50 MB in Temp.
                                    f"--user-data-dir={tmp_path / 'chrome'}", "about:blank"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tabs = json.loads(_wait(f"http://127.0.0.1:{debug_port}/json"))
        runs = asyncio.run(_measure(tabs[0]["webSocketDebuggerUrl"], f"http://127.0.0.1:{app_port}/", mode))
    finally:
        for process in (browser, server):
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
    assert min(r["height"] for r in runs) > 5000, f"the Help > Plan page is too short to measure: {runs}"
    assert min(r["n"] for r in runs) > 60, f"too few frames measured: {runs}"
    p95 = statistics.mean(r["p95"] for r in runs)
    assert p95 < P95_BOUND_MS, f"scroll drops frames: p95 {p95:.1f} ms (bound {P95_BOUND_MS} ms) over {runs}"
