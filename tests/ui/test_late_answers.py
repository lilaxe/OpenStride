"""Answers of the server that come late or fail, and local days, in the interface (run with Node.js)."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "app" / "web" / "static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def _function(file: str, name: str) -> str:
    return re.search(rf"^(async )?function {name}\(.*?\n}}\n", (STATIC / file).read_text(encoding="utf-8"), re.S | re.M)[0]


def _run(code: str, **env):
    done = subprocess.run(["node", "-"], input=f"(async () => {{\n{code}\nconsole.log(JSON.stringify(out));\n}})();", capture_output=True,
                          text=True, encoding="utf-8", timeout=30, env={**os.environ, **env})
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout)


# Analysis with its drawings replaced by a list of the periods drawn; `answers`: one function per request.
COACH = """
let coachLoadedWeeks = null, coachRequestId = 0, coachWeeks = 12, chatPromptStale = false;
const drawn = [], asked = [], answers = [];
const document = { getElementById: () => ({}) };
const fetch = (url) => { asked.push(url); return new Promise((done) => answers.push((ok, body) => done({ ok, status: ok ? 200 : 503, json: async () => body }))); };
const loadCoachModes = async () => [], renderCoachMode = () => {}, renderTrainingStatus = (status) => drawn.push(status);
for (const name of ["loadLlmModels", "physioRender", "renderStatusTimeline", "renderDistribution", "renderTrainingLoad", "renderRunningTolerance",
  "renderCombinedLoad", "loadFormCurve", "renderReadiness", "loadDetectedRaces", "loadRacePrediction", "renderEnvironment", "loadCoachAI"]) globalThis[name] = () => {};
"""


def test_analysis_draws_the_period_of_the_slider():
    """12 weeks, 40, then 12 again: the answer of the 40 weeks comes last and is not drawn."""
    assert _run(COACH + _function("coach.js", "loadCoach") + """
      const calls = [12, 40, 12].map((weeks) => { coachWeeks = weeks; return loadCoach(); });
      answers[0](true, { training_status: "12 first" }); answers[2](true, { training_status: "12 last" });
      await Promise.all([calls[0], calls[2]]);
      answers[1](true, { training_status: "40" }); await calls[1];
      const out = [drawn, coachLoadedWeeks];""") == [["12 last"], 12]


def test_analysis_asks_again_after_an_error():
    """An answer in error (503) is not taken for a loaded period: the next display asks again and draws."""
    assert _run(COACH + _function("coach.js", "loadCoach") + """
      const first = loadCoach().catch((e) => e.message); answers[0](false, { detail: "busy" });
      const message = await first;
      const second = loadCoach(); answers[1](true, { training_status: "ok" }); await second;
      const out = [message, asked.length, drawn];""") == ["analysis unavailable (503)", 2, ["ok"]]


@pytest.mark.parametrize("zone", ["Europe/Paris", "UTC", "America/New_York"])
def test_missed_workouts_are_counted_over_seven_days(zone):
    """Missed on the 16, 17, 18 and 22, read on the 25: two in the last 7 days (18 to 24), in every time zone."""
    assert _run(_function("performance.js", "isoDate") + _function("plan_status.js", "planMissedRuns") + """
      const days = Array.from({ length: 14 }, (_, i) => ({ date: `2026-12-${14 + i}`, done: [], sessions: [16, 17, 18, 22].includes(14 + i) ? [{ kind: "E" }] : [] }));
      const weeks = [{ monday: "2026-12-14", days: days.slice(0, 7) }, { monday: "2026-12-21", days: days.slice(7) }];
      const out = planMissedRuns({ today: "2026-12-25", plan: { weeks } }).recent;""", TZ=zone) == 2


@pytest.mark.parametrize("status, said", [(500, True), (404, False), (200, False)])
def test_race_left_in_calendar_is_said(status, said):
    """Plan deleted with its race: a refused deletion of the race is told; a race already gone is not an error."""
    out = _run(f"const status = {status};" + """
      const messages = [], document = { getElementById: () => ({ selectedOptions: [{ text: "My plan" }] }) };
      const planSavedId = () => "3", planOwnRace = async () => ({ id: 8, name: "City race" }), appConfirm = async () => "other";
      const planRun = (label, task) => task(), planSetSavedId = () => {}, planLoadSavedList = async () => {}, planFetchCurrent = async () => ({});
      const planStatusMessage = (text) => messages.push(text);
      const fetch = async (url) => url.includes("events") ? { ok: status < 300, status } : { ok: true, status: 200 };
      """ + _function("plan.js", "planDelete") + "await planDelete(); const out = messages;")
    assert [("City race is still in Calendar" in m) for m in out] == ([True] if said else [])
