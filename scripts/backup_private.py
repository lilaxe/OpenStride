"""Local backup of the data created in the app (private/backup/, ignored by git); content: see app/system/backup.py.

One file per user, private/backup/<name>.json (name = BACKUP_NAME in private/.env,
otherwise the Windows login): two people sharing the repo do not overwrite each other.
The file is only rewritten if its content changes (no diff at each commit).

Usage: python scripts/backup_private.py   (run by the pre-commit hook of the dev repository)
Restore: python scripts/restore_private.py, or Database › Backup in the application
"""

import getpass
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import PRIVATE_DIR  # noqa: E402
from app.system.backup import DB_PATH, export_data, to_text  # noqa: E402

BACKUP_DIR = PRIVATE_DIR / "backup"


def backup_path() -> Path:
    name = os.getenv("BACKUP_NAME", "").strip() or getpass.getuser()
    return BACKUP_DIR / f"{re.sub(r'[^A-Za-z0-9_-]+', '_', name) or 'user'}.json"


def backup() -> Path | None:
    """Writes the backup file; None if there is no database or nothing changed."""
    if not DB_PATH.exists():
        return None
    text = to_text(export_data())
    path = backup_path()
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return None
    BACKUP_DIR.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


if __name__ == "__main__":
    written = backup()
    print(written.relative_to(ROOT) if written else "backup unchanged")
