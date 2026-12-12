"""Create a Windows shortcut (.lnk) that starts OpenStride without a console window, with its icon.

The shortcut points to this copy of the repository with absolute paths: it can then be moved
anywhere (desktop, Start menu folder, taskbar). Run again after moving the repository.

Usage (or double-click create_shortcut.bat at the root of the repository):
    .venv/Scripts/python scripts/create_shortcut.py            # on the desktop
    .venv/Scripts/python scripts/create_shortcut.py --folder D:/Somewhere
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "assets" / "icons" / "openstride.ico"
NAME = "OpenStride.lnk"

# WScript.Shell builds the .lnk; paths come through environment variables (no quoting issue with spaces)
PS_SCRIPT = r"""
$folder = $env:OS_FOLDER
if (-not $folder) { $folder = [Environment]::GetFolderPath('Desktop') }
$path = Join-Path $folder $env:OS_NAME
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($path)
$link.TargetPath = $env:OS_TARGET
$link.Arguments = '"' + $env:OS_SCRIPT + '"'
$link.WorkingDirectory = $env:OS_ROOT
$link.IconLocation = $env:OS_ICON + ',0'
$link.Description = 'OpenStride - running coach'
$link.Save()
Write-Output $path
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", help="folder of the shortcut (default: the desktop)")
    args = parser.parse_args()
    if os.name != "nt":
        print("Windows only.")
        return 1
    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        print(f"Python environment not found ({pythonw}): create it first (README > Get started).")
        return 1
    env = {**os.environ, "OS_FOLDER": args.folder or "", "OS_NAME": NAME, "OS_TARGET": str(pythonw),
           "OS_SCRIPT": str(ROOT / "run.py"), "OS_ROOT": str(ROOT), "OS_ICON": str(ICON)}
    result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS_SCRIPT],
                            env=env, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stderr.strip() or "Shortcut not created.")
        return 1
    print(f"Shortcut created: {result.stdout.strip()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
