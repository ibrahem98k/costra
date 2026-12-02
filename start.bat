@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  exit /b 1
)
set "COSTRA_PORT=%~1"
if not defined COSTRA_PORT set "COSTRA_PORT=8000"
echo Starting COSTRA on loopback. Stop with Ctrl+C or stop.bat.
".venv\Scripts\python.exe" manage.py start_costra --open --port "%COSTRA_PORT%"
exit /b %errorlevel%
