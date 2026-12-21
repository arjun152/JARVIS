"""Screenshots using the Windows GDI API and a small built-in PNG writer. No extra packages."""
import ctypes
import os
import struct
import zlib


class ScreenError(RuntimeError):
    pass


def encode_png(width: int, height: int, bgra: bytes) -> bytes:
    """Encode raw 32-bit BGRA pixels (top row first) as an RGB PNG."""
    if len(bgra) != width * height * 4:
        raise ScreenError("Screen data has an unexpected size.")
    rgb = bytearray(width * height * 3)
    rgb[0::3] = bgra[2::4]
    rgb[1::3] = bgra[1::4]
    rgb[2::3] = bgra[0::4]
    stride = width * 3
    raw = bytearray(height * (stride + 1))
    for y in range(height):
        start = y * (stride + 1)
        raw[start] = 0                                   # filter type: none
        raw[start + 1:start + 1 + stride] = rgb[y * stride:(y + 1) * stride]

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + kind + body +
                struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n" +
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 3)) +
            chunk(b"IEND", b""))


def is_uniform(bgra: bytes) -> bool:
    """True if the image is one flat colour (for example a blocked or blank capture)."""
    step = 4 * 997
    return len({bgra[i:i + 4] for i in range(0, len(bgra), step)}) <= 1


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32), ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32),
                ("colors", ctypes.c_uint32 * 3)]


def capture_screen() -> tuple[int, int, bytes]:
    """Grab the whole primary screen. Returns (width, height, BGRA bytes)."""
    if os.name != "nt":
        raise ScreenError("Screenshots need Windows.")
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    vp = ctypes.c_void_p
    user32.SetProcessDPIAware()
    user32.GetDC.argtypes = [vp]
    user32.GetDC.restype = vp
    user32.ReleaseDC.argtypes = [vp, vp]
    gdi32.CreateCompatibleDC.argtypes = [vp]
    gdi32.CreateCompatibleDC.restype = vp
    gdi32.CreateCompatibleBitmap.argtypes = [vp, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = vp
    gdi32.SelectObject.argtypes = [vp, vp]
    gdi32.SelectObject.restype = vp
    gdi32.BitBlt.argtypes = [vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             vp, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
    gdi32.BitBlt.restype = ctypes.c_int
    gdi32.GetDIBits.argtypes = [vp, vp, ctypes.c_uint, ctypes.c_uint, vp, vp, ctypes.c_uint]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [vp]
    gdi32.DeleteDC.argtypes = [vp]
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    if width <= 0 or height <= 0:
        raise ScreenError("Could not read the screen size.")
    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    try:
        if not (screen_dc and mem_dc and bitmap):
            raise ScreenError("Windows could not prepare a screen capture.")
        old = gdi32.SelectObject(mem_dc, bitmap)
        ok = gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, 0, 0, 0x00CC0020 | 0x40000000)
        info = _BitmapInfo()
        info.biSize = 40
        info.biWidth, info.biHeight = width, -height      # negative = top row first
        info.biPlanes, info.biBitCount = 1, 32
        buffer = ctypes.create_string_buffer(width * height * 4)
        lines = gdi32.GetDIBits(mem_dc, bitmap, 0, height, buffer, ctypes.byref(info), 0)
        gdi32.SelectObject(mem_dc, old)
        if not ok or lines != height:
            raise ScreenError("Windows did not return the full screen image.")
        return width, height, buffer.raw
    finally:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        if screen_dc:
            user32.ReleaseDC(None, screen_dc)
