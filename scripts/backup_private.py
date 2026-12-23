"""Local backup of the data created in the app (private/backup/, ignored by git).

Only what exists nowhere else is exported: saved plans and their versions,
races, custom workouts, settings, perceived effort of runs (RPE), AI analysis cache. Activities, HR streams and health
data are not included: they stay at Garmin / Strava and come back with a sync.

One file per user, private/backup/<name>.json (name = BACKUP_NAME in private/.env,
otherwise the Windows login): two people sharing the repo do not overwrite each other.
The file is only rewritten if its content changes (no diff at each commit).

Usage: python scripts/backup_private.py   (run by the pre-commit hook of the dev repository)
Restore: python scripts/restore_private.py
"""

import getpass
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR, PRIVATE_DIR  # noqa: E402

BACKUP_DIR = PRIVATE_DIR / "backup"
DB_PATH = DATA_DIR / "trainingapp.db"
AI_CACHE = DATA_DIR / "ai_cache.json"
# Tables created by the user in the app (order = restore order).
TABLES = ("race_events", "race_courses", "custom_workouts", "saved_plans", "saved_plan_versions", "app_settings",
          "activity_feedback", "strength_log")
# Settings tied to the sync state: a new database must redo a full sync.
SYNC_SETTINGS = ("last_sync", "wellness_fields_version")
FORMAT_VERSION = 1


def backup_path() -> Path:
    name = os.getenv("BACKUP_NAME", "").strip() or getpass.getuser()
    return BACKUP_DIR / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name) or 'user'}.json"


def export_data() -> dict:
    data = {"format": FORMAT_VERSION, "tables": {}, "ai_cache": None}
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        existing = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in TABLES:
            if table not in existing:
                continue
            rows = [dict(r) for r in con.execute(f'SELECT * FROM "{table}" ORDER BY 1')]
            if table == "app_settings":
                rows = [r for r in rows if r["key"] not in SYNC_SETTINGS]
            data["tables"][table] = rows
    finally:
        con.close()
    if AI_CACHE.exists():
        data["ai_cache"] = json.loads(AI_CACHE.read_text(encoding="utf-8"))
    return data


def backup() -> Path | None:
    """Writes the backup file; None if there is no database or nothing changed."""
    if not DB_PATH.exists():
        return None
    text = json.dumps(export_data(), ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n"
    path = backup_path()
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return None
    BACKUP_DIR.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


if __name__ == "__main__":
    written = backup()
    print(written.relative_to(ROOT) if written else "backup unchanged")
