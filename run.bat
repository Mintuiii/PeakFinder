@echo off
setlocal
cd /d "%~dp0"

if not exist "backend\.venv\Scripts\python.exe" (
    echo Peak Finder needs its one-time setup first.
    call setup.bat
    if errorlevel 1 exit /b 1
)

"backend\.venv\Scripts\python.exe" -m backend.launcher
