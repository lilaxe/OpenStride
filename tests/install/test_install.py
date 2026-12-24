"""Installation folder: install/install.py (Windows and macOS), the files to double-click and the shortcuts."""

import importlib.util
import io
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(path):
    spec = importlib.util.spec_from_file_location(path.replace("/", "_"), ROOT / "install" / f"{path}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


install, mac_app = _load("install"), _load("mac/create_shortcut")
NOTICE = "Could not find platform independent libraries <prefix>"


def test_python_notice_kept_in_the_log_only():
    """The notice some Python installations print at each start is in the log, not in the window."""
    log, shown = io.StringIO(), []
    install.run([sys.executable, "-c", f"print('{NOTICE}'); print('done')"], log, lambda line: shown.append(line.strip()))
    assert NOTICE in log.getvalue()
    assert shown == ["done"]


def test_failed_step_gives_its_reason():
    """A command that fails stops the installation with the end of its output, without the notice."""
    with pytest.raises(install.StepError) as error:
        install.run([sys.executable, "-c", f"print('{NOTICE}'); print('no network'); raise SystemExit(1)"], io.StringIO())
    assert str(error.value) == "no network"


@pytest.mark.parametrize("line, text", [
    ("Collecting uvicorn[standard]>=0.30 (from -r requirements.txt)", "uvicorn"),
    ("Installing collected packages: a, b", "installing the files..."),
    ("  Using cached x.whl", None)])
def test_pip_progress(line, text):
    """The window shows the name of each library, not the details of pip."""
    assert install.progress(line) == text


def test_mac_application_starts_this_folder(tmp_path):
    """OpenStride.app holds a start script on this repository, quoted when the path has a space, and replaces an
    earlier one."""
    for _ in range(2):
        app = mac_app.build(tmp_path, Path("/Applications/My Apps/OpenStride"))
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    script = (app / "Contents" / "MacOS" / info["CFBundleExecutable"]).read_bytes().decode()
    assert "exec '/Applications/My Apps/OpenStride/.venv/bin/python' run.py" in script
    assert "\r" not in script and script.startswith("#!/bin/bash\n")


@pytest.mark.parametrize("system, extension", [("windows", ".bat"), ("mac", ".command")])
def test_each_system_has_its_two_files(system, extension):
    """Installation and shortcut for each system; the files they start exist, from the root of the repository."""
    folder = ROOT / "install" / system
    assert {f.stem for f in folder.glob(f"*{extension}")} == {"install", "create_shortcut"}
    assert install.ROOT == mac_app.ROOT == ROOT
    for f in folder.glob(f"*{extension}"):
        text = f.read_text(encoding="utf-8")
        assert "../.." in text.replace("\\", "/")
        for script in re.findall(r"install[\\/][\w\\/]*\.py", text):
            assert (ROOT / script.replace("\\", "/")).is_file(), script


def test_mac_files_have_unix_line_endings():
    """bash does not run a file with Windows line endings."""
    assert not [f.name for f in (ROOT / "install" / "mac").glob("*.command") if b"\r" in f.read_bytes()]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows files")
def test_shortcut_file_says_when_openstride_is_not_installed(tmp_path):
    """create_shortcut.bat before the installation: what to do, instead of a path error."""
    target = tmp_path / "install" / "windows"
    target.mkdir(parents=True)
    shutil.copy(ROOT / "install" / "windows" / "create_shortcut.bat", target)
    done = subprocess.run(["cmd", "/c", str(target / "create_shortcut.bat")], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=30)
    assert "run install.bat first" in done.stdout and not done.stderr
