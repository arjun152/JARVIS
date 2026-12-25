"""Dock the terminal window to the right edge of the screen and keep it on top (Windows only)."""
import ctypes
import os
from ctypes import wintypes

HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_SHOWWINDOW = 0x0040
SPI_GETWORKAREA = 0x0030
_HOST_CLASSES = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass")   # Windows Terminal, classic console
DOCK_WIDTH = 460


def available() -> bool:
    return os.name == "nt"


def set_title(title: str) -> None:
    if available():
        ctypes.windll.kernel32.SetConsoleTitleW(title)


def find_window(title_part: str):
    """The top-level terminal window whose title contains title_part, or None."""
    if not available():
        return None
    user32, found = ctypes.windll.user32, []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            user32.GetWindowTextW(hwnd, title, 256)
            if cls.value in _HOST_CLASSES and title_part.lower() in title.value.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit), 0)
    return found[0] if found else None


def _work_area():
    rect = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right, rect.bottom


class _AppBarData(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uCallbackMessage", wintypes.UINT),
                ("uEdge", wintypes.UINT), ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]


_ABM_NEW, _ABM_REMOVE, _ABM_QUERYPOS, _ABM_SETPOS, _ABE_RIGHT = 0, 1, 2, 3, 2
_reserved = set()


def _appbar(message: int, data: _AppBarData) -> int:
    fn = ctypes.windll.shell32.SHAppBarMessage
    fn.argtypes, fn.restype = [wintypes.DWORD, ctypes.POINTER(_AppBarData)], ctypes.c_size_t
    return fn(message, ctypes.byref(data))


def reserve_right(hwnd, width: int = DOCK_WIDTH) -> bool:
    """Register as a screen-edge toolbar so maximized windows shrink instead of sitting under us."""
    if not available():
        return False
    data = _AppBarData()
    data.cbSize, data.hWnd, data.uEdge = ctypes.sizeof(data), hwnd, _ABE_RIGHT
    if hwnd not in _reserved:
        if not _appbar(_ABM_NEW, data):
            return False
        _reserved.add(hwnd)
    user32 = ctypes.windll.user32
    screen_w, screen_h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    width = min(width, max(320, screen_w * 2 // 5))
    data.rc.left, data.rc.top, data.rc.right, data.rc.bottom = screen_w - width, 0, screen_w, screen_h
    _appbar(_ABM_QUERYPOS, data)
    data.rc.left = data.rc.right - width
    _appbar(_ABM_SETPOS, data)
    user32.ShowWindow(hwnd, 9)
    user32.SetWindowPos(hwnd, HWND_TOPMOST, data.rc.left, data.rc.top, data.rc.right - data.rc.left,
                        data.rc.bottom - data.rc.top, SWP_SHOWWINDOW)
    return True


def release(hwnd) -> None:
    """Give the reserved screen space back. Windows also does this if JARVIS closes."""
    if available() and hwnd in _reserved:
        data = _AppBarData()
        data.cbSize, data.hWnd = ctypes.sizeof(data), hwnd
        _appbar(_ABM_REMOVE, data)
        _reserved.discard(hwnd)


def dock_right(hwnd, on_top: bool = True, reserve: bool = False) -> None:
    """A tall strip on the right edge of the screen, above the taskbar."""
    if reserve and reserve_right(hwnd):
        return
    release(hwnd)
    left, top, right, bottom = _work_area()
    width = min(DOCK_WIDTH, max(320, (right - left) * 2 // 5))
    ctypes.windll.user32.ShowWindow(hwnd, 9)                      # restore if maximized
    ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOPMOST if on_top else HWND_NOTOPMOST,
                                      right - width, top, width, bottom - top, SWP_SHOWWINDOW)


def undock(hwnd, on_top: bool = False) -> None:
    """A normal, centred window."""
    release(hwnd)
    left, top, right, bottom = _work_area()
    width, height = min(1100, right - left - 80), min(700, bottom - top - 60)
    ctypes.windll.user32.ShowWindow(hwnd, 9)
    ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOPMOST if on_top else HWND_NOTOPMOST,
                                      left + (right - left - width) // 2, top + (bottom - top - height) // 2,
                                      width, height, SWP_SHOWWINDOW)


def maximize(hwnd) -> None:
    """Full-screen HUD: give back any reserved edge space, drop 'always on top' and maximise."""
    release(hwnd)
    user32 = ctypes.windll.user32
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
    user32.ShowWindow(hwnd, 3)                                    # SW_MAXIMIZE


def set_on_top(hwnd, on_top: bool) -> None:
    ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOPMOST if on_top else HWND_NOTOPMOST, 0, 0, 0, 0,
                                      0x0001 | 0x0002 | 0x0040)   # keep size and position


def minimize(hwnd) -> None:
    if available() and hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 6)                  # SW_MINIMIZE


def bring_back(hwnd) -> None:
    """Restore a minimised window and give it the keyboard."""
    if available() and hwnd:
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)                            # SW_RESTORE
        user32.SetForegroundWindow(hwnd)


def is_minimized(hwnd) -> bool:
    return bool(available() and hwnd and ctypes.windll.user32.IsIconic(hwnd))


def find_app_window(title_part: str):
    """The visible Chrome/Edge app window whose title contains title_part (the JARVIS app window), or None."""
    if not available():
        return None
    user32, found = ctypes.windll.user32, []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            user32.GetWindowTextW(hwnd, title, 256)
            if cls.value == "Chrome_WidgetWin_1" and title.value.strip().lower() == title_part.lower():
                found.append(hwnd)
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit), 0)
    return found[0] if found else None


def maximize(hwnd) -> None:
    if available() and hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 3)                  # SW_MAXIMIZE
