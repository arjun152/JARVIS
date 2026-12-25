@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Put this file in your jarvis folder, next to main.py. Run setup.bat first if needed. & pause & exit /b 1)
.venv\Scripts\python.exe -m pip install pyautogui cryptography "qrcode[pil]"
if errorlevel 1 (echo Install failed. Send a screenshot of this window.) else (echo Done. Close JARVIS completely, then run phone.bat.)
pause
