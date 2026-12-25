@echo off
REM Makes JARVIS behave like a first launch. Your real profile is kept as a backup.
set "A=%APPDATA%\Jarvis\account.json"
set "P=%~dp0paired_phones.json"
echo Close JARVIS completely first, then
pause
if exist "%A%.backup" (del "%A%" 2>nul) else (if exist "%A%" ren "%A%" account.json.backup)
if exist "%P%.backup" (del "%P%" 2>nul) else (if exist "%P%" ren "%P%" paired_phones.json.backup)
echo Done. Open JARVIS to see the first-time setup.
echo Run restore_my_account.bat when you finish testing.
pause
