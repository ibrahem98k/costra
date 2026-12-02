@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: restore.bat BACKUP-FILENAME.zip [--username ADMIN]
  exit /b 1
)
".venv\Scripts\python.exe" manage.py restore_costra %*
exit /b %errorlevel%
