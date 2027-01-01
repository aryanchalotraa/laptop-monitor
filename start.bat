@echo off
rem Runs the server in this window, setting up Python packages on first use.
cd /d "%~dp0backend"
if exist .venv\Scripts\python.exe goto packages

python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH", then try again.
  exit /b 1
)
echo First run: setting up, this can take a minute...
python -m venv .venv || exit /b 1

:packages
.venv\Scripts\python -c "import fastapi, uvicorn, psutil" 2>nul && goto run
.venv\Scripts\python -m pip install -r requirements.txt || exit /b 1

:run
echo Open http://localhost:8000
.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log --no-server-header
