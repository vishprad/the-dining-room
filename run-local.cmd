@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=%~dp0..\restaurant-mvp\.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo Python environment is missing. Run run-local.ps1 to set it up.
  pause
  exit /b 1
)
set "PORT=8000"
if not "%~1"=="" set "PORT=%~1"
echo Customer: http://127.0.0.1:%PORT%/t/4
echo Staff: http://127.0.0.1:%PORT%/staff
echo Inventory Forecast Dashboard: http://127.0.0.1:%PORT%/staff/forecast.html
echo Keep this window open while using the dashboard.
"%PYTHON%" -m uvicorn --app-dir "%~dp0." backend.app:app --host 127.0.0.1 --port %PORT%
if errorlevel 1 pause



