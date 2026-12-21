@echo off
REM Opens the JARVIS app window (no console window).
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
    echo Virtual environment missing. Run setup.bat first.
    pause
    exit /b 1
)
start "" .venv\Scripts\pythonw.exe main.py --app
