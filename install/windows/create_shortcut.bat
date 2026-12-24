@echo off
rem Creates the OpenStride shortcut (icon, no console window) on the desktop: double-click this file.
rem It can then be moved anywhere, or pinned to the taskbar. Another folder: create_shortcut.bat --folder D:\Somewhere
setlocal
set "PYTHON=%~dp0..\..\.venv\Scripts\python.exe"
if exist "%PYTHON%" (
  "%PYTHON%" "%~dp0create_shortcut.py" %*
) else (
  echo OpenStride is not installed yet: run install.bat first.
)
echo.
pause
