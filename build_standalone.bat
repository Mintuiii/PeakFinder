@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Building PeakFinder.exe
echo ============================================

where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js/npm was not found.
    pause
    exit /b 1
)
where py >nul 2>nul
if not errorlevel 1 (set "PYCMD=py -3") else (set "PYCMD=python")

%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 (
    echo [ERROR] Peak Finder requires Python 3.11 or newer.
    pause
    exit /b 1
)

pushd frontend
call npm ci
if errorlevel 1 goto :failed
call npm run build
if errorlevel 1 goto :failed
popd

if not exist "backend\.venv-build\Scripts\python.exe" (
    %PYCMD% -m venv backend\.venv-build
    if errorlevel 1 goto :failed
)
call backend\.venv-build\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r backend\requirements-build.txt
if errorlevel 1 goto :failed

python -m PyInstaller --noconfirm --clean peak_finder.spec
if errorlevel 1 goto :failed

echo.
echo Build complete: dist\PeakFinder.exe
echo.
pause
exit /b 0

:failed
popd 2>nul
echo.
echo [ERROR] Build failed. Review the output above.
pause
exit /b 1
