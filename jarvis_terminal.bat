@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Run setup.bat first. & pause & exit /b 1)
where wt >nul 2>nul && (start "" wt -d "%cd%" cmd /k .venv\Scripts\python.exe main.py --tui --wake & exit /b)
.venv\Scripts\python.exe main.py --tui --wake
if errorlevel 1 pause
