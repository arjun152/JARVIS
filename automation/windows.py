"""Window discovery and control via the Win32 API (ctypes: no extra packages)."""
import ctypes
import functools
import logging
import os
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

log = logging.getLogger(__name__)

SW_MAXIMIZE, SW_MINIMIZE, SW_RESTORE = 3, 6, 9
WM_CLOSE = 0x0010
GWL_EXSTYLE, WS_EX_TOOLWINDOW = -20, 0x80
DWMWA_CLOAKED = 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000



class WindowsOnlyError(RuntimeError):
    pass


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    exe: str          # lowercase program name without .exe, e.g. "chrome"


def score(info: WindowInfo, query: str) -> int:
    """How well a window matches a spoken/typed name (0 = no match). Pure function."""
    q = query.strip().lower()
    if not q:
        return 0
    title = info.title.lower()
    if info.exe == q:
        return 100
    if title == q:
        return 90
    if info.exe.startswith(q):
        return 80
    if title.startswith(q):
        return 70
    if q in info.exe:
        return 60
    if q in title:
        return 50
    tokens = q.split()
    if len(tokens) > 1 and all(t in title or t in info.exe for t in tokens):
        return 40
    return 0


@functools.lru_cache(maxsize=1)
def _api() -> SimpleNamespace:
    if os.name != "nt":
        raise WindowsOnlyError("Window control needs Windows.")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    return SimpleNamespace(user32=user32, kernel32=kernel32, dwmapi=dwmapi, enum_proc=enum_proc)


def _exe_name(api, hwnd: int) -> str:
    pid = wintypes.DWORD()
    api.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = api.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if api.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return Path(buffer.value).stem.lower()
        return ""
    finally:
        api.kernel32.CloseHandle(handle)


def _describe(api, hwnd: int) -> WindowInfo | None:
    user = api.user32
    if not user.IsWindowVisible(hwnd):
        return None
    length = user.GetWindowTextLengthW(hwnd)
    if length == 0:
        return None
    if user.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return None
    cloaked = wintypes.DWORD(0)       # hidden UWP "ghost" windows report as cloaked
    if api.dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
        return None
    buffer = ctypes.create_unicode_buffer(length + 1)
    user.GetWindowTextW(hwnd, buffer, length + 1)
    title = buffer.value
    if title.strip().lower() in ("program manager",):
        return None
    return WindowInfo(hwnd=int(hwnd), title=title, exe=_exe_name(api, hwnd))


def list_windows() -> list[WindowInfo]:
    """Visible top-level windows, front-most first."""
    api = _api()
    found: list[WindowInfo] = []

    def callback(hwnd, _lparam):
        try:
            info = _describe(api, hwnd)
            if info:
                found.append(info)
        except Exception as exc:  # one odd window must never break the listing
            log.debug("Skipped window %s: %s", hwnd, exc)
        return True

    proc = api.enum_proc(callback)
    api.user32.EnumWindows(proc, 0)
    return found


def find_windows(query: str) -> list[WindowInfo]:
    """All windows matching `query`, best match first (front-most wins ties)."""
    scored = [(score(w, query), w) for w in list_windows()]
    return [w for s, w in sorted((p for p in scored if p[0] > 0), key=lambda p: -p[0])]


def foreground_hwnd() -> int | None:
    return _api().user32.GetForegroundWindow()


def _wait_until(condition, timeout: float = 1.5, step: float = 0.05) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(step)
    return condition()


def focus(hwnd: int) -> bool:
    """Bring a window to the front. Returns True only if it is verifiably in front."""
    user = _api().user32
    if user.IsIconic(hwnd):
        user.ShowWindow(hwnd, SW_RESTORE)
    user.SetForegroundWindow(hwnd)
    if _wait_until(lambda: foreground_hwnd() == hwnd, 0.5):
        return True
    # Windows sometimes refuses; a brief Alt tap lets the request through.
    user.keybd_event(0x12, 0, 0, 0)
    user.SetForegroundWindow(hwnd)
    user.keybd_event(0x12, 0, 2, 0)
    if _wait_until(lambda: foreground_hwnd() == hwnd, 0.5):
        return True
    user.ShowWindow(hwnd, SW_MINIMIZE)           # last resort: restoring a minimised window brings it forward
    user.ShowWindow(hwnd, SW_RESTORE)
    return _wait_until(lambda: foreground_hwnd() == hwnd, 1.0)


def minimize(hwnd: int) -> bool:
    user = _api().user32
    user.ShowWindow(hwnd, SW_MINIMIZE)
    return _wait_until(lambda: bool(user.IsIconic(hwnd)))


def maximize(hwnd: int) -> bool:
    user = _api().user32
    user.ShowWindow(hwnd, SW_MAXIMIZE)
    return _wait_until(lambda: bool(user.IsZoomed(hwnd)))


def restore(hwnd: int) -> bool:
    user = _api().user32
    user.ShowWindow(hwnd, SW_RESTORE)
    return _wait_until(lambda: not user.IsIconic(hwnd) and not user.IsZoomed(hwnd))


def close(hwnd: int, timeout: float = 3.0) -> bool:
    """Politely ask the window to close (the app may ask to save). True only if it's gone."""
    user = _api().user32
    user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return _wait_until(lambda: not user.IsWindow(hwnd), timeout)
