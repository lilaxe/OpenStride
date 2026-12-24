"""OpenStride on the Windows taskbar: its own button, icon and pin, instead of those of the Python that runs it.

Windows groups the windows of a program by an identifier (AppUserModelID). The process, its windows and the desktop
shortcut share the same one: a pinned shortcut and the running window are one button. Everything here is optional:
a failure is logged and the application starts all the same."""

import ctypes
import logging
import os
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ICON = ROOT / "assets" / "icons" / "openstride.ico"
NAME = "OpenStride"
APP_ID = "OpenStride.Desktop"

# Properties System.AppUserModel.* (propkey.h): one group, a number each
_GROUP = uuid.UUID("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
RELAUNCH_COMMAND, RELAUNCH_ICON, RELAUNCH_NAME, ID = 2, 3, 4, 5
_STORE = uuid.UUID("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")  # IPropertyStore
_RELEASE, _SET_VALUE, _COMMIT = 2, 6, 7  # rank of its methods
_READ_WRITE = 2  # GPS_READWRITE
_EMPTY, _TEXT = 0, 31  # VT_EMPTY, VT_LPWSTR

log = logging.getLogger(__name__)


class PropertyKey(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte * 16), ("number", ctypes.c_uint32)]


class PropertyValue(ctypes.Structure):
    """PROPVARIANT that holds a text."""

    _fields_ = [("kind", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("text", ctypes.c_wchar_p), ("unused", ctypes.c_void_p)]


def _guid(value: uuid.UUID):
    return (ctypes.c_ubyte * 16).from_buffer_copy(value.bytes_le)


def call(store: ctypes.c_void_p, rank: int, *args) -> None:
    """Method number `rank` of a COM object; OSError if it fails."""
    methods = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *[ctypes.c_void_p] * len(args))(methods[rank])(store, *args)


@contextmanager
def properties(target: int | Path):
    """Property store of a window (its handle) or of a shortcut file."""
    started = ctypes.windll.ole32.CoInitialize(None) >= 0  # negative: this thread already uses COM another way
    store, shell = ctypes.c_void_p(), ctypes.oledll.shell32
    try:
        if isinstance(target, Path):
            shell.SHGetPropertyStoreFromParsingName(ctypes.c_wchar_p(str(target)), None, _READ_WRITE, _guid(_STORE), ctypes.byref(store))
        else:
            shell.SHGetPropertyStoreForWindow(ctypes.c_void_p(target), _guid(_STORE), ctypes.byref(store))
        yield store
    finally:
        if store:
            call(store, _RELEASE)
        if started:
            ctypes.windll.ole32.CoUninitialize()


def write(target: int | Path, values: dict[int, str | None]) -> None:
    """Set properties of a window or of a shortcut (None: removed)."""
    with properties(target) as store:
        for number, text in values.items():
            value = PropertyValue(kind=_EMPTY if text is None else _TEXT, text=text)
            call(store, _SET_VALUE, ctypes.byref(PropertyKey(_guid(_GROUP), number)), ctypes.byref(value))
        call(store, _COMMIT)


def name_process() -> None:
    """To call before the first window."""
    if os.name != "nt":
        return
    try:
        ctypes.oledll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
    except (OSError, AttributeError) as e:
        log.warning("Taskbar: own button not available (%s)", e)


def tag_shortcut(path: Path) -> None:
    """The shortcut, pinned, and the window it opens share one button."""
    write(path, {ID: APP_ID})


def tag_window(window) -> None:
    """Make "Pin to taskbar" on the running window keep the icon and start OpenStride again. The properties are removed
    when the window closes, as Windows asks."""
    if os.name != "nt":
        return
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    command = subprocess.list2cmdline([str(pythonw if pythonw.exists() else sys.executable), str(ROOT / "run.py")])
    values = {RELAUNCH_COMMAND: command, RELAUNCH_NAME: NAME, RELAUNCH_ICON: f"{ICON},0", ID: APP_ID}

    def apply(texts: dict[int, str | None]) -> None:
        try:
            write(window.native.Handle.ToInt64(), texts)
        except Exception as e:  # noqa: BLE001 - .NET errors included: the window opens without it
            log.warning("Taskbar: pin of the window not prepared (%s)", e)

    window.events.before_show += lambda: apply(values)
    window.events.closing += lambda: apply(dict.fromkeys(values))
