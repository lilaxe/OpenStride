"""Version of the application (last release of CHANGELOG.md) and the one published, read once a day at most in the
CHANGELOG of the public repository. The request carries nothing about the user; UPDATE_CHECK=0 in private/.env
turns it off."""

import re
import time

import requests

from app.config import BASE_DIR, UPDATE_CHECK

CHANGELOG_URL = "https://raw.githubusercontent.com/lilaxe/OpenStride/main/CHANGELOG.md"
DOWNLOAD_URL = "https://github.com/lilaxe/OpenStride"
CHECK_EVERY_S = 24 * 3600
RELEASE = re.compile(r"^## \[(\d+)\.(\d+)\.(\d+)\]", re.M)

_seen: tuple[float, tuple[int, ...] | None] | None = None  # time of the last check, version read


def last_release(changelog: str) -> tuple[int, ...] | None:
    """Highest version of a changelog ("Unreleased" left out)."""
    return max((tuple(map(int, m)) for m in RELEASE.findall(changelog)), default=None)


def current() -> tuple[int, ...] | None:
    try:
        return last_release((BASE_DIR / "CHANGELOG.md").read_text(encoding="utf-8"))
    except OSError:
        return None


def published() -> tuple[int, ...] | None:
    """Version published; None offline, or when the check is off."""
    global _seen
    if not UPDATE_CHECK:
        return None
    if _seen is None or time.monotonic() - _seen[0] > CHECK_EVERY_S:
        try:
            res = requests.get(CHANGELOG_URL, timeout=5, headers={"User-Agent": "OpenStride"})
            found = last_release(res.text) if res.ok else None
        except requests.RequestException:
            found = None
        _seen = (time.monotonic(), found)
    return _seen[1]


def status() -> dict:
    """{"current", "published", "newer"}: `newer` when the published version is above this one."""
    mine, theirs = current(), published()
    text = lambda v: ".".join(map(str, v)) if v else None  # noqa: E731
    return {"current": text(mine), "published": text(theirs), "newer": bool(mine and theirs and theirs > mine),
            "url": DOWNLOAD_URL}
