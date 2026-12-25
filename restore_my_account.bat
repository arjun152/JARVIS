@echo off
REM Puts back the profile and paired phones saved by test_first_run.bat.
set "A=%APPDATA%\Jarvis\account.json"
set "P=%~dp0paired_phones.json"
echo Close JARVIS completely first, then
pause
if exist "%A%.backup" move /y "%A%.backup" "%A%" >nul
if exist "%P%.backup" move /y "%P%.backup" "%P%" >nul
echo Restored.
pause
