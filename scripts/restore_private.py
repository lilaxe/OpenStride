"""Puts back into the database the data saved by scripts/backup_private.py.

To run with the app closed, preferably after the first sync of a new database (activities
come back with the sync, this script only restores plans, versions, races, custom workouts,
settings and AI cache). Rows with the same identifier are replaced, the others kept.

Usage: python scripts/restore_private.py [file.json]   (default: this user's file)
"""

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db.database import init_db  # noqa: E402
from scripts.backup_private import AI_CACHE, DB_PATH, FORMAT_VERSION, TABLES, backup_path  # noqa: E402


def restore(path: Path) -> dict[str, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != FORMAT_VERSION:
        raise SystemExit(f"Unknown backup format: {data.get('format')}")
    init_db()  # tables and columns up to date, even on a new database
    counts = {}
    con = sqlite3.connect(DB_PATH)
    try:
        for table in TABLES:
            rows = data["tables"].get(table, [])
            columns = {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}
            for row in rows:
                row = {k: v for k, v in row.items() if k in columns}
                names = ", ".join(f'"{k}"' for k in row)
                marks = ", ".join("?" for _ in row)
                con.execute(f'INSERT OR REPLACE INTO "{table}" ({names}) VALUES ({marks})', list(row.values()))
            counts[table] = len(rows)
        con.commit()
    finally:
        con.close()
    if data.get("ai_cache") is not None:
        AI_CACHE.write_text(json.dumps(data["ai_cache"], ensure_ascii=False), encoding="utf-8")
    return counts


if __name__ == "__main__":
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else backup_path()
    if not source.exists():
        raise SystemExit(f"No backup: {source}")
    for table, n in restore(source).items():
        print(f"{table} : {n}")
