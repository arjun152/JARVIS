"""Creates a one-click Windows Desktop shortcut (JARVIS.lnk) for the JARVIS UI."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _find_pythonw() -> Path:
    exe = Path(sys.executable).resolve()
    candidate = exe.with_name("pythonw.exe")
    return candidate if candidate.exists() else exe


def _desktop_dir() -> Path:
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        desktop = Path(user_profile) / "Desktop"
        if desktop.exists():
            return desktop
    return Path.home() / "Desktop"


def create_shortcut(wake: bool = True, shortcut_name: str = "JARVIS.lnk") -> Path:
    if os.name != "nt":
        raise RuntimeError("Desktop .lnk shortcut creation is supported on Windows.")

    project_dir = Path(__file__).resolve().parent
    pythonw = _find_pythonw()
    desktop = _desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    lnk_path = desktop / shortcut_name

    args = "main.py --ui --wake" if wake else "main.py --ui"
    icon_path = project_dir / "assets" / "jarvis.ico"
    icon_line = f'$s.IconLocation = "{icon_path}";' if icon_path.exists() else ""

    ps_script = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s = $ws.CreateShortcut("{lnk_path}"); '
        f'$s.TargetPath = "{pythonw}"; '
        f'$s.Arguments = "{args}"; '
        f'$s.WorkingDirectory = "{project_dir}"; '
        f'$s.Description = "Launch JARVIS Personal Assistant"; '
        f'{icon_line} '
        f'$s.Save()'
    )

    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return lnk_path


def main() -> int:
    wake = "--no-wake" not in sys.argv[1:]
    try:
        path = create_shortcut(wake=wake)
    except Exception as exc:
        print(f"Failed to create desktop shortcut: {exc}")
        return 1
    print(f"Created desktop shortcut: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())