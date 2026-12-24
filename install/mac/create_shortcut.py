"""Create OpenStride.app (macOS): a double-click starts this copy of the repository, without a Terminal window.

The application is made on this computer and holds only a start script with absolute paths: it can be moved anywhere;
run again after moving the repository.

Usage: .venv/bin/python install/mac/create_shortcut.py [--folder <folder>]   (default: the desktop)
"""

import argparse
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ICON = ROOT / "assets" / "icons" / "openstride.png"


def build(folder: Path, root: Path = ROOT) -> Path:
    """Write the application in `folder` (an earlier one is replaced) and return its path."""
    app = folder / "OpenStride.app"
    if app.exists():
        shutil.rmtree(app)
    macos, resources = app / "Contents" / "MacOS", app / "Contents" / "Resources"
    macos.mkdir(parents=True)
    resources.mkdir()
    start = macos / "OpenStride"
    root_text = root.as_posix()
    start.write_text(f"#!/bin/bash\ncd {shlex.quote(root_text)} || exit 1\n"
                     f"exec {shlex.quote(root_text + '/.venv/bin/python')} run.py\n", encoding="utf-8", newline="\n")
    start.chmod(0o755)
    info = {"CFBundleName": "OpenStride", "CFBundleDisplayName": "OpenStride", "CFBundleIdentifier": "local.openstride",
            "CFBundleExecutable": "OpenStride", "CFBundlePackageType": "APPL", "CFBundleVersion": "1",
            "NSHighResolutionCapable": True,
            "LSArchitecturePriority": ["arm64", "x86_64"]}  # a script alone would start under Rosetta
    if sys.platform == "darwin" and ICON.exists():
        icns = resources / "openstride.icns"
        done = subprocess.run(["sips", "-z", "512", "512", "-s", "format", "icns", str(ICON), "--out", str(icns)],
                              capture_output=True)
        if done.returncode == 0 and icns.exists():
            info["CFBundleIconFile"] = icns.name
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info))
    return app


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", type=Path, default=Path.home() / "Desktop", help="folder of the application")
    args = parser.parse_args()
    if sys.platform != "darwin":
        print("macOS only.")
        return 1
    print(f"Application created: {build(args.folder)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
