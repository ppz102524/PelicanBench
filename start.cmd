@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -B start.py %*
) else (
  python -B start.py %*
)
if errorlevel 1 pause
