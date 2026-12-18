"""Trail sessions in the export (2.0.0, V2-3.7): FIT steps of climbs and hikes target a heart-rate zone of the watch
(stairs and descents by feel, effort hint in the step name), the files parse; the calendar and the text summary
carry the time, D+ / D- targets and the long-effort instructions."""

import io
import zipfile
from datetime import date, timedelta

import fitparse
import pytest

from app.plan import dosing
from app.plan.export import plan_zip
from app.plan.generator import build_plan
from app.workouts.fit_export import TARGET_HEART_RATE, fit_blocks, workout_fit
from app.workouts.render import render_workout

TODAY = date(2026, 12, 14)


def _steps(data: bytes) -> list[dict]:
    fit = fitparse.FitFile(io.BytesIO(data))
    return [{f.name: f.raw_value for f in m.fields} for m in fit.get_messages("workout_step")]


def _work(steps):
    return [s for s in steps if s.get("intensity") == 0 and s.get("duration_type") != 6]


@pytest.mark.parametrize("structure, zone", [("uphill-short", 4), ("uphill-long", 3), ("power-hike", 2)])
def test_climbs_and_hikes_target_a_heart_rate_zone(structure, zone):
    """A climb or a hike exports a work step with a heart-rate zone target, the zone named in the step."""
    variant = next(v for v in dosing.variants(["Hills"], "trail", "advanced", None, 50, None)
                   if v["structure"] == structure)
    work = _work(_steps(workout_fit(variant["name"], fit_blocks(render_workout(variant, 50)))))
    assert work and all(s["target_type"] == TARGET_HEART_RATE and s["target_hr_zone"] == zone for s in work)
    assert all("Z" in s["wkt_step_name"] for s in work)


def test_stairs_and_descents_run_by_feel():
    """Stairs and downhill reps: open target, the effort hint in the step name."""
    for structure, hint in (("stair-reps", "RPE"), ("downhill-reps", "relaxed")):
        variant = next(v for v in dosing.variants(["Hills"], "trail", "advanced", None, 50, None)
                       if v["structure"] == structure)
        work = _work(_steps(workout_fit(variant["name"], fit_blocks(render_workout(variant, 50)))))
        assert work and all(s["target_type"] == 2 and hint in s["wkt_step_name"] for s in work)


def test_trail_plan_export_parses_and_carries_vertical():
    """The zip of a 70 km / 4,700 m plan: every FIT file parses; the calendar and the text give D+ targets and the
    long-effort instructions."""
    race = {"id": 1, "name": "T", "event_date": (TODAY + timedelta(weeks=22, days=6)).isoformat(), "distance_km": 70,
            "elevation_gain_m": 4700, "elevation_loss_m": 4700, "target": None, "days_left": 160, "kind": "trail"}
    plan = build_plan(today=TODAY, race=race, goal="trail-l", level="advanced", runs_per_week=5, start_km=70, vdot=50,
                      longest_recent_run_km=25, prior_km=70)
    _, data = plan_zip({"plan": plan, "race": race}, today=TODAY, all_weeks=True)
    zf = zipfile.ZipFile(io.BytesIO(data))
    fits = [n for n in zf.namelist() if n.endswith(".fit")]
    assert fits and all(_steps(zf.read(n)) for n in fits)
    ics = zf.read("plan.ics").decode().replace("\r\n ", "")
    text = zf.read("plan.txt").decode()
    assert "D+ " in ics and "Gut training" in ics and "D+ " in text
