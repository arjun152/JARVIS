@echo off
cd /d "%~dp0"
set PY=py
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe
%PY% -m pip install cryptography "qrcode[pil]"
%PY% relay_agent.py
pause
