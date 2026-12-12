@echo off
setlocal
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Missing Python environment. See README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" dashboard.py --port 8766 --open
if errorlevel 1 pause
