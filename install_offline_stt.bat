@echo off
REM Optional: free offline speech recognition (no cloud, no Groq limits for listening).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Run setup.bat first. & pause & exit /b 1)
.venv\Scripts\python.exe -m pip install -c requirements.lock -r requirements-offline.lock
if errorlevel 1 (echo Install failed & pause & exit /b 1)
echo.
echo Done. Speech now falls back to this automatically when the internet is down.
echo To use it always, start JARVIS and type:  /stt offline
echo The first use downloads a 75 MB model. For better accuracy later, set voice.speech_model to base.en in config.json.
pause
