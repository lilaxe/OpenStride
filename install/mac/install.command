#!/bin/bash
# OpenStride installation (macOS): bash install/mac/install.command (see README > Get started).
# Finds Python 3.10+, then install/install.py creates the environment, installs the libraries and makes OpenStride.app.
# Can be run again at any time. Arguments go to install/install.py, e.g. --folder ~/Applications (default: the desktop).
cd "$(dirname "$0")/../.." || exit 1
echo "== OpenStride installation =="
echo

ok() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; }

PY=""
for candidate in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
                 /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3)"; do
  # /usr/bin/python3 opens an Apple installation window when the developer tools are absent
  if [ "$candidate" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
  if [ -x "$candidate" ] && ok "$candidate"; then PY="$candidate"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.10 or later not found."
  echo "Install it from https://www.python.org/downloads/ then run this file again."
  exit 1
fi

errors="$(mktemp)"
"$PY" install/install.py "$@" 2>"$errors"
code=$?
if [ $code -ne 0 ]; then grep -v "platform independent libraries" "$errors"; echo; echo "Installation stopped: see the message above."; fi
rm -f "$errors"
exit $code
