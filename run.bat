@echo off
REM Runs JARVIS inside its virtual environment. Pass any arguments through.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Virtual environment missing. Run setup.bat first.
    exit /b 1
)
.venv\Scripts\python.exe main.py %*
