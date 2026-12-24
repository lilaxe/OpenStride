"""Icon and button of OpenStride on the Windows taskbar (app/system/taskbar.py)."""

import ctypes
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from webview.event import Event

from app.system import taskbar

ROOT = Path(__file__).resolve().parents[2]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows taskbar")


def _read(target, number):
    """Text of a property, None when absent (IPropertyStore::GetValue, method 5)."""
    value = taskbar.PropertyValue()
    with taskbar.properties(target) as store:
        taskbar.call(store, 5, ctypes.byref(taskbar.PropertyKey(taskbar._guid(taskbar._GROUP), number)), ctypes.byref(value))
        return value.text if value.kind == taskbar._TEXT else None


@pytest.fixture
def window():
    """A real window, never displayed, with the events of pywebview."""
    user32 = ctypes.windll.user32
    user32.CreateWindowExW.restype = ctypes.c_void_p
    handle = user32.CreateWindowExW(0, "STATIC", "test", 0, 0, 0, 10, 10, None, None, None, None)
    assert handle
    native = SimpleNamespace(Handle=SimpleNamespace(ToInt64=lambda: handle))
    yield SimpleNamespace(handle=handle, native=native, events=SimpleNamespace(before_show=Event(None, True), closing=Event(None, True)))
    user32.DestroyWindow(ctypes.c_void_p(handle))


@windows_only
@pytest.mark.skipif(not (ROOT / ".venv" / "Scripts" / "pythonw.exe").exists(), reason="shortcut of the .venv environment")
def test_shortcut_shares_the_button_of_the_window(tmp_path):
    """The shortcut made by the script has the identifier of the window, the icon and the start command; a folder name
    with accents works."""
    folder = tmp_path / "Été à vélo"
    folder.mkdir()
    done = subprocess.run([sys.executable, str(ROOT / "install" / "windows" / "create_shortcut.py"), "--folder", str(folder)],
                          capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert _read(folder / "OpenStride.lnk", taskbar.ID) == taskbar.APP_ID


@windows_only
def test_running_window_can_be_pinned(window):
    """Pinned from the running window: same icon, and a command that starts run.py. Removed when it closes."""
    taskbar.tag_window(window)
    window.events.before_show.set()
    assert _read(window.handle, taskbar.ID) == taskbar.APP_ID
    assert str(ROOT / "run.py") in _read(window.handle, taskbar.RELAUNCH_COMMAND)
    icon, _, index = _read(window.handle, taskbar.RELAUNCH_ICON).rpartition(",")
    assert Path(icon).is_file() and index == "0"
    assert not window.events.closing.set()  # True would keep the window open
    assert _read(window.handle, taskbar.ID) is None


@windows_only
def test_window_opens_without_the_taskbar(window, caplog):
    """A failure is logged, never raised: the application starts all the same."""
    window.native = None
    taskbar.tag_window(window)
    window.events.before_show.set()
    assert "Taskbar" in caplog.text


def test_both_windows_have_the_icon(monkeypatch):
    """The application and its "port in use" message open with the same icon and title."""
    from app import main

    opened = []
    monkeypatch.setattr(main.webview, "create_window", lambda title, **kw: opened.append(title))
    monkeypatch.setattr(main.webview, "start", lambda **kw: opened.append(kw["icon"]))
    monkeypatch.setattr(main.taskbar, "name_process", lambda: None)
    monkeypatch.setattr(main.taskbar, "tag_window", lambda window: None)
    monkeypatch.setattr(main, "_port_free", lambda *a: False)
    main.main()
    assert opened == ["OpenStride", str(taskbar.ICON) if sys.platform == "win32" else None]
    assert taskbar.ICON.is_file()
