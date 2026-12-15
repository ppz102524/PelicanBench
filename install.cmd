@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Python ready. You can now open start.cmd to run the offline demo.
choice /m "Install local Playwright via npm for real drawings"
if errorlevel 2 goto finish
call npm.cmd ci --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto failed
:finish
".venv\Scripts\python.exe" -B start.py --check
pause
exit /b 0
:failed
echo Installation failed. Check Python 3.11+, Node.js 20+ and your network, then read README.md.
pause
exit /b 1
