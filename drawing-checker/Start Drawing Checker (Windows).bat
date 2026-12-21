@echo off
rem Double-click to start Drawing Checker. The first start takes a minute to set up.
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
if not exist ".venv\Scripts\python.exe" (
  echo Setting up for the first time...
  %PY% -m venv .venv
  if errorlevel 1 goto nopython
)
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m drawcheck
goto end
:nopython
echo.
echo Python was not found. Install it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH" during install), then double-click this file again.
goto end
:failed
echo.
echo Setup failed. Check the internet connection and try again.
:end
pause
