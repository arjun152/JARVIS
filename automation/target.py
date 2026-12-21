"""Remember the last window the user was in that is not JARVIS, so 'type ...' goes there."""
import ctypes
import os

from automation import windows

_last = _seen = None
_TERMINALS = {"windowsterminal", "wt", "cmd", "conhost", "openconsole", "powershell", "pwsh"}


def remember() -> None:
    global _last
    if os.name != "nt":
        return
    hwnd = windows.foreground_hwnd()
    if not hwnd:
        return
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    global _seen
    if pid.value == os.getpid() or hwnd == _seen:
        return
    _seen = hwnd
    info = next((w for w in windows.list_windows() if w.hwnd == hwnd), None)
    if info and info.exe not in _TERMINALS and "jarvis" not in (info.title or "").lower():
        _last = hwnd


def restore() -> bool:
    return bool(_last) and windows.focus(_last)


def last_window():
    """Details of the last non-JARVIS window, or None if it has gone."""
    return next((w for w in windows.list_windows() if w.hwnd == _last), None)
