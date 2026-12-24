@echo off
rem OpenStride installation (Windows): double-click this file.
rem Finds Python 3.10+, then install\install.py creates the environment .venv, installs the libraries, creates
rem private\.env (if absent) and the desktop shortcut.
rem Can be run again at any time: it keeps .venv and private\.env, and updates the libraries.
rem Arguments go to install\install.py, e.g. install.bat --folder D:\Somewhere (default: the desktop).
setlocal
cd /d "%~dp0..\.."

echo == OpenStride installation ==
echo.

rem --- Python 3.10+ : the "py" launcher first, then "python" (the Microsoft Store alias fails the test) ---
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.10 or later not found.
  echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this file again.
  goto :fail
)

rem --- the notices Python prints when it starts are kept aside, and shown only if the installation fails ---
set "ERRORS=%TEMP%\openstride-install-%RANDOM%.txt"
%PY% install\install.py %* 2>"%ERRORS%"
if errorlevel 1 (
  findstr /v /c:"platform independent libraries" "%ERRORS%"
  del "%ERRORS%" >nul 2>&1
  goto :fail
)
del "%ERRORS%" >nul 2>&1
echo.
pause
exit /b 0

:fail
echo.
echo Installation stopped: see the message above.
pause
exit /b 1
