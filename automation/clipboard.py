"""Windows clipboard (text only) through the Win32 API. No extra packages."""
import ctypes
import os
import time

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
MAX_CHARS = 100_000


class ClipboardError(RuntimeError):
    pass


def _api():
    if os.name != "nt":
        raise ClipboardError("The clipboard actions need Windows.")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    vp = ctypes.c_void_p
    user32.OpenClipboard.argtypes = [vp]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.CloseClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    user32.IsClipboardFormatAvailable.restype = ctypes.c_int
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = vp
    user32.SetClipboardData.argtypes = [ctypes.c_uint, vp]
    user32.SetClipboardData.restype = vp
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = vp
    kernel32.GlobalLock.argtypes = [vp]
    kernel32.GlobalLock.restype = vp
    kernel32.GlobalUnlock.argtypes = [vp]
    kernel32.GlobalFree.argtypes = [vp]
    return user32, kernel32


def _open(user32) -> None:
    for _ in range(20):             # another program may hold the clipboard for a moment
        if user32.OpenClipboard(None):
            return
        time.sleep(0.05)
    raise ClipboardError("The clipboard is busy (another program is using it). Try again.")


def get_text() -> str | None:
    """Current clipboard text, or None if the clipboard holds something else (image, files...)."""
    user32, kernel32 = _api()
    _open(user32)
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_text(text: str) -> None:
    if "\x00" in text:
        raise ClipboardError("Text containing null characters cannot be put on the clipboard.")
    if len(text) > MAX_CHARS:
        raise ClipboardError(f"Refusing to copy more than {MAX_CHARS} characters.")
    user32, kernel32 = _api()
    data = (text + "\x00").encode("utf-16-le")
    handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not handle:
        raise ClipboardError("Windows could not allocate memory for the clipboard.")
    pointer = kernel32.GlobalLock(handle)
    if not pointer:
        kernel32.GlobalFree(handle)
        raise ClipboardError("Windows could not lock clipboard memory.")
    ctypes.memmove(pointer, data, len(data))
    kernel32.GlobalUnlock(handle)
    try:
        _open(user32)
    except ClipboardError:
        kernel32.GlobalFree(handle)
        raise
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
            raise ClipboardError("Windows refused to accept the clipboard text.")
    finally:
        user32.CloseClipboard()
