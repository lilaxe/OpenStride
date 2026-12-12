@echo off
rem Creates an OpenStride shortcut (icon, no console window) on the desktop: double-click this file.
rem The shortcut can then be moved anywhere. See README > Get started.
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\create_shortcut.py" %*
pause
