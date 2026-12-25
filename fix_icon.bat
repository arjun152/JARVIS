@echo off
cd /d "%~dp0"
if not exist assets\jarvis.ico (echo Put this file inside your jarvis folder, next to main.py. & pause & exit /b 1)
copy /y assets\jarvis.ico assets\jarvis_dots.ico >nul
powershell -NoProfile -Command "$d=(Get-Location).Path; $s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\JARVIS.lnk'); $s.TargetPath=$d+'\.venv\Scripts\pythonw.exe'; $s.Arguments='main.py --app'; $s.WorkingDirectory=$d; $s.IconLocation=$d+'\assets\jarvis_dots.ico'; $s.Save()"
if errorlevel 1 (echo Something went wrong. Send a screenshot of this window.) else (echo Done. Press F5 on your desktop.)
pause
