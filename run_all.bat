@echo off
rem Auto-run lab0, lab1 and lab2 in order. Keep this file ASCII-only for cmd compatibility.
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo [setup] creating virtual environment ...
    python -m venv .venv
    if errorlevel 1 goto fail
    "%PY%" -m pip install -q --upgrade pip
    "%PY%" -m pip install -q -r lab0\requirements.txt -r lab1\requirements.txt -r lab2\requirements.txt
    if errorlevel 1 goto fail
)

for %%L in (lab0 lab1 lab2) do (
    echo.
    echo ============================================================
    echo  running %%L ...
    echo ============================================================
    "%PY%" %%L\run_all.py
    if errorlevel 1 goto fail
)

echo.
echo All labs finished. Logs:
echo   lab0\lab0_run.log
echo   lab1\lab1_run.log
echo   lab2\lab2_run.log
pause
exit /b 0

:fail
echo.
echo [FAILED] see the error above.
pause
exit /b 1
