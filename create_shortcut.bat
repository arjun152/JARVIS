@echo off
REM Puts a JARVIS icon on your Desktop and in the Start menu (double-click it to open the app).
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
    echo Run setup.bat first.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; foreach($f in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){ $s=$w.CreateShortcut($f+'\JARVIS.lnk'); $s.TargetPath='%~dp0.venv\Scripts\pythonw.exe'; $s.Arguments='main.py --app'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0assets\jarvis.ico'; $s.Description='JARVIS voice assistant'; $s.Save() }"
echo Done: JARVIS is now on your Desktop and in the Start menu.
pause
