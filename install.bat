@echo off
rem OpenStride installation (Windows): double-click this file.
rem   1. finds Python 3.10+   2. creates the environment .venv   3. installs the libraries
rem   4. creates private\.env from .env.example (if absent)   5. creates the desktop shortcut
rem Can be run again at any time: it keeps .venv and private\.env, and updates the libraries.
rem Arguments go to the shortcut step, e.g. install.bat --folder D:\Somewhere (default: the desktop).
setlocal
cd /d "%~dp0"

echo == OpenStride installation ==
echo.

rem --- 1. Python 3.10+ : the "py" launcher first, then "python" (the Microsoft Store alias fails the test) ---
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.10 or later not found.
  echo Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this file again.
  goto :fail
)
for /f "delims=" %%v in ('%PY% -c "import sys; print(sys.version.split()[0])"') do echo [1/5] Python %%v found ^(%PY%^)

rem --- 2. environment ---
if exist ".venv\Scripts\python.exe" (
  echo [2/5] Environment .venv already present: kept
) else (
  echo [2/5] Creating the environment .venv ...
  %PY% -m venv .venv || goto :fail
)

rem --- 3. libraries ---
echo [3/5] Installing the libraries ^(requirements.txt^) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet --disable-pip-version-check || goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet --disable-pip-version-check || goto :fail

rem --- 4. private settings ---
if not exist "private" mkdir "private"
if exist "private\.env" (
  echo [4/5] Settings private\.env already present: kept
) else (
  copy /y ".env.example" "private\.env" >nul || goto :fail
  echo [4/5] Settings created: private\.env ^(fill in the activity source, see README^)
)

rem --- 5. shortcut ---
echo [5/5] Desktop shortcut ...
".venv\Scripts\python.exe" scripts\create_shortcut.py %* || goto :fail

echo.
echo Installation complete. Start OpenStride with the desktop shortcut, or:
echo   .venv\Scripts\python.exe run.py
echo.
pause
exit /b 0

:fail
echo.
echo Installation stopped: see the message above.
pause
exit /b 1
