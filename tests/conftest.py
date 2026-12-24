"""Every test runs on a throw-away data folder: importing app.main (route listing, in-process checks) runs
init_db() and the startup backfills, which must never touch the personal database in private/data. The settings are
fixed too: the results do not depend on private/.env, absent from a fresh copy of the project."""

import os
import shutil
import sys
import tempfile

# Set before any test module imports app.config (which reads it once). Subprocess scenarios copy os.environ
# and set their own folder on top.
STORE = tempfile.mkdtemp(prefix="openstride-tests-")
os.environ["OPENSTRIDE_DATA_DIR"] = STORE

# Same result on every machine: heart rate of the demo profile, no account, no name. app.config reads private/.env
# without replacing a variable already set.
os.environ.update({
    "HR_MAX": "188", "HR_REST": "48", "VO2MAX_FACTOR": "1.0", "HISTORY_START_DATE": "2022-01-01",
    "ATHLETE_NAME": "", "ATHLETE_PHOTO_URL": "", "ACTIVITY_SOURCE": "strava", "UPDATE_CHECK": "0",
    "GARMIN_API_KEY": "", "STRAVA_CLIENT_ID": "", "STRAVA_CLIENT_SECRET": "",
})


def pytest_unconfigure() -> None:
    """The folder made above goes with its process (one per parallel worker). The database is released first: Windows
    does not delete an open file."""
    if database := sys.modules.get("app.db.database"):
        database.engine.dispose()
    shutil.rmtree(STORE, ignore_errors=True)
