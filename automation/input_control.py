"""Keyboard and mouse control. Mouse uses the Win32 API; keyboard uses the 'keyboard' package."""
import ctypes
import functools
import os
import time
from ctypes import wintypes

from core import stop

MAX_TYPED_CHARS = 5000
_MOUSE_FLAGS = {  # button -> (down flag, up flag)
    "left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
_WHEEL = 0x0800


class InputError(RuntimeError):
    pass


@functools.lru_cache(maxsize=1)
def _user32():
    if os.name != "nt":
        raise InputError("Keyboard and mouse control need Windows.")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetProcessDPIAware()        # so coordinates match real screen pixels
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.DWORD, ctypes.c_size_t]
    return user32


def _keyboard():
    try:
        import keyboard
        return keyboard
    except ImportError as exc:
        raise InputError("The 'keyboard' package is missing. Run: .venv\\Scripts\\pip install -r requirements.txt") from exc


# ---------- keyboard ----------
def type_text(text: str, interval_ms: int = 10) -> int:
    """Type text into whatever window has focus. Returns characters sent."""
    if len(text) > MAX_TYPED_CHARS:
        raise InputError(f"Refusing to type more than {MAX_TYPED_CHARS} characters at once.")
    kb = _keyboard()
    for start in range(0, len(text), 25):
        stop.check()
        kb.write(text[start:start + 25], delay=interval_ms / 1000)
    return len(text)


def press_keys(combo: str) -> None:
    """Press a key or combination, e.g. 'enter', 'ctrl+a', 'alt+tab', 'win+d'."""
    stop.check()
    try:
        _keyboard().send(combo)
    except ValueError as exc:
        raise InputError(f"Unknown key or combination '{combo}'.") from exc


# ---------- mouse ----------
def screen_size() -> tuple[int, int]:
    user = _user32()
    return user.GetSystemMetrics(0), user.GetSystemMetrics(1)


def mouse_position() -> tuple[int, int]:
    point = wintypes.POINT()
    _user32().GetCursorPos(ctypes.byref(point))
    return point.x, point.y


click_listeners: list = []          # called with (x, y) on each click, to draw the ripple


def _glide(x: int, y: int) -> bool:
    """Slide the pointer to (x, y). False if you grab the mouse on the way."""
    sx, sy = mouse_position()
    seconds = min(0.45, 0.15 + ((x - sx) ** 2 + (y - sy) ** 2) ** 0.5 / 4000)
    steps = max(1, int(seconds * 60))
    last = (sx, sy)
    for i in range(1, steps):
        stop.check()
        now = mouse_position()
        if abs(now[0] - last[0]) + abs(now[1] - last[1]) > 40:
            return False
        t = i / steps
        ease = t * t * (3 - 2 * t)
        last = (round(sx + (x - sx) * ease), round(sy + (y - sy) * ease))
        _user32().SetCursorPos(*last)
        time.sleep(seconds / steps)
    return True


def move_mouse(x: int, y: int, glide: bool = True) -> bool:
    """Move the pointer. True only if it verifiably ended up at (x, y)."""
    stop.check()
    width, height = screen_size()
    if not (0 <= x < width and 0 <= y < height):
        raise InputError(f"({x}, {y}) is outside the screen ({width}x{height}).")
    if glide and not _glide(x, y):
        return False
    _user32().SetCursorPos(x, y)
    time.sleep(0.02)
    return mouse_position() == (x, y)


def click(button: str = "left", double: bool = False) -> None:
    """Click at the current pointer position."""
    if button not in _MOUSE_FLAGS:
        raise InputError("Button must be left, right or middle.")
    down, up = _MOUSE_FLAGS[button]
    user = _user32()
    for _ in range(2 if double else 1):
        stop.check()
        for listener in click_listeners:
            listener(*mouse_position())
        user.mouse_event(down, 0, 0, 0, 0)
        user.mouse_event(up, 0, 0, 0, 0)
        time.sleep(0.05)


def scroll(amount: int) -> None:
    """Scroll the wheel: positive = up, negative = down (in 'notches')."""
    if not -50 <= amount <= 50:
        raise InputError("Scroll amount must be between -50 and 50.")
    stop.check()
    _user32().mouse_event(_WHEEL, 0, 0, (amount * 120) & 0xFFFFFFFF, 0)


def button(name: str, down: bool) -> None:
    """Hold or release a mouse button (used for dragging)."""
    _user32().mouse_event(_MOUSE_FLAGS[name][0 if down else 1], 0, 0, 0, 0)


def drag_to(x: int, y: int) -> None:
    """Move using a real mouse-move event, which drawing programs register reliably."""
    width, height = screen_size()
    _user32().mouse_event(0x0001 | 0x8000, (x * 65535 + width // 2) // (width - 1) & 0xFFFF,
                          (y * 65535 + height // 2) // (height - 1) & 0xFFFF, 0, 0)
    _user32().SetCursorPos(x, y)
