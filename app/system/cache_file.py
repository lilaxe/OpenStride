"""Coordinate cache writers within the desktop process."""
import os
import threading
from pathlib import Path
from tempfile import NamedTemporaryFile

lock = threading.RLock()


def atomic_write(path: Path, text: str) -> None:
    with lock:
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            temporary = Path(tmp.name)
        try:
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
