@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
py -3.12 -m venv .venv
if errorlevel 1 (
  echo Install Python 3.12 x64 with the Python launcher from python.org, then try again.
  pause
  exit /b 1
)
:deps
if exist ".venv\guard-installed.txt" (
  fc /b requirements.txt ".venv\guard-installed.txt" >nul
  if not errorlevel 1 goto serve
)
echo Installing GUARD dependencies. The first run requires internet access.
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
copy /y requirements.txt ".venv\guard-installed.txt" >nul
:serve
".venv\Scripts\python.exe" run_local.py
if errorlevel 1 goto fail
exit /b
:fail
echo GUARD could not start. See the message above.
pause
exit /b 1
