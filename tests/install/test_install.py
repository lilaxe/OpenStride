"""Installation scripts: scripts/install.py (Windows and macOS) and scripts/create_mac_app.py."""

import importlib.util
import io
import plistlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


install, mac_app = _load("install"), _load("create_mac_app")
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
