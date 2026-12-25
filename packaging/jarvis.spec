# PyInstaller recipe. Build from the project folder: pyinstaller packaging/jarvis.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

root = Path(SPECPATH).parent

# only these files are copied in, so keys, pairings and settings can never end up in the installer
datas = [
    (str(root / "ui" / "web"), "ui/web"),
    (str(root / "assets" / "*.ico"), "assets"),
    (str(root / "assets" / "*.png"), "assets"),
    (str(root / "remote" / "page.html"), "remote"),
]
binaries = []
hidden = ["main", "keyring.backends.Windows", "pyautogui"]
for package in ("ai", "automation", "browser", "core", "gesture", "remote", "skills", "ui", "voice"):
    hidden += collect_submodules(package)
for library in ("numpy", "openwakeword", "sherpa_onnx", "mediapipe", "sounddevice", "_sounddevice_data", "playwright",
                "edge_tts", "textual", "rich", "comtypes", "uiautomation", "pycaw",
                "screen_brightness_control", "qrcode", "cryptography"):
    d, b, h = collect_all(library)
    datas += d
    binaries += b
    hidden += h

a = Analysis([str(root / "packaging" / "launcher.py")], pathex=[str(root)], binaries=binaries,
             datas=datas, hiddenimports=hidden, excludes=["tests"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="JARVIS", console=False,
          icon=str(root / "assets" / "jarvis_inverted.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="JARVIS")
