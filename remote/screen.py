"""Live view of the laptop screen, and touch control of it, for a paired phone."""
import ctypes
import io
import os
import threading
import zlib

_lock = threading.Lock()
_local = threading.local()    # one fast grabber per server thread
_release = None             # safety timer: lets go of the mouse if the phone disappears mid-drag


def _mouse():
    import pyautogui as ui
    ui.FAILSAFE, ui.PAUSE = False, 0
    return ui


def _grab():
    """mss is much faster than Pillow; use it when it is installed."""
    from PIL import Image, ImageGrab
    try:
        import mss
        if not hasattr(_local, "sct"):
            _local.sct = mss.mss()
        raw = _local.sct.grab(_local.sct.monitors[1])
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except ImportError:
        return ImageGrab.grab().convert("RGB")


def frame(data: dict):
    """(JPEG, tag) of the main screen, or (None, tag) if it has not changed since `tag`."""
    from PIL import ImageDraw
    width = max(480, min(1920, int(data.get("w", 1280))))
    quality = max(30, min(85, int(data.get("q", 60))))
    shot = _grab()
    full = shot.width
    if full > width:
        shot = shot.resize((width, round(shot.height * width / full)), 2)    # 2 = bilinear
    if data.get("cursor", True):
        try:                                # screen grabs leave the pointer out, so draw it
            x, y = _mouse().position()
            k = shot.width / full
            x, y, r = x * k, y * k, max(4, shot.width // 220)
            ImageDraw.Draw(shot).ellipse((x - r, y - r, x + r, y + r), fill="white", outline="black", width=2)
        except Exception:
            pass
    tag = format(zlib.crc32(shot.tobytes()), "x")
    if tag == data.get("since"):
        return None, tag
    out = io.BytesIO()
    shot.save(out, "JPEG", quality=quality)
    return out.getvalue(), tag


def _type(text: str) -> None:
    """Type any language, emoji included (Windows)."""
    if os.name != "nt":
        return _mouse().write(text)
    from ctypes import wintypes

    class Key(ctypes.Structure):
        _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

    class Mouse(ctypes.Structure):          # only here so the union has the size Windows expects
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                    ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

    class Union(ctypes.Union):
        _fields_ = [("ki", Key), ("mi", Mouse)]

    class Input(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", Union)]

    raw = text.encode("utf-16-le")
    for i in range(0, len(raw), 2):
        unit = int.from_bytes(raw[i:i + 2], "little")
        for flags in (4, 6):                # unicode down, unicode up
            event = Input(1, Union(ki=Key(0, unit, flags, 0, 0)))
            ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))


def _let_go() -> None:
    _mouse().mouseUp()


def touch(data: dict) -> dict:
    """x and y are fractions (0 to 1) of the screen, so any phone size works."""
    global _release
    try:
        ui, a = _mouse(), data.get("a")
        if a == "where":
            (x, y), (w, h) = ui.position(), ui.size()
            return {"ok": True, "x": x / w, "y": y / h}
        with _lock:
            if "x" in data:
                w, h = ui.size()
                x = round(max(0.0, min(1.0, float(data["x"]))) * (w - 1))
                y = round(max(0.0, min(1.0, float(data["y"]))) * (h - 1))
                ui.moveTo(x, y)
            if _release:
                _release.cancel()
                _release = None
            if a == "click":
                ui.click()
            elif a == "double":
                ui.doubleClick()
            elif a == "right":
                ui.click(button="right")
            elif a in ("down", "drag"):
                if a == "down":
                    ui.mouseDown()
                _release = threading.Timer(3, _let_go)
                _release.daemon = True
                _release.start()
            elif a == "up":
                ui.mouseUp()
            elif a == "scroll":
                ui.scroll(max(-1200, min(1200, int(data.get("dy", 0)))))
            elif a == "text":
                _type(str(data.get("text", ""))[:500])
            elif a == "key" and data.get("key") in ("enter", "backspace", "esc", "tab", "win"):
                ui.press(data["key"])
            elif a != "point":
                return {"error": "Unknown action"}
        return {"ok": True}
    except Exception as exc:
        return {"error": str(exc)[:80]}
