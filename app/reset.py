"""Application reset: back to the state of a fresh clone.

Deleted: everything personal in private/ (settings and API keys in .env, database, caches, Garmin token,
window profile) and, when OPENSTRIDE_DATA_DIR points elsewhere, the files the application keeps there.
Kept: private/.gitkeep, the demo folder (tracked database) and private/backup/ (local copy of plans,
races and settings, restored with scripts/restore_private.py).

The running application cannot delete its own files (database open, WebView2 profile in use on Windows),
so a reset has two steps:
- request() lists the paths to delete in private/reset.json and closes the window (on_request);
- apply() deletes them: when the window of the session that asked closes, and again at the next start
  (run.py, before the configuration is read) for whatever was still in use.
Only the listed paths are ever deleted: settings or data created after a partial reset are never touched.
This module imports nothing from the application, so that run.py can call it first.
"""

import json
import shutil
import time
from collections.abc import Callable
from pathlib import Path

PRIVATE_DIR = Path(__file__).resolve().parents[1] / "private"
MARKER_NAME = "reset.json"
KEEP = {".gitkeep", "demo", "backup", MARKER_NAME}
# What the application writes in its data folder (database with its SQLite side files, caches, token)
DATA_FILES = ("trainingapp.db", "trainingapp.db-wal", "trainingapp.db-shm", "trainingapp.db-journal",
              "ai_cache.json", "before_restore.json", "garmin_token.json", "tiles", "routing")

# Set by app.main: closes the window once the reset is requested.
on_request: Callable[[], None] | None = None
# True once this process asked for a reset: only then does closing the window delete.
requested_here = False


def _private(private_dir: Path | None) -> Path:
    return private_dir or PRIVATE_DIR


def is_demo(data_dir: Path, private_dir: Path | None = None) -> bool:
    """Data folder inside private/demo: the tracked demo database, never deleted."""
    return data_dir.resolve().is_relative_to((_private(private_dir) / "demo").resolve())


def targets(data_dir: Path | None = None, private_dir: Path | None = None) -> list[Path]:
    """Paths a reset deletes: the entries of private/ outside KEEP, and the application files of a data
    folder set outside private/ (OPENSTRIDE_DATA_DIR)."""
    private = _private(private_dir)
    found = sorted(p for p in private.iterdir() if p.name not in KEEP) if private.is_dir() else []
    if data_dir is not None and not data_dir.resolve().is_relative_to(private.resolve()):
        found += [data_dir / name for name in DATA_FILES if (data_dir / name).exists()]
    return found


def pending(private_dir: Path | None = None) -> bool:
    return (_private(private_dir) / MARKER_NAME).exists()


def _write(paths: list[Path], private_dir: Path | None) -> None:
    marker = _private(private_dir) / MARKER_NAME
    marker.write_text(json.dumps({"requested": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                  "paths": [str(p.resolve()) for p in paths]}, indent=1), encoding="utf-8")


def request(data_dir: Path | None = None, private_dir: Path | None = None) -> None:
    """Asks for a reset: the listed paths are deleted when the window closes (on_request closes it)."""
    global requested_here
    _write(targets(data_dir, private_dir), private_dir)
    requested_here = True
    if on_request is not None:
        on_request()


def _delete(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def apply(private_dir: Path | None = None, wait_s: float = 0.0) -> list[Path]:
    """Deletes the paths listed by the pending reset; retries for wait_s seconds on files still in use.
    Answer: the paths that could not be deleted. They stay listed for the next start; nothing else does."""
    marker = _private(private_dir) / MARKER_NAME
    if not marker.exists():
        return []
    try:
        left = [Path(p) for p in json.loads(marker.read_text(encoding="utf-8"))["paths"]]
    except (OSError, ValueError, KeyError, TypeError):
        left = []  # unreadable request: nothing is deleted on a guess
    deadline = time.monotonic() + wait_s
    while left:
        still = []
        for path in left:
            try:
                _delete(path)
            except OSError:
                still.append(path)
        left = still
        if not left or time.monotonic() >= deadline:
            break
        time.sleep(0.5)
    if left:
        _write(left, private_dir)
    else:
        marker.unlink(missing_ok=True)
    return left
