@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  if defined COSTRA_PYTHON (
    "%COSTRA_PYTHON%" -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" || exit /b 1
    "%COSTRA_PYTHON%" -m venv .venv || exit /b 1
  ) else (
    where py >nul 2>nul
    if errorlevel 1 (
      echo Install Python 3.12 with the Windows Python launcher, or set COSTRA_PYTHON to the full path to Python 3.12.
      exit /b 1
    )
    py -3.12 -m venv .venv || exit /b 1
  )
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || exit /b 1
".venv\Scripts\python.exe" scripts\init_local.py || exit /b 1
".venv\Scripts\python.exe" manage.py migrate --noinput || exit /b 1
".venv\Scripts\python.exe" manage.py setup_admin || exit /b 1
if /i "%~1"=="--demo" (
  ".venv\Scripts\python.exe" manage.py seed_costra || exit /b 1
)
".venv\Scripts\python.exe" manage.py check || exit /b 1
echo Run start.bat and sign in with the administrator you configured.
