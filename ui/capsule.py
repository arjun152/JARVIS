"""The capsule: a small floating pill at the top of the screen with Bolt, the pill bot, inside it.

Bolt is drawn with Pillow from the same shapes as the design, shrunk for smooth edges, then shown through a
Windows layered window with real per-pixel transparency.
Built to be light: every pose is drawn once and kept, and the window is repainted only when the picture changes.
CapsuleModel holds the movement and chooses Bolt's mood (no window needed, so it is tested);
render() paints one frame; Capsule owns the window and its thread."""
from __future__ import annotations

import math
import os
import random
import re
import threading
import time
from functools import lru_cache

from ui.bolt_antics import ANTICS, antic_frame

CANVAS_W, CANVAS_H, PILL_H = 340, 68, 44
IDLE_W = 58
BOT_X, UNIT = 6.0, 0.4                      # bot's left edge in the pill; screen pixels per drawing unit
TEXT_X, TEXT_PAD, TEXT_PX = 58, 13, 11.5
SS = 4                                      # poses are drawn 4x larger and shrunk (once each, then reused)
SLEEP_AFTER = 180.0                         # seconds of quiet before an always-on pill dozes off
WAKE_SECONDS = 1.1
ANTIC_GAP = (2.0, 5.0)                       # calm seconds between two random expressions
STATE_WORDS = {"idle": "", "listening": "Listening", "thinking": "Working", "speaking": "Speaking", "error": "Problem"}
INK = (232, 236, 241)
CYAN, DARK = "#5ff2ff", "#0a0a0c"
REPLY_MOODS = (                             # words in JARVIS's reply that change Bolt's face while it speaks
    ("love", r"you(?:'|\u2019)re welcome|my pleasure|thank you|thanks\b"),
    ("laugh", r"\b(?:ha(?:ha)+|ha ha|hehe|lol)\b"),
    ("huh", r"didn(?:'|\u2019)t (?:catch|hear|get|understand)|say (?:that|it) again|pardon\b"),
    ("sneeze", r"\bbless you\b|\bachoo\b"),
)


def ellipsize(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "\u2026"


def caption_for(state: str, step: str = "", reply_tail: str = "") -> str:
    """The short line beside Bolt: a plain state word, or what JARVIS is doing / saying."""
    if state == "speaking" and reply_tail:
        return reply_tail
    if state == "thinking" and step:
        return step
    return STATE_WORDS.get(state, "")


def reply_mood(text: str) -> str:
    low = (text or "").lower()
    return next((mood for mood, pattern in REPLY_MOODS if re.search(pattern, low)), "speak")


def _q(value: float, step: float) -> float:
    return round(round(value / step) * step, 3)


def _keys(p: float, points) -> float:
    """Value at position p (0..1) on a list of (position, value) keyframes."""
    for (a, va), (b, vb) in zip(points, points[1:]):
        if p <= b:
            return va + (vb - va) * (0.5 - 0.5 * math.cos(math.pi * (p - a) / max(1e-9, b - a)))
    return points[-1][1]


def pose_for(mood: str, t: float, now: float, level: float = 0.0) -> tuple:
    """How Bolt stands right now: (sx, sy, turn, dx, dy, eye_dx, eye_sy, symbol).

    Values are rounded to coarse steps so that the same few pictures come round again and again."""
    sx = sy = eye_sy = 1.0
    turn = dx = dy = eye_dx = 0.0
    sym: tuple = ()

    def wave(period):                        # 0 -> 1 -> 0 once per period
        return 0.5 - 0.5 * math.cos(2 * math.pi * t / period)

    def breathe(period):
        return 1 + 0.05 * wave(period), 1 - 0.05 * wave(period)

    def hop(period):
        p = (t % period) / period
        return (_keys(p, ((0, 1), (.1, 1.12), (.3, 1), (1, 1))), _keys(p, ((0, 1), (.1, .88), (.3, 1), (1, 1))),
                _keys(p, ((0, 0), (.1, 0), (.3, -10), (.55, 0), (1, 0))))

    if mood in ("idle", "listen", "speak") and now % 3.5 > 3.25:
        eye_sy = 0.1                         # blink
    if mood == "wake":
        sx, sy, dy = hop(1.1)
        sym = (_q(1 + 0.2 * wave(1.2), 0.1),)
    elif mood == "listen":
        turn = 6 * wave(2.4)
        sym = (_q(1 + 0.2 * wave(1.2) + 0.25 * min(1.0, level), 0.1),)
    elif mood == "think":
        eye_dx = -6 + 9 * wave(2.0)
        sym = tuple(_q(0.25 + 0.75 * max(0.0, math.sin(math.pi * ((t - d) % 1.2) / 0.96)), 0.25) for d in (0, .2, .4))
    elif mood == "speak":
        sx, sy = breathe(0.6)
        sym = tuple(_q(1 - 0.7 * (0.5 - 0.5 * math.cos(2 * math.pi * (t - d))), 0.14) for d in (0, .17, .34))
    elif mood == "done":
        sx, sy, dy = hop(2.0)
        sym = (_q(1 + 0.2 * wave(1.2), 0.1),)
    elif mood == "laugh":
        turn = 6 * math.sin(2 * math.pi * t / 0.4)
        sym = (_q(1 + 0.2 * wave(1.2), 0.1),)
    elif mood == "oops":
        dx = _keys((t % 1.6) / 1.6, ((0, 0), (.08, -5), (.16, 5), (.24, -5), (.32, 5), (.4, 0), (1, 0)))
        sym = (_q(1 + 0.2 * wave(1.2), 0.1),)
    elif mood == "huh":
        turn = _keys((t % 3.0) / 3.0, ((0, 0), (.3, -13), (.75, -13), (1, 0)))
        sym = (_q(1 + 0.2 * wave(1.2), 0.1),)
    elif mood == "love":
        sx, sy = breathe(1.0)
        sym = (_q(1 + 0.2 * wave(1.2), 0.1),)
    elif mood == "sneeze":
        p = (t % 2.4) / 2.4
        sx = _keys(p, ((0, 1), (.45, 1), (.55, 1.1), (.65, 1.15), (.8, 1), (1, 1)))
        sy = _keys(p, ((0, 1), (.45, 1), (.55, 1.1), (.65, .85), (.8, 1), (1, 1)))
        turn = _keys(p, ((0, 0), (.45, 0), (.55, -10), (.65, 9), (.8, 0), (1, 0)))
        sym = (_q(_keys(p, ((0, 0), (.58, 0), (.66, 1), (1, 0))), 0.25),)
    return (_q(sx, 0.02), _q(sy, 0.02), _q(turn, 1.0), _q(dx, 1.0), _q(dy, 1.0), _q(eye_dx, 1.5), eye_sy, sym)


class CapsuleModel:
    """The width follows a damped spring; the state (and a few events) choose Bolt's mood."""

    def __init__(self, hold_seconds: float = 3.0):
        self.hold = float(hold_seconds)
        self.state, self.level, self.caption = "idle", 0.0, ""
        self.width, self._vel = float(IDLE_W), 0.0
        self.mood, self._mood_since = "idle", 0.0
        self._last_active, self._last_t, self._quiet_since = -1e9, None, None
        self._wake_until, self._finished = -1e9, False
        self.antic, self._antic_at, self._next_antic = None, 0.0, None
        self._bag: list = []                                             # shuffled, so none repeats until all have played

    def update(self, state: str, level: float, spectrum, caption: str, now: float) -> None:
        if state == "listening" and self.state == "idle" and not self.expanded(now):
            self._wake_until = now + WAKE_SECONDS            # "Hey Jarvis": hop up and say "Yes?"
        if state == "idle" and self.state != "idle":
            self._finished = self.state in ("thinking", "speaking")
            self._quiet_since = now
        if self._quiet_since is None:
            self._quiet_since = now
        self.state, self.level, self.caption = state, level, caption or ""
        if state != "idle":
            self._last_active = now

    def expanded(self, now: float) -> bool:
        return self.state != "idle" or (now - self._last_active) < self.hold

    def settled(self, now: float) -> bool:
        """At rest and fully closed."""
        return not self.expanded(now) and abs(self.width - IDLE_W) < 0.3 and abs(self._vel) < 0.5

    def moving(self) -> bool:
        return abs(self._vel) > 2.0

    def look(self, now: float) -> tuple:
        """(mood, words) to show now."""
        if self.state == "listening":
            if now < self._wake_until:
                return "wake", "Yes?"
            return "listen", self.caption or "Listening"
        if self.state == "thinking":
            return "think", self.caption or "Working"
        if self.state == "speaking":
            return reply_mood(self.caption), self.caption or "Speaking"
        if self.state == "error":
            return "oops", self.caption or "Problem"
        if self.expanded(now):
            return ("done", "Done") if self._finished else ("idle", "")
        asleep = self._quiet_since is not None and now - self._quiet_since > SLEEP_AFTER
        return ("sleep", "") if asleep else ("idle", "")

    def _play(self, mood: str, now: float):
        """(eye mood, pose) of the random expression running now, or None."""
        if mood != "idle":
            self.antic, self._next_antic = None, None                    # real work always comes first
            return None
        if self.antic and now - self._antic_at >= ANTICS[self.antic][1]:
            self.antic, self._next_antic = None, None
        if self.antic is None:
            if self._next_antic is None:
                self._next_antic = now + random.uniform(*ANTIC_GAP)
            if now < self._next_antic:
                return None
            if not self._bag:
                self._bag = random.sample(list(ANTICS), len(ANTICS))
            self.antic, self._antic_at = self._bag.pop(), now
        return antic_frame(self.antic, now - self._antic_at)

    def goal_width(self, now: float) -> float:
        words = self.look(now)[1] if self.expanded(now) else ""
        if not words:
            return float(IDLE_W)
        return float(min(CANVAS_W - 20, math.ceil(TEXT_X + _text_width(" ".join(words.split())[:60]) + TEXT_PAD)))

    def step(self, now: float, dt: float | None = None) -> dict:
        if dt is None:
            dt = 1 / 60 if self._last_t is None else now - self._last_t
        self._last_t = now
        dt = max(0.001, min(dt, 0.05))
        goal = self.goal_width(now)
        self._vel += (goal - self.width) * 260.0 * dt                    # spring towards the goal ...
        self._vel *= math.exp(-26.0 * dt)                                # ... with friction, so no wobble
        self.width += self._vel * dt
        if abs(goal - self.width) < 0.3 and abs(self._vel) < 2.0:
            self.width, self._vel = goal, 0.0

        mood, words = self.look(now)
        if mood != self.mood:
            self.mood, self._mood_since = mood, now
        if mood == "sleep" or (mood == "idle" and not self.expanded(now)):
            t = 0.0                                                      # resting: perfectly still
        else:
            t = now - self._mood_since
        pose = pose_for(mood, t, now, self.level if self.state == "listening" else 0.0)
        playing = self._play(mood, now)
        if playing:
            mood, pose = playing
        reveal = max(0.0, min(1.0, (self.width - IDLE_W) / 40.0))
        return {"width": round(self.width), "mood": mood, "pose": pose,
                "caption": words if self.expanded(now) else "", "reveal": _q(reveal, 0.2)}


# ----------------------------------------------------------------------------------------- drawing
_fonts: dict = {}


def _font(px: float):
    from PIL import ImageFont
    key = round(px)
    if key not in _fonts:
        for name in ("segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
            try:
                _fonts[key] = ImageFont.truetype(name, key)
                break
            except OSError:
                continue
        else:
            _fonts[key] = ImageFont.load_default()
    return _fonts[key]


@lru_cache(maxsize=64)
def _text_width(text: str) -> float:
    try:
        return _font(TEXT_PX * 4).getlength(text) / 4
    except Exception:                        # no Pillow (tests of the movement only)
        return len(text) * 6.5


def _points(path: str) -> list:
    """An SVG path (M L H Q C Z, and relative q) as lists of points, one list per stroke."""
    tokens = re.findall(r"[A-Za-z]|-?\d*\.?\d+", path)
    strokes, pts, cmd, i, x, y = [], [], "", 0, 0.0, 0.0

    def take(n):
        nonlocal i
        values = [float(v) for v in tokens[i:i + n]]
        i += n
        return values

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                pts.append(pts[0])
                continue
        if cmd == "M":
            if pts:
                strokes.append(pts)
            x, y = take(2)
            pts, cmd = [(x, y)], "L"
        elif cmd == "L":
            x, y = take(2)
            pts.append((x, y))
        elif cmd == "H":
            x = take(1)[0]
            pts.append((x, y))
        else:
            n = 3 if cmd == "C" else 2
            v = take(n * 2)
            if cmd == "q":
                v = [a + (x if k % 2 == 0 else y) for k, a in enumerate(v)]
            ctrl = [(x, y)] + [(v[k], v[k + 1]) for k in range(0, len(v), 2)]
            for step in range(1, 21):
                u, line = step / 20, ctrl
                while len(line) > 1:
                    line = [(a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u) for a, b in zip(line, line[1:])]
                pts.append(line[0])
            x, y = ctrl[-1]
    strokes.append(pts)
    return strokes


# the drawing area, in the design's own units (the bot is 116 x 100; symbols reach a little outside)
_LEFT, _TOP, _RIGHT, _BOTTOM = -24, -34, 144, 124


class _Art:
    """A transparent layer that is drawn on in the design's units."""

    def __init__(self, k: float):
        from PIL import Image, ImageDraw
        self.k = k
        self.img = Image.new("RGBA", (round((_RIGHT - _LEFT) * k), round((_BOTTOM - _TOP) * k)), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    def at(self, x, y):
        return ((x - _LEFT) * self.k, (y - _TOP) * self.k)

    def rect(self, x, y, w, h, r, fill, stroke=None, sw=0.0):
        g = sw / 2 if stroke else 0.0
        self.d.rounded_rectangle([*self.at(x - g, y - g), *self.at(x + w + g, y + h + g)], radius=(r + g) * self.k,
                                 fill=fill, outline=stroke, width=max(1, round(sw * self.k)))

    def circle(self, x, y, r, fill):
        self.d.ellipse([*self.at(x - r, y - r), *self.at(x + r, y + r)], fill=fill)

    def path(self, d, fill=None, stroke=None, sw=0.0, dx=0.0, dy=0.0, scale=1.0):
        for stroke_pts in _points(d):
            pts = [self.at(x * scale + dx, y * scale + dy) for x, y in stroke_pts]
            if fill:
                self.d.polygon(pts, fill=fill)
            if stroke:
                width = max(1, round(sw * self.k))
                self.d.line(pts, fill=stroke, width=width, joint="curve")
                for px, py in (pts[0], pts[-1]):                      # round ends
                    self.d.ellipse([px - width / 2, py - width / 2, px + width / 2, py + width / 2], fill=stroke)

    def text(self, x, y, words, size, fill):
        self.d.text(self.at(x, y), words, font=_font(size * self.k), fill=fill, anchor="ls")


@lru_cache(maxsize=4)
def _body(k: float):
    """Head, visor, ears and cap: the parts that never change."""
    from PIL import Image
    art = _Art(k)
    art.rect(8, 28, 84, 69, 26, DARK, CYAN, 2.5)
    art.path("M14 48Q50 40 86 48Q90 70 74 82Q60 86 50 78Q40 86 26 82Q10 70 14 48Z", "#101a30", "#2b4a7a", 1.5)
    glint = _Art(k)
    glint.path("M27 49H35L27 72H21Z", (255, 255, 255, 31))
    art.img = Image.alpha_composite(art.img, glint.img)
    art = _redraw(art)
    for x in (0, 87):
        art.rect(x, 49, 13, 30, 6, "#1b2233", CYAN, 2.5)
    art.path("M15 37Q16 4 50 4Q84 4 85 37Q50 27 15 37Z", "#2f5bff")
    art.path("M20 33L-7 36Q-6 25 18 24Z", "#1a37b8")
    art.path("M55 8L41 22H50L45 33L61 17H52Z", "#ffd60a")
    return art.img


def _redraw(art):
    from PIL import ImageDraw
    art.d = ImageDraw.Draw(art.img)
    return art


@lru_cache(maxsize=32)
def _eyes(mood: str, k: float):
    """One mood's eyes with their glow. Coordinates include the design's 6-unit drop."""
    from PIL import Image, ImageFilter
    art = _Art(k)
    glow, y0 = CYAN, 6

    def squares(*boxes):
        for x, y, w, h in boxes:
            art.rect(x, y + y0, w, h, w * 0.35, CYAN)

    def lines(*paths, sw=6, color=CYAN):
        for p in paths:
            art.path(p, stroke=color, sw=sw, dy=y0)

    if mood == "wake":
        squares((22, 44, 22, 23), (56, 44, 22, 23))
    elif mood == "listen":
        squares((23, 46, 20, 21), (57, 46, 20, 21))
    elif mood == "think":
        squares((29, 42, 16, 17), (63, 42, 16, 17))
    elif mood == "speak":
        squares((25, 47, 16, 17), (59, 47, 16, 17))
    elif mood == "done":
        lines("M24 58Q33 46 42 58")
        squares((58, 46, 18, 19))
    elif mood == "laugh":
        lines("M24 60Q33 46 42 60", "M58 60Q67 46 76 60")
    elif mood == "oops":
        glow = "#ff5a5f"
        lines("M26 49L40 63M40 49L26 63", "M60 49L74 63M74 49L60 63", color=glow)
    elif mood == "sleep":
        lines("M25 56Q33 64 41 56", "M59 56Q67 64 75 56", sw=5)
    elif mood == "huh":
        squares((27, 52, 12, 13), (55, 41, 24, 25))
    elif mood == "love":
        glow = "#ff4d79"
        for x in (33, 67):
            art.path("M0 9C-14 0 -11 -10 -4 -9Q-1 -8 0 -5Q1 -8 4 -9C11 -10 14 0 0 9Z", glow, dx=x, dy=58 + y0, scale=1.1)
    elif mood == "sneeze":
        lines("M26 48L40 56L26 64", "M74 48L60 56L74 64")
    else:
        squares((25, 49, 16, 17), (59, 49, 16, 17))
    halo = Image.new("RGBA", art.img.size, glow)
    halo.putalpha(art.img.getchannel("A").filter(ImageFilter.GaussianBlur(3 * k)))
    return Image.alpha_composite(halo, art.img)


def _symbol(mood: str, sym: tuple, k: float):
    """The little sign beside Bolt: ! waves dots bars tick ha drop z ? heart puff."""
    art = _Art(k)
    if sym == (0.0,):
        return art.img
    s = sym[0] if sym else 1.0

    def grow(cx, cy, path):
        return dict(d=path, dx=cx * (1 - s), dy=cy * (1 - s), scale=s)

    if mood == "wake":
        art.text(97, 28, "!", 34 * s, "#ff730f")
    elif mood == "listen":
        for p in ("M96 38q7 10 0 20", "M104 30q13 18 0 36"):
            art.path(stroke="#ff730f", sw=4 * s, **grow(103, 48, p))
    elif mood == "think":
        for (x, y, r), a in zip(((80, 16, 4), (93, 11, 5), (108, 8, 6)), sym):
            art.circle(x, y, r, (31, 128, 255, round(255 * a)))
    elif mood == "speak":
        for x, h in zip((100, 107, 114), sym):
            art.rect(x, 63 - 11 * h, 5, 22 * h, 2.5, "#2f8cff")
    elif mood == "done":
        art.path(stroke="#17a35a", sw=5, **grow(102, 18, "M94 19L100 26L111 10"))
    elif mood == "laugh":
        art.text(90, 28, "ha", 34 * s, "#ff730f")
    elif mood == "oops":
        art.path(fill="#3aa0ff", **grow(96, 26, "M96 14Q108 32 96 36Q84 32 96 14Z"))
    elif mood == "sleep":
        art.text(92, 28, "z", 34 * s, "#aab4c0")
    elif mood == "huh":
        art.text(94, 28, "?", 34 * s, "#8a4bd6")
    elif mood == "love":
        art.path("M0 9C-14 0 -11 -10 -4 -9Q-1 -8 0 -5Q1 -8 4 -9C11 -10 14 0 0 9Z", "#ff4d79", dx=101, dy=18, scale=1.1 * s)
    elif mood == "sneeze" and s > 0:
        for x, y, r in ((96, 78, 7), (108, 70, 5), (108, 86, 4)):
            art.circle(x + 10 * s, y, r * (0.4 + 0.6 * s), (170, 180, 192, round(255 * s)))
    return art.img


@lru_cache(maxsize=1500)
def bot_image(mood: str, pose: tuple, scale: float):
    """Bolt in one pose, at screen size. Kept, so each pose is only ever drawn once."""
    from PIL import Image
    sx, sy, turn, dx, dy, eye_dx, eye_sy, sym = pose
    k = UNIT * scale * SS
    img = _body(k).copy()

    eyes = _eyes(mood, k)
    if eye_dx or eye_sy != 1.0:
        cy = (63 - _TOP) * k                                            # blink around the eyes' middle
        eyes = eyes.transform(eyes.size, Image.AFFINE, (1, 0, -eye_dx * k, 0, 1 / eye_sy, cy - cy / eye_sy),
                              Image.BILINEAR)
    img.alpha_composite(eyes)
    img.alpha_composite(_symbol(mood, sym, k))

    # squash, lean and hop around the bottom middle of the bot, as in the design
    if (sx, sy, turn, dx, dy) != (1, 1, 0, 0, 0):
        ox, oy = (58 - _LEFT) * k, (100 - _TOP) * k
        tx, ty = dx * k * 1.25, dy * k * 1.25                            # design moves are in large-size pixels
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        matrix = (c / sx, s / sx, ox - (c * (ox + tx) + s * (oy + ty)) / sx,
                  -s / sy, c / sy, oy - (-s * (ox + tx) + c * (oy + ty)) / sy)
        img = img.transform(img.size, Image.AFFINE, matrix, Image.BILINEAR)
    size = (round((_RIGHT - _LEFT) * UNIT * scale), round((_BOTTOM - _TOP) * UNIT * scale))
    return img.convert("RGBa").resize(size, Image.BOX).convert("RGBA")


@lru_cache(maxsize=48)
def _pill(width: int, scale: float):
    """The dark pill with its cyan ring and soft blue glow."""
    from PIL import Image, ImageDraw, ImageFilter
    k = scale * 3
    size = (round(CANVAS_W * k), round(CANVAS_H * k))
    x0, x1 = (CANVAS_W - width) / 2, (CANVAS_W + width) / 2
    y0, y1 = (CANVAS_H - PILL_H) / 2, (CANVAS_H + PILL_H) / 2

    def shape(grow, fill):
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle([(x0 - grow) * k, (y0 - grow) * k, (x1 + grow) * k, (y1 + grow) * k],
                                              radius=(PILL_H / 2 + grow) * k, fill=fill)
        return img

    out_size = (round(CANVAS_W * scale), round(CANVAS_H * scale))
    glow = shape(1, (47, 140, 255, 102)).resize(out_size, Image.BOX).filter(ImageFilter.GaussianBlur(4.5 * scale))
    ring = shape(1, (95, 242, 255, 85))
    ring.paste(shape(0, (13, 15, 19, 255)), (0, 0), shape(0, (255, 255, 255, 255)))
    return Image.alpha_composite(glow, ring.convert("RGBa").resize(out_size, Image.BOX).convert("RGBA"))


@lru_cache(maxsize=16)
def _words(text: str, room: int, scale: float):
    """The caption as its own small picture, cut to fit."""
    from PIL import Image, ImageDraw
    font = _font(TEXT_PX * scale)
    text = " ".join(text.split())
    if font.getlength(text) > room * scale:
        while text and font.getlength(text + "\u2026") > room * scale:
            text = text[:-1].rstrip()
        text += "\u2026"
    img = Image.new("RGBA", (max(1, math.ceil(room * scale) + 2), round(PILL_H * scale)), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((0, PILL_H * scale / 2), text, font=font, fill=(*INK, 255), anchor="lm")
    return img


def render(f: dict, scale: float = 1.0):
    """One frame as a transparent RGBA image of (CANVAS_W x CANVAS_H) * scale."""
    width = f["width"]
    out = _pill(width, scale).copy()
    x0, y0 = (CANVAS_W - width) / 2, (CANVAS_H - PILL_H) / 2

    bot = bot_image(f["mood"], f["pose"], scale)
    out.alpha_composite(bot, (round((x0 + BOT_X + _LEFT * UNIT) * scale), round((y0 + 2 + _TOP * UNIT) * scale)))

    room = int(width - TEXT_X - TEXT_PAD + 2)
    if f["caption"] and f["reveal"] > 0 and room > 24:
        words = _words(f["caption"], room, scale)
        if f["reveal"] < 1:
            words = words.copy()
            words.putalpha(words.getchannel("A").point(lambda a: round(a * f["reveal"])))
        out.alpha_composite(words, (round((x0 + TEXT_X) * scale), round(y0 * scale)))
    return out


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
        state = {"shown": bool(self.visible), "raise": 0.0, "drawn": None}

        def tick():
            started = time.monotonic()
            if self._stop.is_set():
                root.destroy()
                return
            if self.visible != state["shown"]:
                root.deiconify() if self.visible else root.withdraw()
                state["shown"], state["drawn"] = self.visible, None
            delay = 250                                             # hidden: just wait
            if state["shown"]:
                if started - state["raise"] > 1.5:                  # keep above other topmost windows
                    root.attributes("-topmost", True)
                    root.lift()
                    state["raise"] = started
                frame = self.model.step(started)
                if frame != state["drawn"]:                         # same picture as last time: do nothing
                    surface.move_and_draw(x, y, render(frame, scale))
                    state["drawn"] = frame
                if self.model.moving() or self.model.antic:
                    delay = 20                                      # smooth while opening, closing or playing
                else:
                    delay = 150 if self.model.settled(started) else 80
            root.after(max(1, delay - round((time.monotonic() - started) * 1000)), tick)

        root.after(33, tick)
        root.mainloop()
