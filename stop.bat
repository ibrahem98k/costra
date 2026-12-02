@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo COSTRA has not been set up here.
  exit /b 1
)
".venv\Scripts\python.exe" manage.py stop_costra
exit /b %errorlevel%
