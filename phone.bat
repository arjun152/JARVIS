@echo off
REM Opens JARVIS with the phone page switched on. Use only on your own Wi-Fi or Tailscale.
cd /d "%~dp0"
set JARVIS_PHONE=1
call JARVIS.bat
