"""Entry point of the installed JARVIS.exe: opens the app window when started without arguments."""
import importlib
import os
import pkgutil
import sys
from pathlib import Path

PACKAGES = ("ai", "automation", "browser", "core", "gesture", "remote", "skills", "ui", "voice")


def _log_output() -> None:
    """A windowed program has no console, so anything printed goes to a log file."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    folder = Path(os.environ.get("APPDATA") or Path.home()) / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    log = open(folder / "launcher.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def selftest() -> int:
    """Used by the build: every part of JARVIS must import inside the packaged program."""
    failed = 0
    try:  # first, so a broken NumPy reports its real error
        importlib.import_module("numpy")
    except Exception as exc:
        print(f"FAILED numpy: {exc!r}")
        return 1
    for package in PACKAGES:
        root = importlib.import_module(package)
        for found in pkgutil.walk_packages(root.__path__, package + "."):
            try:
                importlib.import_module(found.name)
            except Exception as exc:  # report every broken module, not just the first
                print(f"FAILED {found.name}: {exc!r}")
                failed += 1
    for name in ("cryptography", "qrcode", "pyautogui", "sherpa_onnx", "mediapipe", "openwakeword", "sounddevice"):
        try:
            importlib.import_module(name)
        except Exception as exc:
            print(f"FAILED {name}: {exc!r}")
            failed += 1
    print(f"selftest finished, {failed} failure(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    _log_output()
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    if len(sys.argv) == 1:
        sys.argv.append("--app")
    import main

    sys.exit(main.main())
