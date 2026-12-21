"""Voice-related rows for the --check report."""
import os
import shutil

from voice import recorder


def report(cfg: dict) -> list[tuple[str, bool, str]]:
    rows = []
    try:
        devices = recorder.list_input_devices()
        default = next((name for _, name, is_default in devices if is_default), None)
        rows.append(("Microphone found", bool(devices),
                     f"{len(devices)} input device(s); default: {default}" if devices
                     else "no input devices. Plug in or enable a microphone."))
    except recorder.AudioError as exc:
        rows.append(("Microphone found", False, str(exc)))
    try:
        import keyboard  # noqa: F401
        rows.append(("Hotkey library", True, "keyboard installed"))
    except ImportError:
        rows.append(("Hotkey library", False, "missing. Run: .venv\\Scripts\\pip install -r requirements.txt"))
    rows.append(("Windows speech engine", os.name == "nt" and shutil.which("powershell") is not None,
                 "PowerShell available" if shutil.which("powershell") else "PowerShell not found"))
    return rows
