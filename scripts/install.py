"""OpenStride installation, shared by install.bat (Windows) and install.command (macOS). Python standard library only.

Creates .venv, installs requirements.txt, creates private/.env from .env.example (if absent), then the shortcut:
a .lnk on Windows, OpenStride.app on macOS (made on this computer). Can be run again at any time: .venv and private/.env
are kept, the libraries updated.

Python and pip notices that need no action are left out of the window (some Python 3.14 installations print "Could not
find platform independent libraries <prefix>" at each start); everything goes to private/install.log, and the last lines
are shown when a step fails.

Usage: python scripts/install.py [--folder <folder of the shortcut>] [--no-shortcut]
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_PYTHON = (3, 10)
STEPS = 4
NOISE = ("platform independent libraries", "platform dependent libraries", "[notice]", "DEPRECATION:")
PREFIX_NOTICE = NOISE[0]
TAIL = 12  # lines shown when a step fails


def venv_python(root: Path = ROOT) -> Path:
    return root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def is_noise(line: str) -> bool:
    return not line.strip() or any(n in line for n in NOISE)


def progress(line: str) -> str | None:
    """Short text shown for a line of pip, None for the lines kept in the log only."""
    words = line.split()
    if line.startswith("Collecting ") and len(words) > 1:
        return words[1].split("[")[0].split(">")[0].split("=")[0].split("<")[0].split(";")[0]
    return "installing the files..." if line.startswith("Installing collected packages") else None


class StepError(Exception):
    """A step failed; the message is the end of its output."""


def run(command: list, log, show=lambda line: None) -> None:
    """Run a command: its output goes to the log, `show` sees each line; StepError if it fails."""
    log.write(f"\n> {' '.join(map(str, command))}\n")
    lines = []
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    with subprocess.Popen([str(c) for c in command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", cwd=ROOT, env=env) as process:
        for line in process.stdout:
            log.write(line)
            if not is_noise(line):
                lines.append(line.rstrip())
                show(line)
    log.flush()
    if process.returncode != 0:
        raise StepError("\n".join(lines[-TAIL:]) or f"exit code {process.returncode}")


def say(step: int, text: str) -> None:
    print(f"[{step}/{STEPS}] {text}", flush=True)


def environment(log) -> None:
    python = venv_python()
    if python.exists():
        try:
            run([python, "-m", "pip", "--version"], log)
            say(1, "Environment .venv already present: kept")
            return
        except (StepError, OSError):  # the Python it was made with has been removed or replaced
            say(1, "Environment .venv no longer works: created again ...")
            run([sys.executable, "-m", "venv", "--clear", ".venv"], log)
            return
    say(1, "Creating the environment .venv ...")
    run([sys.executable, "-m", "venv", ".venv"], log)


def libraries(log) -> None:
    say(2, "Installing the libraries (a few minutes the first time) ...")
    seen = set()

    def show(line: str) -> None:
        name = progress(line)
        if name and name not in seen:
            seen.add(name)
            print(f"      {name}", flush=True)

    python = venv_python()
    run([python, "-m", "pip", "install", "--upgrade", "pip"], log)
    run([python, "-m", "pip", "install", "-r", "requirements.txt"], log, show)


def settings() -> None:
    target = ROOT / "private" / ".env"
    if target.exists():
        say(3, "Settings private/.env already present: kept")
        return
    shutil.copyfile(ROOT / ".env.example", target)
    say(3, "Settings created: private/.env (activity source: see README)")


def shortcut(log, folder: str | None) -> None:
    say(4, "Shortcut ...")
    script = "create_shortcut.py" if os.name == "nt" else "create_mac_app.py"
    run([venv_python(), ROOT / "scripts" / script, *(["--folder", folder] if folder else [])], log,
        lambda line: print(f"      {line.rstrip()}", flush=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", help="folder of the shortcut (default: the desktop)")
    parser.add_argument("--no-shortcut", action="store_true")
    args = parser.parse_args()
    if sys.version_info < MIN_PYTHON:
        print("Python 3.10 or later is needed.")
        return 1
    print(f"Python {sys.version.split()[0]}", flush=True)
    log_path = ROOT / "private" / "install.log"
    log_path.parent.mkdir(exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        try:
            environment(log)
            libraries(log)
            settings()
            if not args.no_shortcut:
                shortcut(log, args.folder)
        except (StepError, OSError) as error:
            print(f"\nThis step failed:\n{error}\n\nFull log: {log_path}", flush=True)
            log.flush()
            if PREFIX_NOTICE in log_path.read_text(encoding="utf-8"):
                print("This Python installation does not find its own files: uninstall it, install the latest version from "
                      "https://www.python.org/downloads/, then run the installation again.", flush=True)
            return 1
    print("\nInstallation complete: open OpenStride with its shortcut.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
