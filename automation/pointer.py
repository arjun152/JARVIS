"""Bolt's pointer: a second mouse pointer that glides to whatever JARVIS is about to use.

It shows where JARVIS is working, with a short label, a ripple on clicks and a frame round the thing chosen.
It is only a picture: clicks pass straight through it and it never takes focus. It costs nothing between
tasks (its thread sleeps), and every call is a no-op where it cannot run or when turned off.

Screen positions are real pixels."""
from __future__ import annotations

import ctypes
import logging
import math
import os
import queue
import threading
import time
from contextlib import contextmanager
from functools import lru_cache

from core import stop

log = logging.getLogger(__name__)

CANVAS_W, CANVAS_H = 310, 120            # the pointer's picture, before screen scaling
TIP = 30                                  # how far the arrow tip sits from the edges of that picture
LINGER = 1.4                              # seconds it stays after the last job
TAKEOVER_PIXELS = 12                      # moving your own mouse this far means "stop, I'll do it"
ARROW = ((0, 0), (0, 21), (5.5, 16), (9, 24.5), (13.5, 22.5), (10, 14.5), (17, 14.5))
_settings = {"enabled": True, "glide_seconds": 0.45}


def configure(cfg: dict) -> None:
    _settings.update((cfg or {}).get("pointer", {}))


def available() -> bool:
    if os.name != "nt" or not _settings["enabled"]:
        return False
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


# ------------------------------------------------------------------------------------- plain maths
def glide_time(distance: float, base: float) -> float:
    return max(0.15, min(0.9, base * (0.5 + distance / 1400)))


def path(start: tuple, end: tuple, t: float) -> tuple[int, int]:
    """Where the tip is at time t (0..1): eases in and out along a slight curve."""
    t = max(0.0, min(1.0, t))
    e = t * t * (3 - 2 * t)
    (x0, y0), (x1, y1) = start, end
    cx, cy = (x0 + x1) / 2 - (y1 - y0) * 0.12, (y0 + y1) / 2 + (x1 - x0) * 0.12
    a, b, c = (1 - e) ** 2, 2 * (1 - e) * e, e * e
    return round(a * x0 + b * cx + c * x1), round(a * y0 + b * cy + c * y1)


def label_side(x: int, y: int, scale: float, screen: tuple) -> tuple[bool, bool]:
    """(left, above): put the label on the other side of the arrow near the right or bottom edge."""
    return x + (CANVAS_W - TIP) * scale > screen[0], y + (CANVAS_H - TIP) * scale > screen[1]


def element_rect(box: dict, metrics: list) -> tuple[int, int, int, int]:
    """A web element's box (page pixels) as (left, top, width, height) on the screen."""
    screen_x, screen_y, outer_w, outer_h, inner_w, inner_h, ratio = metrics
    border = max(0.0, (outer_w - inner_w) / 2)
    top = max(0.0, outer_h - inner_h - border)                  # tabs and address bar
    return (round((screen_x + border + box["x"]) * ratio), round((screen_y + top + box["y"]) * ratio),
            round(box["width"] * ratio), round(box["height"] * ratio))


# ----------------------------------------------------------------------------------------- drawing
@lru_cache(maxsize=32)
def pointer_image(label: str, left: bool, above: bool, ripple: int, scale: float):
    """The arrow, Bolt and the label. ripple: 0 for none, 1..6 for the rings of a click."""
    from PIL import Image, ImageDraw, ImageFilter

    from ui import capsule
    k = scale * 3
    size = (round(CANVAS_W * k), round(CANVAS_H * k))
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    tx = CANVAS_W - TIP if left else TIP
    ty = CANVAS_H - TIP if above else TIP

    if ripple:
        r = 4 + ripple * 3
        d.ellipse([(tx - r) * k, (ty - r) * k, (tx + r) * k, (ty + r) * k],
                  outline=(95, 242, 255, round(255 * (1 - ripple / 7))), width=round(2.5 * k))
    arrow = [((tx + x) * k, (ty + y) * k) for x, y in ARROW]
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).polygon(arrow, fill=(47, 140, 255, 255))
    img = Image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4 * k)), img)
    d = ImageDraw.Draw(img)
    d.polygon(arrow, fill=(95, 242, 255, 255))
    d.line(arrow + arrow[:2], fill=(10, 10, 12, 255), width=round(1.6 * k), joint="curve")

    words = " ".join(str(label or "").split())
    words = words if len(words) <= 28 else words[:27].rstrip() + "\u2026"
    font = capsule._font(11.5 * k)
    text_w = font.getlength(words) / k if words else 0
    width, height = 36 + (text_w + 12 if words else 0), 30
    x0 = tx - 10 - width if left else tx + 16
    y0 = ty - 8 - height if above else ty + 20
    d.rounded_rectangle([x0 * k, y0 * k, (x0 + width) * k, (y0 + height) * k], radius=height / 2 * k,
                        fill=(13, 15, 19, 255), outline=(95, 242, 255, 110), width=round(k))
    if words:
        d.text(((x0 + 36) * k, (y0 + height / 2) * k), words, font=font, fill=(*capsule.INK, 255), anchor="lm")

    img = img.resize((round(CANVAS_W * scale), round(CANVAS_H * scale)), Image.LANCZOS)
    mood = "wake" if ripple else "think"
    small = 0.55 * scale
    bot = capsule.bot_image(mood, capsule.pose_for(mood, 0.0, 1.0)[:7] + ((),), small)
    at = (round((x0 + 5) * scale + capsule._LEFT * capsule.UNIT * small),
          round((y0 + 4) * scale + capsule._TOP * capsule.UNIT * small))
    img.alpha_composite(bot, (max(0, at[0]), max(0, at[1])),
                        (max(0, -at[0]), max(0, -at[1])))
    return img


def frame_image(width: int, height: int, scale: float):
    """The glowing frame drawn round the thing JARVIS is about to use."""
    from PIL import Image, ImageDraw, ImageFilter
    pad = round(8 * scale)
    size = (width + 2 * pad, height + 2 * pad)
    line = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(line).rounded_rectangle([pad - 2, pad - 2, size[0] - pad + 1, size[1] - pad + 1],
                                           radius=8 * scale, outline=(95, 242, 255, 255), width=max(2, round(2 * scale)))
    return Image.alpha_composite(line.filter(ImageFilter.GaussianBlur(4 * scale)), line), pad


# ------------------------------------------------------------------------------- the window (Windows)
class _Screen:
    """The few Win32 calls the pointer needs. Used only from the pointer's own thread."""

    def __init__(self):
        from ctypes import wintypes
        self.wt = wintypes
        u = self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.g = ctypes.WinDLL("gdi32", use_last_error=True)
        h = wintypes.HWND
        try:
            u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        except AttributeError:
            pass
        u.CreateWindowExW.restype = h
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      h, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p]
        u.SetWindowPos.argtypes = [h, h, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.ShowWindow.argtypes = [h, ctypes.c_int]
        u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), h, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        self.g.DeleteDC.argtypes = [wintypes.HANDLE]
        self.g.DeleteObject.argtypes = [wintypes.HANDLE]

    def window(self):
        # layered + click-through + topmost + no taskbar button + never takes focus
        ex = 0x00080000 | 0x00000020 | 0x00000008 | 0x00000080 | 0x08000000
        return self.u.CreateWindowExW(ex, "STATIC", None, 0x80000000, 0, 0, 1, 1, None, None, None, None)

    def draw(self, hwnd, x: int, y: int, image) -> None:
        from ui.capsule import _LayeredSurface
        surface = _LayeredSurface(hwnd, *image.size)
        try:
            surface.move_and_draw(x, y, image)
        finally:                                        # Windows keeps its own copy of the picture
            self.g.DeleteDC(surface.mem_dc)
            self.g.DeleteObject(surface.bitmap)
            surface.u.ReleaseDC(None, surface.screen_dc)
        self.u.ShowWindow(hwnd, 4)                      # show without activating
        self.u.SetWindowPos(hwnd, self.wt.HWND(-1), 0, 0, 0, 0, 0x0013)   # stay on top

    def move(self, hwnd, x: int, y: int) -> None:
        self.u.SetWindowPos(hwnd, None, x, y, 0, 0, 0x0015)                # no size, order or focus change

    def hide(self, hwnd) -> None:
        self.u.ShowWindow(hwnd, 0)

    def pump(self) -> None:
        msg = self.wt.MSG()
        while self.u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            self.u.TranslateMessage(ctypes.byref(msg))
            self.u.DispatchMessageW(ctypes.byref(msg))

    def cursor(self) -> tuple[int, int]:
        point = self.wt.POINT()
        self.u.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def size(self) -> tuple[int, int]:
        return self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def scale(self) -> float:
        try:
            return max(1.0, self.u.GetDpiForSystem() / 96.0)
        except AttributeError:
            return 1.0


class _Job:
    def __init__(self, kind: str, x=None, y=None, label="", click=False, box=None, hold=False):
        self.kind, self.x, self.y, self.label = kind, x, y, label
        self.click, self.box, self.hold = click, box, hold
        self.done = threading.Event()
        self.taken_over = False


class _Pointer:
    def __init__(self, screen_factory=_Screen):
        self.jobs: queue.Queue = queue.Queue()
        self.factory = screen_factory
        self.thread: threading.Thread | None = None
        self.lock = threading.Lock()

    def send(self, job: _Job) -> None:
        with self.lock:
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, name="BoltPointer", daemon=True)
                self.thread.start()
        self.jobs.put(job)

    def _run(self) -> None:
        try:
            s = self.factory()
            arrow, ring = s.window(), s.window()
        except Exception as exc:
            log.warning("Bolt's pointer could not start: %s", exc)
            _settings["enabled"] = False
            return
        at, shown, until, held = (0, 0), False, 0.0, False
        while True:
            try:
                wait = None if not shown else 0.1          # nothing on screen: sleep until there is work
                job = self.jobs.get(timeout=wait)
            except queue.Empty:
                s.pump()
                if not held and time.monotonic() > until:
                    s.hide(arrow)
                    s.hide(ring)
                    shown = False
                continue
            try:
                if job.kind == "move":
                    at = self._glide(s, arrow, ring, job, at if shown else s.cursor())
                    shown, held, until = True, job.hold, time.monotonic() + LINGER
                elif job.kind == "release":
                    held, until = False, time.monotonic() + 0.5
                else:
                    s.hide(arrow)
                    s.hide(ring)
                    shown = held = False
                s.pump()
            except Exception as exc:                       # a picture must never break a task
                log.debug("Pointer: %s", exc)
            finally:
                job.done.set()

    def _glide(self, s, arrow, ring, job: _Job, start: tuple) -> tuple:
        scale, screen, mine = s.scale(), s.size(), s.cursor()
        x, y = mine if job.x is None else (job.x, job.y)
        end = (max(0, min(screen[0] - 1, int(x))), max(0, min(screen[1] - 1, int(y))))
        s.hide(ring)
        if job.box and 0 < job.box[2] <= 900 * scale and 0 < job.box[3] <= 600 * scale:
            picture, pad = frame_image(job.box[2], job.box[3], scale)
            s.draw(ring, job.box[0] - pad, job.box[1] - pad, picture)
        left, above = label_side(*end, scale, screen)
        ox = round((CANVAS_W - TIP if left else TIP) * scale)
        oy = round((CANVAS_H - TIP if above else TIP) * scale)
        s.draw(arrow, start[0] - ox, start[1] - oy, pointer_image(job.label, left, above, 0, scale))

        seconds = glide_time(math.dist(start, end), float(_settings["glide_seconds"]))
        began = time.monotonic()
        while (t := (time.monotonic() - began) / seconds) < 1:
            here = path(start, end, t)
            s.move(arrow, here[0] - ox, here[1] - oy)
            now = s.cursor()
            if math.dist(now, mine) > TAKEOVER_PIXELS:
                job.taken_over = True
                s.hide(arrow)
                s.hide(ring)
                return end
            s.pump()
            time.sleep(0.016)                              # about 60 small moves a second, only while gliding
        s.move(arrow, end[0] - ox, end[1] - oy)
        job.done.set()                                     # arrived: the real action may happen now
        if job.click:
            for ripple in range(1, 7):
                s.draw(arrow, end[0] - ox, end[1] - oy, pointer_image(job.label, left, above, ripple, scale))
                time.sleep(0.03)
            s.draw(arrow, end[0] - ox, end[1] - oy, pointer_image(job.label, left, above, 0, scale))
        return end


_pointer = _Pointer()


def _wait(job: _Job, seconds: float = 2.0) -> None:
    deadline = time.monotonic() + seconds
    while not job.done.wait(0.03) and time.monotonic() < deadline:
        stop.check()                                       # the emergency stop still works mid-glide


# ------------------------------------------------------------------------------- what JARVIS calls
def show(x=None, y=None, label: str = "", click: bool = False, box=None, hold: bool = False) -> bool:
    """Glide to (x, y), or to your own pointer if left out, and return when it gets there.

    False only if you moved your mouse on the way: the caller should then leave the click to you."""
    if not available():
        return True
    job = _Job("move", x, y, label, click, box, hold)
    _pointer.send(job)
    _wait(job)
    return not job.taken_over


def hide() -> None:
    """Take the pointer off the screen now (used before a screenshot)."""
    if _pointer.thread is not None and _pointer.thread.is_alive():
        job = _Job("hide")
        _pointer.send(job)
        job.done.wait(0.5)


def release() -> None:
    if _pointer.thread is not None and _pointer.thread.is_alive():
        _pointer.send(_Job("release"))


@contextmanager
def working(label: str):
    """Stay beside the typing cursor for as long as the block runs."""
    try:
        if available():
            x, y = _typing_spot()
            show(x, y, label, hold=True)
        yield
    finally:
        release()


def _typing_spot() -> tuple:
    """The text cursor of the window in front, or else the middle of that window."""
    try:
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("active", wintypes.HWND),
                        ("focus", wintypes.HWND), ("capture", wintypes.HWND), ("menu", wintypes.HWND),
                        ("move", wintypes.HWND), ("caret", wintypes.HWND), ("rect", wintypes.RECT)]

        u = ctypes.WinDLL("user32")
        u.SetProcessDPIAware()
        u.GetForegroundWindow.restype = wintypes.HWND
        front = u.GetForegroundWindow()
        info = Info(size=ctypes.sizeof(Info))
        thread = u.GetWindowThreadProcessId(wintypes.HWND(front), None)
        if u.GetGUIThreadInfo(thread, ctypes.byref(info)) and info.caret:
            point = wintypes.POINT(info.rect.left, info.rect.bottom)
            u.ClientToScreen(wintypes.HWND(info.caret), ctypes.byref(point))
            return point.x, point.y
        left, top, width, height = _window_rect(front)
        return left + width // 2, top + height // 2
    except Exception:
        return None, None


def _window_rect(hwnd) -> tuple[int, int, int, int]:
    from ctypes import wintypes
    u = ctypes.WinDLL("user32")
    u.SetProcessDPIAware()
    rect = wintypes.RECT()
    if not u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
        raise OSError("no such window")
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def window(hwnd, action: str, label: str) -> None:
    """Point at the title bar button that does `action` (minimize, maximize, restore, close or focus)."""
    if not available() or not hwnd:
        return
    try:
        left, top, width, height = _window_rect(hwnd)
        if left <= -30000:                                 # minimised: it lives on the taskbar
            taskbar(label)
            return
        scale = max(1.0, ctypes.windll.user32.GetDpiForWindow(int(hwnd)) / 96.0)
        from_right = {"close": 23, "maximize": 69, "restore": 69, "minimize": 115}.get(action)
        if from_right:
            show(left + width - round(from_right * scale), top + round(16 * scale), label, click=True)
        else:
            show(left + width // 2, top + round(16 * scale), label, click=True)
    except stop.Stopped:
        raise
    except Exception as exc:
        log.debug("Pointer could not find the window: %s", exc)


def taskbar(label: str) -> None:
    """Point at the middle of the taskbar, where apps are opened from."""
    if not available():
        return
    try:
        u = ctypes.WinDLL("user32")
        u.SetProcessDPIAware()
        show(u.GetSystemMetrics(0) // 2, u.GetSystemMetrics(1) - 28, label, click=True)
    except stop.Stopped:
        raise
    except Exception as exc:
        log.debug("Pointer: %s", exc)


def front_window(label: str) -> None:
    """Point at the middle of the window in front (the app that has just opened)."""
    if not available():
        return
    try:
        x, y = _typing_spot()
        show(x, y, label)
    except stop.Stopped:
        raise
    except Exception as exc:
        log.debug("Pointer: %s", exc)


_METRICS = "() => [screenX, screenY, outerWidth, outerHeight, innerWidth, innerHeight, devicePixelRatio]"
_LINK = ("url => { const a = [...document.links].find(l => l.href === url && l.getClientRects().length);"
         " if (!a) return null; a.scrollIntoView({block: 'center'}); const r = a.getBoundingClientRect();"
         " return {x: r.x, y: r.y, width: r.width, height: r.height}; }")


def _on_page(page, label: str, find_box, click: bool) -> None:
    if not available():
        return
    try:
        box = find_box()
        if not box:
            return
        left, top, width, height = element_rect(box, page.evaluate(_METRICS))
        show(left + min(width // 2, 160), top + height // 2, label, click=click, box=(left, top, width, height))
    except stop.Stopped:
        raise
    except Exception as exc:
        log.debug("Pointer could not find it on the page: %s", exc)


def element(page, locator, label: str, click: bool = True) -> None:
    """Point at something on a web page that is about to be clicked or filled."""
    def box():
        locator.scroll_into_view_if_needed(timeout=2000)
        return locator.bounding_box(timeout=2000)
    _on_page(page, label, box, click)


def link(page, url: str, label: str) -> None:
    _on_page(page, label, lambda: page.evaluate(_LINK, url), True)


def address_bar(page, label: str) -> None:
    if not available():
        return
    try:
        screen_x, screen_y, outer_w, outer_h, _inner_w, inner_h, ratio = page.evaluate(_METRICS)
        show(round((screen_x + outer_w * 0.3) * ratio), round((screen_y + max(20, outer_h - inner_h - 40)) * ratio),
             label, click=True)
    except stop.Stopped:
        raise
    except Exception as exc:
        log.debug("Pointer: %s", exc)
