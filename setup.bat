@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Peak Finder - one-time local setup
echo ============================================
echo.

where py >nul 2>nul
if not errorlevel 1 (
    set "PYCMD=py -3"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo [ERROR] Python 3.11 or newer was not found.
        echo Install Python from https://python.org and run this file again.
        pause
        exit /b 1
    )
    set "PYCMD=python"
)

%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 (
    echo [ERROR] Peak Finder requires Python 3.11 or newer.
    echo Install a current 64-bit Python release and run this file again.
    pause
    exit /b 1
)

if not exist "frontend\dist\index.html" (
    echo [ERROR] The bundled frontend is missing.
    echo Re-extract the complete Peak Finder folder, or run build_frontend.bat.
    pause
    exit /b 1
)

echo [1/3] Creating the private Python environment...
%PYCMD% -m venv backend\.venv
if errorlevel 1 goto :failed

echo [2/3] Installing Peak Finder...
call backend\.venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
if errorlevel 1 goto :failed

echo [3/3] Setup complete.
echo.
echo Double-click run.bat. Account setup now happens inside the app.
echo.
pause
exit /b 0

:failed
echo.
echo [ERROR] Setup did not finish. Review the message above and try again.
pause
exit /b 1
