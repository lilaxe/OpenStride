"""Backup of the data created in the application: one JSON file, written and read by the Database tab
(app.api.routes_data) and by scripts/backup_private.py and restore_private.py.

Only what exists nowhere else is exported: saved plans and their versions, races, custom workouts, tracks of the map,
settings, perceived effort of runs (RPE), strength done, deleted activities, AI analysis cache. File imports include
streams and laps.
Synced activities and health data come back with a sync. No API key either (private/.env).
"""

import json
import sqlite3
from pathlib import Path

from app.config import DATA_DIR
from app.system import cache_file
from app.db.database import init_db

DB_PATH = DATA_DIR / "trainingapp.db"
AI_CACHE = DATA_DIR / "ai_cache.json"
# State of before the last restore made from the interface, to go back to it
BEFORE_RESTORE = DATA_DIR / "before_restore.json"
# Tables created by the user in the app (order = restore order).
TABLES = ("race_events", "race_courses", "custom_workouts", "saved_plans", "saved_plan_versions", "app_settings",
          "activity_feedback", "strength_log", "deleted_activities", "map_tracks")
# Settings tied to the sync state: a new database must redo a full sync.
SYNC_SETTINGS = ("last_sync", "wellness_fields_version", "garmin_listed_from", "strava_listed_from")
IMPORT_TABLES = ("activities", "activity_streams", "activity_laps")
# imports still there, and those deleted (they can be restored: their track exists nowhere else)
LIVE_IMPORT_IDS = "SELECT id FROM activities WHERE source = 'import'"
IMPORT_IDS = LIVE_IMPORT_IDS + (" UNION SELECT activity_id FROM deleted_activities "
                                "WHERE json_extract(row_json, '$.source') = 'import'")
FORMAT_VERSION = 2


def _sync_key(key: str) -> bool:
    return key in SYNC_SETTINGS or key.startswith("wellness_range_")


def export_data() -> dict:
    """The tables of the user as plain rows, and the AI cache."""
    data = {"format": FORMAT_VERSION, "tables": {}, "ai_cache": None}
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN")
        existing = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in TABLES + IMPORT_TABLES:
            if table not in existing:
                continue
            where = ""
            if table == "activities":
                where = " WHERE source = 'import'"
            elif table in IMPORT_TABLES:
                where = f" WHERE activity_id IN ({IMPORT_IDS if 'deleted_activities' in existing else LIVE_IMPORT_IDS})"
            rows = [dict(r) for r in con.execute(f'SELECT * FROM "{table}"{where} ORDER BY 1')]
            if table == "app_settings":
                rows = [r for r in rows if not _sync_key(r["key"])]
            data["tables"][table] = rows
    finally:
        con.close()
    if AI_CACHE.exists():
        data["ai_cache"] = json.loads(AI_CACHE.read_text(encoding="utf-8"))
    return data


def to_text(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n"


def read(text: str | bytes) -> dict:
    """Content of a backup file; ValueError when it is not one."""
    try:
        data = json.loads(text)
        tables = data["tables"]
        known = data["format"] in (1, FORMAT_VERSION)
        rows = [row for table in TABLES + IMPORT_TABLES for row in tables.get(table, [])]
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ValueError("not an OpenStride backup file") from e
    if not known:
        raise ValueError(f"unknown backup format: {data['format']}")
    if not all(isinstance(row, dict) and row for row in rows):
        raise ValueError("damaged backup file")
    if data["format"] == 2:
        if not all(isinstance(tables.get(t), list) for t in IMPORT_TABLES):
            raise ValueError("incomplete imports in backup")
        imports = tables["activities"]
        if any(r.get("source") != "import" or not isinstance(r.get("id"), int) for r in imports):
            raise ValueError("invalid imported activity")
        ids = {r["id"] for r in imports}
        ids |= {r.get("activity_id") for r in tables.get("deleted_activities", [])}
        if len({r["id"] for r in imports}) != len(imports) or any(row.get("activity_id") not in ids
                                            for table in IMPORT_TABLES[1:] for row in tables[table]):
            raise ValueError("inconsistent import references")
    if data.get("ai_cache") is not None and not isinstance(data["ai_cache"], dict):
        raise ValueError("invalid analysis cache")
    return data


def _check_imports(con: sqlite3.Connection, rows: list[dict]) -> None:
    """An imported activity never replaces a synced one."""
    for row in rows:
        existing = con.execute("SELECT source FROM activities WHERE id=?", (row["id"],)).fetchone()
        if existing and existing[0] != "import":
            raise ValueError("import conflicts with a synced activity")


def _empty_table(con: sqlite3.Connection, table: str) -> None:
    """Rows of a table removed, except the settings of the synchronisation."""
    if table == "app_settings":
        marks = ", ".join("?" for _ in SYNC_SETTINGS)
        con.execute(f'DELETE FROM "{table}" WHERE key NOT IN ({marks}) AND key NOT GLOB \'wellness_range_*\'', SYNC_SETTINGS)
    else:
        con.execute(f'DELETE FROM "{table}"')


def _put_rows(con: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    """Rows written in the columns the table has now."""
    columns = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
    for row in rows:
        if table == "app_settings" and _sync_key(row.get("key") or ""):
            continue
        row = {k: v for k, v in row.items() if k in columns}
        names, marks = ", ".join(f'"{k}"' for k in row), ", ".join("?" for _ in row)
        con.execute(f'INSERT OR REPLACE INTO "{table}" ({names}) VALUES ({marks})', list(row.values()))


def restore(data: dict, replace: bool = False) -> dict[str, int]:
    """Put a backup (see `read`) back into the database, all or nothing; answer: rows per table. Rows with the same
    identifier are replaced; the others are kept, or removed with `replace` (the tables of the file as they were)."""
    init_db()  # tables and columns up to date, even on a new database
    counts = {}
    tables = data["tables"]
    con = sqlite3.connect(DB_PATH, timeout=30)
    try:
        con.execute("BEGIN IMMEDIATE")
        portable = data["format"] == 2
        if portable:
            _check_imports(con, tables["activities"])
        for table in [t for t in TABLES + (IMPORT_TABLES if portable else ()) if t in tables]:
            if replace and table not in IMPORT_TABLES:
                _empty_table(con, table)
            _put_rows(con, table, tables[table])
            counts[table] = len(tables[table])
        con.commit()
    except sqlite3.Error as e:
        con.rollback()
        raise ValueError(f"damaged backup file ({e})") from e
    finally:
        con.close()
    if data.get("ai_cache") is not None:
        try:
            cache_file.atomic_write(AI_CACHE, json.dumps(data["ai_cache"], ensure_ascii=False))
        except OSError:
            counts["ai_cache_failed"] = 1
    init_db()  # a file written by an older version: columns and identifiers brought up to date
    return counts


def restore_from_interface(text: bytes) -> tuple[dict[str, int], Path]:
    """Replace the user's data by those of a backup; the state before is written first (BEFORE_RESTORE)."""
    data = read(text)
    cache_file.atomic_write(BEFORE_RESTORE, to_text(export_data()))
    return restore(data, replace=True), BEFORE_RESTORE
