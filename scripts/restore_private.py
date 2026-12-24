"""Puts back into the database the data saved by scripts/backup_private.py (also: Database › Backup in the application,
which replaces the current data instead of completing them).

To run with the app closed, preferably after the first sync of a new database (activities
come back with the sync, this script only restores what app/system/backup.py lists). Rows with the same identifier are
replaced, the others kept.

Usage: python scripts/restore_private.py [file.json]   (default: this user's file)
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.system.backup import read, restore  # noqa: E402
from scripts.backup_private import backup_path  # noqa: E402

if __name__ == "__main__":
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else backup_path()
    if not source.exists():
        raise SystemExit(f"No backup: {source}")
    try:
        counts = restore(read(source.read_bytes()))
    except ValueError as e:
        raise SystemExit(str(e)) from e
    for table, n in counts.items():
        print(f"{table} : {n}")
