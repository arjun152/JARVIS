@echo off
REM One-time setup: creates a virtual environment and installs dependencies.
cd /d "%~dp0"
if not exist .venv (
    python -m venv .venv
    if errorlevel 1 (echo Failed to create virtual environment & exit /b 1)
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.lock
if errorlevel 1 (echo Dependency install failed & exit /b 1)
python -c "from openwakeword.utils import download_models; download_models(['hey_jarvis_v0.1'])"
if errorlevel 1 (echo Wake word model download failed & exit /b 1)
python -c "from voice.name_spotter import download; download()"
if errorlevel 1 (echo Name wake model download failed. It will be retried when you rename the assistant.)
echo.
echo Setup complete. Next: run.bat --check
