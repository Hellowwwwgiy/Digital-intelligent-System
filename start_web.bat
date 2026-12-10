@echo off
rem Start the course platform web UI (FastAPI + static page).
rem Every run stops the old instance on port 8765 and starts a fresh one,
rem so code changes and demo data always take effect.
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
set "PORT=8765"

if not exist "%PY%" (
    echo [setup] creating virtual environment ...
    python -m venv .venv
    if errorlevel 1 goto fail
    "%PY%" -m pip install -q -r lab2\requirements.txt
    if errorlevel 1 goto fail
)

"%PY%" -c "import fastapi, uvicorn" 2>nul
if errorlevel 1 (
    echo [setup] installing web dependencies ...
    "%PY%" -m pip install -q -r lab2\requirements.txt
    if errorlevel 1 goto fail
)

rem Stop any instance already listening on the port so the new code is used
for /f "tokens=5" %%P in ('netstat -ano ^| findstr /r /c:":%PORT% .*LISTENING"') do (
    echo [refresh] stopping old server pid %%P ...
    taskkill /f /pid %%P >nul 2>&1
)
ping -n 2 127.0.0.1 >nul

echo [start] launching server on http://127.0.0.1:%PORT%
start "course-platform" "%PY%" -m uvicorn app:app --host 127.0.0.1 --port %PORT% --app-dir lab2\web

rem Wait until the health endpoint answers (max 20 seconds)
set "READY="
for /l %%I in (1,1,20) do (
    if not defined READY (
        "%PY%" -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:%PORT%/api/health',timeout=1)" >nul 2>&1
        if not errorlevel 1 (
            set "READY=1"
        ) else (
            ping -n 2 127.0.0.1 >nul
        )
    )
)
if not defined READY (
    echo [FAILED] server did not become ready, check the course-platform window.
    pause
    exit /b 1
)

rem Cache-busting query forces the browser to reload the latest page
start "" "http://127.0.0.1:%PORT%/?v=%RANDOM%"
echo [ready] http://127.0.0.1:%PORT%  (data reset to seed state)
exit /b 0

:fail
echo [FAILED] see the error above.
pause
exit /b 1
