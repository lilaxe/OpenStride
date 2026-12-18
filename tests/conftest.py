"""Every test runs on a throw-away data folder: importing app.main (route listing, in-process checks) runs
init_db() and the startup backfills, which must never touch the personal database in private/data."""

import os
import tempfile

# Set before any test module imports app.config (which reads it once). Subprocess scenarios copy os.environ
# and set their own folder on top.
os.environ["OPENSTRIDE_DATA_DIR"] = tempfile.mkdtemp(prefix="openstride-tests-")
