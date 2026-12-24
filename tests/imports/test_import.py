"""Import of activity files: stored like a synced activity, never purged by a sync, never counted twice."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy", reason="the import needs the application environment (requirements.txt)")

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> dict:
    env = {**os.environ, "OPENSTRIDE_DATA_DIR": str(tmp_path_factory.mktemp("data")), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-m", "tests.imports._scenario"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_gpx_import_is_stored_with_streams_and_track(out):
    """A GPX becomes an activity of source "import" (negative id, no sync date) with distance, HR, gain, track and HR stream."""
    g = out["gpx"]
    assert g["status"] == "imported" and g["id_negative"] and g["source"] == "import" and g["synced_at_none"]
    assert g["type"] == "Run" and g["name"] == "Morning run"
    assert 460 < g["distance_m"] < 480 and g["hr"] == 142
    assert g["polyline"] and g["stream_hr"]


def test_imported_file_keeps_its_altitude_profile_and_descent(out):
    """The altitude of a GPX is stored with the HR stream (same length) and gives the D- (source "profile"):
    the test track climbs steadily, so its D- is 0."""
    g = out["gpx"]
    assert g["altitude_points"] == g["time_points"] > 0
    assert g["loss_source"] == "profile" and g["loss"] == 0


def test_missing_data_stays_empty_instead_of_failing(out):
    """A GPX without HR is imported; its stream row exists but is empty (the source is never asked for it)."""
    assert out["gpx_without_hr"] == {"status": "imported", "stream_row": True, "stream_hr": None}


def test_tcx_import(out):
    """A TCX becomes a run with its distance and its laps."""
    assert out["tcx"] == {"status": "imported", "type": "Run", "distance_m": 267, "laps": True}


def test_unreadable_and_unsupported_files_are_reported(out):
    """A corrupt FIT and a .txt file give an error result, not an exception."""
    assert out["garbage"] == "error" and out["bad_extension"] == "error"


def test_zip_and_gz_are_expanded(out):
    """A .zip is read file by file (a .gz inside too); files of another type are ignored."""
    assert out["zip"] == ["imported", "imported"]


def test_same_file_twice_is_a_noop(out):
    """Importing a file again reports a duplicate and adds nothing."""
    assert out["same_file_again"] == "duplicate"


def test_sync_never_purges_imports(out):
    """The purge of other sources removes the Strava activity, not the imports."""
    assert out["purge"] == {"purged": 1, "imports_left": 5}  # gpx, bare gpx, tcx, 2 from the zip


def test_run_synced_after_import_counts_once(out):
    """The synced twin is kept, the imported copy (and its streams) is dropped; importing a run already synced is refused."""
    assert out["twin"] == {"dropped": 1, "import_left": False, "stream_left": False}
    assert out["import_after_sync"] == "duplicate"


def test_upload_route_and_origin_column(out):
    """POST /api/import stores an uploaded file (then reports a duplicate, or an error for a corrupt one); the activity list tells "import" from "sync"."""
    r = out["route"]
    assert r["upload"] == [200, 1, "imported"] and r["again"] == [200, 1] and r["bad"] == [200, 1]
    assert r["origin_import"] == ["import", "import"] and r["origin_sync"] == ["sync", "garmin"]


def test_file_matching_two_recordings_adds_nothing(out):
    """A run synced twice (watch and phone), then imported: refused at each try, not stored a third time."""
    assert out["import_with_two_twins"] == ["duplicate", "duplicate"]
