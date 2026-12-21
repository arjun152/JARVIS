"""The capsule: a small floating pill at the top of the screen with a live voice animation.

Drawing is done with Pillow at 3x size and shrunk (smooth, anti-aliased edges), then shown through a Windows
layered window with real per-pixel transparency, so there is no jagged outline or coloured fringe.
CapsuleModel holds all the movement (springs and smoothing, no window needed, so it is tested);
render() paints one frame; Capsule owns the window and its thread."""
from __future__ import annotations

import math
import os
import threading
import time

from ui import orbmath

CANVAS_W, CANVAS_H, PILL_H = 340, 58, 34
IDLE_W, ACTIVE_BASE = 84, 152
BAR_N, IDLE_BARS, PITCH, BAR_W, MAX_BAR = 18, 6, 5.0, 2.6, 18.0
CHAR_PX = 6.3
STATE_WORDS = {"idle": "", "listening": "Listening", "thinking": "Working", "speaking": "Speaking", "error": "Problem"}
COLORS = {                                   # one calm accent per state
    "idle": (148, 163, 184), "listening": (52, 211, 153), "thinking": (96, 165, 250),
    "speaking": (34, 211, 238), "error": (248, 113, 113),
}
INK = (232, 236, 241)


def ellipsize(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"


def caption_for(state: str, step: str = "", reply_tail: str = "") -> str:
    """The short line beside the animation: a plain state word, or what JARVIS is doing / saying."""
    if state == "speaking" and reply_tail:
        return reply_tail
    if state == "thinking" and step:
        return step
    return STATE_WORDS.get(state, "")


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class CapsuleModel:
    """Fluid motion: the width follows a damped spring, the bars rise fast and fall gently."""

    def __init__(self, hold_seconds: float = 3.0):
        self.hold = float(hold_seconds)
        self.state, self.level, self.spectrum, self.caption = "idle", 0.0, [], ""
        self.width, self._vel = float(IDLE_W), 0.0
        self.bars = [0.1] * BAR_N
        self.color = COLORS["idle"]
        self._last_active, self._last_t = -1e9, None

    def update(self, state: str, level: float, spectrum, caption: str, now: float) -> None:
        self.state, self.level, self.spectrum, self.caption = state, level, list(spectrum or []), caption or ""
        if state != "idle":
            self._last_active = now

    def expanded(self, now: float) -> bool:
        return self.state != "idle" or (now - self._last_active) < self.hold

    def settled(self, now: float) -> bool:
        """At rest and fully closed: nothing is moving, so the window does not need redrawing at all."""
        return (not self.expanded(now) and abs(self.width - IDLE_W) < 0.3 and abs(self._vel) < 0.5
                and max(self.bars) < 0.115 and all(abs(a - b) < 2 for a, b in zip(self.color, COLORS["idle"])))

    def goal_width(self, now: float) -> float:
        if not self.expanded(now):
            return float(IDLE_W)
        shown = self.caption or STATE_WORDS.get(self.state, "")
        return min(CANVAS_W - 20.0, ACTIVE_BASE + min(len(shown), 26) * CHAR_PX)

    def step(self, now: float, dt: float | None = None) -> dict:
        if dt is None:
            dt = 1 / 60 if self._last_t is None else now - self._last_t
        self._last_t = now
        dt = max(0.001, min(dt, 0.05))
        goal = self.goal_width(now)
        self._vel += (goal - self.width) * 260.0 * dt                    # spring towards the goal ...
        self._vel *= math.exp(-26.0 * dt)                                # ... with friction, so no wobble
        self.width += self._vel * dt

        frame = orbmath.orb_frame(self.state, now, self.level, self.spectrum)
        raw = frame["bars"]
        target = [raw[int(i * len(raw) / BAR_N)] for i in range(BAR_N)]
        if self.state == "idle":
            target = [0.09] * BAR_N                      # calm and still at rest (so nothing needs redrawing)
        for i, goal_h in enumerate(target):                              # fast attack, slow release
            k = 30.0 if goal_h > self.bars[i] else 9.0
            self.bars[i] += (goal_h - self.bars[i]) * (1 - math.exp(-k * dt))
        smooth = [self.bars[max(0, i - 1)] * 0.25 + self.bars[i] * 0.5 + self.bars[min(BAR_N - 1, i + 1)] * 0.25
                  for i in range(BAR_N)]                                 # soften neighbouring bars into a wave
        goal_color = COLORS.get(self.state, COLORS["idle"])
        self.color = _mix(self.color, goal_color, 1 - math.exp(-8.0 * dt))     # colours cross-fade
        if all(abs(a - b) < 6 for a, b in zip(self.color, goal_color)):         # whole-number colours can stall just short
            self.color = tuple(goal_color)
        reveal = max(0.0, min(1.0, (self.width - IDLE_W) / (ACTIVE_BASE - IDLE_W + 40)))
        return {"width": self.width, "bars": smooth, "glow": frame["glow"], "scale": frame["scale"],
                "color": self.color, "state": self.state, "reveal": reveal, "caption": self.caption}


# ----------------------------------------------------------------------------------------- drawing
_fonts: dict = {}


def _font(px: float):
    from PIL import ImageFont
    key = round(px)
    if key not in _fonts:
        for name in ("seguisb.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
            try:
                _fonts[key] = ImageFont.truetype(name, key)
                break
            except OSError:
                continue
        else:
            _fonts[key] = ImageFont.load_default()
    return _fonts[key]


def render(f: dict, scale: float = 1.0):
    """One frame as a transparent RGBA image of (CANVAS_W x CANVAS_H) * scale."""
    from PIL import Image, ImageDraw
    ss = 2                                   # 2x supersampling is plenty and half the work of 3x
    k = ss * scale
    margin = max(0, int((CANVAS_W - math.ceil(f["width"]) - 28) / 2))      # only the strip the pill occupies is painted
    tile_w = CANVAS_W - 2 * margin
    size = (round(tile_w * k), round(CANVAS_H * k))
    base = Image.new("RGBA", size, (0, 0, 0, 0))

    def layer():
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        return img, ImageDraw.Draw(img)

    w, glow, color = f["width"], f["glow"], tuple(f["color"])
    x0, x1 = (tile_w - w) / 2, (tile_w + w) / 2
    y0 = (CANVAS_H - PILL_H) / 2
    y1, cy = y0 + PILL_H, CANVAS_H / 2

    def box(grow=0.0, dy=0.0):
        return [(x0 - grow) * k, (y0 - grow + dy) * k, (x1 + grow) * k, (y1 + grow + dy) * k]

    # soft shadow
    img, d = layer()
    for grow, alpha in ((6, 7), (4, 10), (2.5, 14), (1, 20)):
        d.rounded_rectangle(box(grow, 2.5), radius=(PILL_H / 2 + grow) * k, fill=(0, 0, 0, alpha))
    base = Image.alpha_composite(base, img)

    # body and hairline edge
    img, d = layer()
    d.rounded_rectangle(box(), radius=PILL_H / 2 * k, fill=(13, 15, 19, 238))
    base = Image.alpha_composite(base, img)
    img, d = layer()
    tint = _mix((255, 255, 255), color, 0.5 * glow)
    d.rounded_rectangle(box(), radius=PILL_H / 2 * k, outline=(*tint, 46), width=max(1, round(k)))
    base = Image.alpha_composite(base, img)

    # status light with a soft halo
    img, d = layer()
    ox, r = x0 + 20, 4.6 * f["scale"]
    for halo, alpha in ((5.0, 16), (3.4, 30), (1.8, 60)):
        rr = (r + halo * (0.6 + 0.6 * glow)) * k
        d.ellipse([ox * k - rr, cy * k - rr, ox * k + rr, cy * k + rr], fill=(*color, alpha))
    d.ellipse([ox * k - r * k, cy * k - r * k, ox * k + r * k, cy * k + r * k], fill=(*color, 255))
    base = Image.alpha_composite(base, img)

    # the wave: rounded bars, more of them as the capsule opens
    img, d = layer()
    wx = x0 + 36
    visible = IDLE_BARS + f["reveal"] * (BAR_N - IDLE_BARS)
    for i, h in enumerate(f["bars"]):
        fade = max(0.0, min(1.0, visible - i))
        if fade <= 0:
            break
        half = max(1.4, (1.6 + h * MAX_BAR) * 0.5) * (0.35 + 0.65 * fade)
        cx = wx + i * PITCH
        shade = _mix(color, (255, 255, 255), 0.25 * h)
        d.rounded_rectangle([(cx - BAR_W / 2) * k, (cy - half) * k, (cx + BAR_W / 2) * k, (cy + half) * k],
                            radius=BAR_W / 2 * k, fill=(*shade, round(235 * fade)))
    base = Image.alpha_composite(base, img)

    # caption
    text = f.get("caption") or ""
    tx = wx + visible * PITCH + 8
    room = x1 - 16 - tx
    if text and f["reveal"] > 0.55 and room > 24:
        font = _font(11.5 * k)
        while text and font.getlength(text) > room * k:
            text = text[:-2].rstrip() + "…" if not text.endswith("…") else text[:-2] + "…"
            if len(text) < 3:
                text = ""
                break
        if text:
            img, d = layer()
            alpha = round(255 * min(1.0, (f["reveal"] - 0.55) / 0.3))
            d.text((tx * k, cy * k), text, font=font, fill=(*INK, alpha), anchor="lm")
            base = Image.alpha_composite(base, img)

    tile = base.resize((round(tile_w * scale), round(CANVAS_H * scale)), Image.BILINEAR if scale == 1 else Image.LANCZOS)
    full = Image.new("RGBA", (round(CANVAS_W * scale), round(CANVAS_H * scale)), (0, 0, 0, 0))
    full.paste(tile, (round(margin * scale), 0))
    return full


# ------------------------------------------------------------------------------- the window (Windows)
class _LayeredSurface:
    """Pushes premultiplied-alpha frames to a Windows layered window (UpdateLayeredWindow)."""

    def __init__(self, hwnd: int, width: int, height: int):
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        self.hwnd, self.w, self.h = hwnd, width, height

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD)]

        class BLEND(ctypes.Structure):
            _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                        ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

        H, P = wintypes.HANDLE, ctypes.c_void_p
        u.GetDC.restype, u.GetDC.argtypes = H, [wintypes.HWND]
        u.ReleaseDC.argtypes = [wintypes.HWND, H]
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = H, [H]
        g.CreateDIBSection.restype = H
        g.CreateDIBSection.argtypes = [H, P, wintypes.UINT, ctypes.POINTER(P), H, wintypes.DWORD]
        g.SelectObject.restype, g.SelectObject.argtypes = H, [H, H]
        u.UpdateLayeredWindow.argtypes = [wintypes.HWND, H, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
                                          H, ctypes.POINTER(wintypes.POINT), wintypes.COLORREF, ctypes.POINTER(BLEND),
                                          wintypes.DWORD]
        header = BITMAPINFOHEADER()
        header.biSize, header.biWidth, header.biHeight = ctypes.sizeof(header), width, -height      # top-down
        header.biPlanes, header.biBitCount = 1, 32
        self.screen_dc = u.GetDC(None)
        self.mem_dc = g.CreateCompatibleDC(self.screen_dc)
        self.bits = ctypes.c_void_p()
        self.bitmap = g.CreateDIBSection(self.screen_dc, ctypes.byref(header), 0, ctypes.byref(self.bits), None, 0)
        g.SelectObject(self.mem_dc, self.bitmap)
        self.blend = BLEND(0, 0, 255, 1)                  # AC_SRC_OVER, per-pixel alpha
        self.u = u

    def move_and_draw(self, x: int, y: int, image) -> None:
        ct, wt = self.ct, self.wt
        data = image.convert("RGBa").tobytes("raw", "BGRa")           # premultiplied BGRA, what Windows wants
        ct.memmove(self.bits, data, len(data))
        self.u.UpdateLayeredWindow(self.hwnd, self.screen_dc, ct.byref(wt.POINT(x, y)), ct.byref(wt.SIZE(self.w, self.h)),
                                   self.mem_dc, ct.byref(wt.POINT(0, 0)), 0, ct.byref(self.blend), 2)


class Capsule:
    def __init__(self, cfg: dict, on_click=None, on_hide=None, start_visible: bool = True):
        cap = cfg.get("capsule", {})
        self.model = CapsuleModel(float(cap.get("idle_hold_seconds", 3.0)))
        self.top = int(cap.get("top_margin", 8))
        self.on_click, self.on_hide = on_click, on_hide
        self.visible = bool(start_visible)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.ready = threading.Event()

    @staticmethod
    def available() -> bool:
        if os.name != "nt":
            return False
        try:
            import tkinter  # noqa: F401
            import PIL      # noqa: F401
            return True
        except Exception:
            return False

    def update(self, state, level, spectrum, caption) -> None:     # called from the terminal's loop
        self.model.update(state, level, spectrum, caption, time.monotonic())

    def set_visible(self, on: bool) -> None:
        self.visible = bool(on)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="Capsule", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:                                         # everything here is the capsule's own thread
        import ctypes
        import tkinter as tk
        try:                                                        # crisp on high-DPI screens, for this thread only
            ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass
        root = tk.Tk()
        if not self.visible:
            root.withdraw()                                         # on-demand pill: never flashes on screen at start-up
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        try:
            scale = max(1.0, user32.GetDpiForWindow(hwnd) / 96.0)
        except Exception:
            scale = 1.0
        w, h = round(CANVAS_W * scale), round(CANVAS_H * scale)
        x = (root.winfo_screenwidth() - w) // 2
        y = round((self.top - (CANVAS_H - PILL_H) / 2) * scale)
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.update_idletasks()
        # layered (per-pixel alpha), never takes focus, no taskbar button, always on top
        style = user32.GetWindowLongW(hwnd, -20) | 0x00080000 | 0x08000000 | 0x00000080 | 0x00000008
        user32.SetWindowLongW(hwnd, -20, style)
        surface = _LayeredSurface(hwnd, w, h)
        root.bind("<Button-1>", lambda e: self.on_click and self.on_click())
        root.bind("<Button-3>", lambda e: self.on_hide and self.on_hide())
        self.ready.set()
        state = {"shown": bool(self.visible), "raise": 0.0, "still": False}

        def tick():
            started = time.monotonic()
            if self._stop.is_set():
                root.destroy()
                return
            if self.visible != state["shown"]:
                root.deiconify() if self.visible else root.withdraw()
                state["shown"] = self.visible
                state["still"] = False
            delay = 33                                              # 30 frames a second while something moves
            if state["shown"]:
                if started - state["raise"] > 1.5:                  # keep above other topmost windows
                    root.attributes("-topmost", True)
                    root.lift()
                    state["raise"] = started
                if self.model.settled(started) and state["still"]:
                    delay = 150                                     # resting: draw nothing, just wait
                else:
                    surface.move_and_draw(x, y, render(self.model.step(started), scale))
                    state["still"] = self.model.settled(started)
            else:
                delay = 250
            root.after(max(1, delay - round((time.monotonic() - started) * 1000)), tick)

        root.after(33, tick)
        root.mainloop()
