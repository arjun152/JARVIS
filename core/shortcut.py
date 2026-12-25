"""Puts a JARVIS icon on the Desktop and in the Start menu (the shortcut opens the app window, no console)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _ps(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def script(root: Path, python: str) -> str:
    """The PowerShell that writes the two .lnk files."""
    pythonw = Path(python).with_name("pythonw.exe")
    target = pythonw if pythonw.exists() else Path(python)
    return (
        "$w = New-Object -ComObject WScript.Shell; "
        "foreach ($f in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) { "
        "$s = $w.CreateShortcut($f + '\\JARVIS.lnk'); "
        f"$s.TargetPath = {_ps(str(target))}; "
        f"$s.Arguments = {_ps(chr(34) + str(root / 'main.py') + chr(34) + ' --app')}; "
        f"$s.WorkingDirectory = {_ps(str(root))}; "
        f"$s.IconLocation = {_ps(str(root / 'assets' / 'jarvis_inverted.ico'))}; "
        "$s.Description = 'JARVIS voice assistant'; $s.Save() }"
    )


def ensure(root: Path | None = None) -> tuple[bool, str]:
    """Create (or refresh) the shortcuts. Returns (ok, message)."""
    if os.name != "nt":
        return False, "Shortcuts are only made on Windows."
    if getattr(sys, "frozen", False):          # installed with JARVIS-Setup.exe, which makes the shortcuts
        return True, "The installer already made the shortcuts."
    root = root or Path(__file__).resolve().parent.parent
    if not (root / "assets" / "jarvis.ico").exists():
        return False, "The icon file is missing (assets/jarvis.ico)."
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script(root, sys.executable)],
            capture_output=True, text=True, timeout=30, creationflags=0x08000000)       # no console flash
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Couldn't create the shortcut: {exc}"
    if done.returncode != 0:
        return False, "Couldn't create the shortcut: " + (done.stderr.strip()[:160] or "PowerShell failed")
    return True, "Shortcut created."
