@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Building PeakFinder-Portable.exe
echo ============================================
echo.
echo This build stores its database in PeakFinderData
echo next to the EXE. Move both together after first use.
echo.

where py >nul 2>nul
if not errorlevel 1 (set "PYCMD=py -3") else (set "PYCMD=python")

%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 (
    echo [ERROR] Python 3.11 or newer was not found.
    pause
    exit /b 1
)

if not exist "frontend\dist\index.html" (
    echo [ERROR] The prebuilt frontend is missing.
    echo Run build_frontend.bat first, then retry.
    pause
    exit /b 1
)

if not exist ".venv-portable-build\Scripts\python.exe" (
    %PYCMD% -m venv .venv-portable-build
    if errorlevel 1 goto :failed
)
call .venv-portable-build\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r backend\requirements-build.txt
if errorlevel 1 goto :failed

python -m PyInstaller --noconfirm --clean peak_finder_portable.spec
if errorlevel 1 goto :failed

echo.
echo Build complete: dist\PeakFinder-Portable.exe
echo.
echo The EXE is portable. After it runs, keep the generated
echo PeakFinderData folder beside it when moving computers.
echo You can also export a .pfbackup from Settings.
echo.
pause
exit /b 0

:failed
echo.
echo [ERROR] Portable build failed. Review the output above.
pause
exit /b 1
