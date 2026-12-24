#!/bin/bash
# Creates OpenStride.app on the desktop: bash create_shortcut.command
# It can then be moved anywhere, or kept in the Dock. Another folder: --folder ~/Applications
cd "$(dirname "$0")/../.." || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "OpenStride is not installed yet: run install.command first."
  exit 1
fi
exec .venv/bin/python install/mac/create_shortcut.py "$@"
