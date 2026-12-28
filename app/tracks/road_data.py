"""Paths and roads kept on this computer, to draw a track without connection: the squares of BRouter (5° by 5°, rebuilt every
week from OpenStreetMap) and the router itself (BRouter and the Java it runs on, downloaded with the first square).

One download at a time, the others wait their turn. A file is written beside its place, then moved there: a download that
stops leaves nothing that looks complete. The router is a program: its files are only accepted with the fingerprint below."""

import contextlib
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import tarfile
import threading
import zipfile
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import date
from pathlib import Path

import requests

from app.config import DATA_DIR
from app.maps.tiles import USER_AGENT

ROOT = DATA_DIR / "routing"
SQUARES_URL = "https://brouter.de/brouter/segments4/"
NAME = re.compile(r"[EW]\d{1,3}_[NS]\d{1,2}")
_ROW = re.compile(rf">({NAME.pattern})\.rd5</a>\s+\S+\s+\S+\s+(\d+)")
SPARE_BYTES = 500_000_000  # left free on the disk

BROUTER = ("https://github.com/abrensch/brouter/releases/download/v1.7.11/brouter-1.7.11.zip", 6_950_159,
           "d90c0849020d93bec4e0c194f5904b65b768db7a1af72cac3390d9cde7b2693e")
_JAVA_URL = "https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_{}_hotspot_21.0.13.1_2.{}"
JAVA = {  # (system, processor): address, bytes, SHA-256
    ("Windows", "x64"): (_JAVA_URL.format("x64_windows", "zip"), 49_108_427, "e15ee1e54a5a3b38027a09cedfa87bc3348d7dd3ce50866dd3d9671d7fffc6c1"),
    ("Darwin", "arm64"): (_JAVA_URL.format("aarch64_mac", "tar.gz"), 47_900_000, "848feb1906c7de79de4f8391636042193fbd46eff86e26299506c4656f62c260"),
    ("Darwin", "x64"): (_JAVA_URL.format("x64_mac", "tar.gz"), 41_900_000, "10cee6ba4cd83fd4613a3f0bb3ef9dddd68c68d5f3ccfcc7e456707c9e1eafe0"),
    ("Linux", "x64"): (_JAVA_URL.format("x64_linux", "tar.gz"), 52_200_000, "18f44fab9065217f3ba61d0eef8a7b5f3c3713aa7293001b0d4ac10ede3850f0"),
    ("Linux", "arm64"): (_JAVA_URL.format("aarch64_linux", "tar.gz"), 51_300_000, "52bc58323d9266538a6361a3cf8365fc1186dd9510d7f33f623681c4aabb7e72"),
}

log = logging.getLogger(__name__)


class _Job:
    """Square to download. Compared by identity: cancelled then asked for again, it is another one."""

    def __init__(self, name: str):
        self.name = name


_lock = threading.Lock()
_queue: list[_Job] = []  # the first one under way
_progress = {"done": 0, "total": 0}
_errors: dict[str, str] = {}
_working = False  # a thread serves the queue
_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT

# Set by app.tracks.local_router: the router lets go of its files during the block
released: Callable[[], AbstractContextManager] = nullcontext


class DownloadError(Exception):
    """Download refused or stopped; the message is for the athlete."""


def squares_dir() -> Path:
    return ROOT / "squares"


def router_dir() -> Path:
    return ROOT / "router"


def kept() -> dict[str, dict]:
    """Squares on this computer: {name: {"bytes", "date" of the download}}."""
    out = {}
    for p in squares_dir().glob("*.rd5") if squares_dir().is_dir() else []:
        with contextlib.suppress(OSError):  # being deleted
            s = p.stat()
            out[p.stem] = {"bytes": s.st_size, "date": date.fromtimestamp(s.st_mtime).isoformat()}
    return out


def known() -> dict[str, int]:
    """Squares that exist (none at sea) with their bytes, as listed at the last visit; empty before."""
    try:
        return json.loads((ROOT / "squares.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def catalogue() -> dict[str, int]:
    """Squares that can be downloaded with their bytes; those known when the service does not answer."""
    try:
        page = _session.get(SQUARES_URL, timeout=(4, 10))
        found = {name: int(size) for name, size in _ROW.findall(page.text)} if page.status_code == 200 else {}
    except requests.RequestException:
        found = {}
    if not found:
        return known()
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "squares.json").write_text(json.dumps(found), encoding="utf-8")
    return found


def java() -> Path | None:
    """The Java of the router, once downloaded."""
    return next(iter(sorted((router_dir() / "java").glob("**/bin/java.exe" if platform.system() == "Windows" else "**/bin/java"))), None)


def _java_source() -> tuple[str, int, str] | None:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    return JAVA.get((platform.system(), "arm64" if arm else "x64")) or (JAVA[("Windows", "x64")] if platform.system() == "Windows" else None)


def router_bytes() -> int:
    """To download before the first square; 0 once there."""
    source = _java_source()
    return 0 if java() or not source else BROUTER[1] + source[1]


def _size(folder: Path) -> int:
    total = 0
    for parent, _, names in os.walk(folder):
        for name in names:
            with contextlib.suppress(OSError):  # being deleted
                total += os.stat(os.path.join(parent, name)).st_size
    return total


def total_bytes() -> int:
    return _size(ROOT)


def state() -> dict:
    """{"squares": kept(), "waiting": [names, the first one under way], "progress": {"done", "total"}, "errors": {name: message},
    "router_bytes": still to download, "program_bytes": those of the router on the disk}."""
    with _lock:
        waiting, progress, errors = [job.name for job in _queue], dict(_progress), dict(_errors)
    return {"squares": kept(), "waiting": waiting, "progress": progress, "errors": errors, "router_bytes": router_bytes(),
            "program_bytes": _size(router_dir())}


# --- downloads ---

def download(name: str) -> None:
    """Puts a square in the queue (again: a newer one replaces it). DownloadError when it cannot be."""
    global _working
    if not NAME.fullmatch(name) or not (size := (known() or catalogue()).get(name)):
        raise DownloadError("no paths to download there")
    if _java_source() is None:
        raise DownloadError("not available on this computer")
    ROOT.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(ROOT).free < size + 4 * router_bytes() + SPARE_BYTES:  # unpacked, the router takes three times its size
        raise DownloadError("not enough space on the disk")
    with _lock:
        _errors.pop(name, None)
        if name not in [job.name for job in _queue]:
            _queue.append(_Job(name))
        if not _working:
            _working = True
            _progress.update(done=0, total=size + router_bytes())
            threading.Thread(target=_work, daemon=True, name="road-data").start()


def cancel(name: str) -> None:
    """Takes a square out of the queue; the one already there stays, as does a download that has just ended."""
    with _lock:
        _queue[:] = [job for job in _queue if job.name != name]  # the download under way sees it is no longer first


def _work() -> None:
    global _working
    while True:
        with _lock:
            if not _queue:
                _drop_unused_router()  # first square cancelled or failed: nothing left behind
                _working = False
                _progress.update(done=0, total=0)
                return
            job = _queue[0]
            _progress.update(done=0, total=known().get(job.name, 0) + router_bytes())
        error = None
        try:
            if not java():
                _install_router(job)
            _fetch(SQUARES_URL + f"{job.name}.rd5", squares_dir() / f"{job.name}.rd5", job)
        except DownloadError as e:
            error = str(e)
        except (requests.RequestException, OSError, zipfile.BadZipFile, tarfile.TarError):
            error = "download stopped: try again"
        except Exception:  # whatever happens, the next ones are served
            log.exception("download of %s", job.name)
            error = "download stopped: try again"
        with _lock:
            if job in _queue:  # else cancelled: nothing to say
                _queue.remove(job)
                if error:
                    _errors[job.name] = error


def _check_wanted(job: _Job) -> None:
    if not _queue or _queue[0] is not job:
        raise DownloadError("cancelled")


def _fetch(url: str, path: Path, job: _Job, sha256: str | None = None) -> None:
    """Downloads a file for a square; DownloadError when it is cancelled, cut or not the expected one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part, digest, done = path.with_name(path.name + ".part"), hashlib.sha256(), 0
    try:
        with _session.get(url, timeout=(6, 30), stream=True) as answer, part.open("wb") as out:
            if answer.status_code != 200:
                raise DownloadError("download refused by the service: try again later")
            for block in answer.iter_content(1 << 18):
                with _lock:
                    _check_wanted(job)
                    _progress["done"] += len(block)
                out.write(block)
                digest.update(block)
                done += len(block)
            expected = int(answer.headers.get("content-length") or 0)
        if not done or (expected and done != expected) or (sha256 and digest.hexdigest() != sha256):
            raise DownloadError("download incomplete: try again")
        with released(), _lock:
            _check_wanted(job)  # cancelled while waiting for the router
            part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def _install_router(job: _Job) -> None:
    """BRouter (its program and the profiles of the activities) and Java, checked then unpacked beside their place."""
    ready = ROOT / "router.new"
    shutil.rmtree(ready, ignore_errors=True)
    packs = ROOT / "packs"
    try:
        url, _, sha256 = BROUTER
        _fetch(url, packs / "brouter.zip", job, sha256)
        with zipfile.ZipFile(packs / "brouter.zip") as pack:
            for item in pack.namelist():
                file = item.rsplit("/", 1)[-1]
                if file.endswith("-all.jar") or "/profiles2/" in item and file.endswith((".brf", ".dat")):
                    to = ready / ("router.jar" if file.endswith(".jar") else f"profiles/{file}")
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(pack.read(item))
        url, _, sha256 = _java_source()
        pack_file = packs / url.rsplit("/", 1)[-1]
        _fetch(url, pack_file, job, sha256)
        with (zipfile.ZipFile if pack_file.suffix == ".zip" else tarfile.open)(pack_file) as pack:
            pack.extractall(ready / "java")  # the pack is the one of the fingerprint
        shutil.rmtree(router_dir(), ignore_errors=True)
        ready.replace(router_dir())
    finally:
        shutil.rmtree(packs, ignore_errors=True)
        shutil.rmtree(ready, ignore_errors=True)


def _drop_unused_router() -> None:
    """The router goes with the last square; under _lock."""
    if not _queue and not kept():
        shutil.rmtree(router_dir(), ignore_errors=True)


def delete(name: str) -> None:
    """Deletes a square; the router goes with the last one."""
    cancel(name)
    if not NAME.fullmatch(name):
        return
    with released():
        (squares_dir() / f"{name}.rd5").unlink(missing_ok=True)
        with _lock:
            _errors.pop(name, None)
            _drop_unused_router()
