"""Draw with the mouse in Microsoft Paint. A drawing is a list of strokes; each stroke is a
list of (x, y) points on a 0..100 square canvas."""
import json
import math
import os
import re
import time

from automation import input_control, paintui, windows
from core import paths, stop


class DrawError(RuntimeError):
    pass


def _arc(cx, cy, rx, ry, start=0, end=360, steps=48):
    return [(cx + rx * math.cos(math.radians(start + (end - start) * i / steps)),
             cy + ry * math.sin(math.radians(start + (end - start) * i / steps))) for i in range(steps + 1)]


def _star():
    pts = []
    for i in range(11):
        r, a = (45 if i % 2 == 0 else 19), math.radians(-90 + 36 * i)
        pts.append((50 + r * math.cos(a), 52 + r * math.sin(a)))
    return [pts]


def _heart():
    pts = []
    for i in range(61):
        t = 2 * math.pi * i / 60
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((50 + 2.6 * x, 45 - 2.6 * y))
    return [pts]


def _flower():
    petals = [_arc(50 + 16 * math.cos(math.radians(a)), 35 + 16 * math.sin(math.radians(a)), 9, 9)
              for a in range(0, 360, 60)]
    return petals + [_arc(50, 35, 7, 7), [(50, 60), (50, 95)], _arc(62, 78, 12, 5)]


def _sun():
    rays = [[(50 + 26 * math.cos(math.radians(a)), 50 + 26 * math.sin(math.radians(a))),
             (50 + 44 * math.cos(math.radians(a)), 50 + 44 * math.sin(math.radians(a)))]
            for a in range(0, 360, 30)]
    return [_arc(50, 50, 20, 20)] + rays


SHAPES = {
    "circle": lambda: [_arc(50, 50, 40, 40)],
    "square": lambda: [[(15, 15), (85, 15), (85, 85), (15, 85), (15, 15)]],
    "triangle": lambda: [[(50, 12), (90, 85), (10, 85), (50, 12)]],
    "star": _star,
    "heart": _heart,
    "flower": _flower,
    "sun": _sun,
    "house": lambda: [[(20, 45), (80, 45), (80, 90), (20, 90), (20, 45)], [(14, 47), (50, 12), (86, 47)],
                      [(43, 90), (43, 65), (58, 65), (58, 90)],
                      [(27, 55), (38, 55), (38, 66), (27, 66), (27, 55)],
                      [(63, 55), (74, 55), (74, 66), (63, 66), (63, 55)]],
    "tree": lambda: [[(45, 95), (45, 62), (55, 62), (55, 95), (45, 95)], _arc(50, 38, 30, 26)],
    "smiley": lambda: [_arc(50, 50, 42, 42), _arc(36, 38, 5, 7), _arc(64, 38, 5, 7), _arc(50, 52, 24, 22, 20, 160)],
    "spiral": lambda: [[(50 + t / 26 * math.cos(t / 90), 50 + t / 26 * math.sin(t / 90)) for t in range(0, 1100, 8)]],
}


def builtin(subject: str):
    words = [w for w in subject.lower().strip(" .!?").split() if w not in ("a", "an", "the", "me", "simple")]
    name = " ".join(words)
    name = {"smiley face": "smiley", "smile": "smiley"}.get(name, name)
    return SHAPES[name]() if name in SHAPES else None


def _smooth(pts, steps=10):
    """A smooth curve through the points (Catmull-Rom)."""
    closed = len(pts) > 3 and pts[0] == pts[-1]
    p = [pts[-2]] + pts + [pts[1]] if closed else [pts[0]] + pts + [pts[-1]]
    out = [pts[0]]
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for i in range(1, steps + 1):
            t = i / steps
            out.append(tuple(0.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                    + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out


def parse_strokes(reply: str, detailed: bool = False) -> list:
    """One shape per line: L x,y ...  |  C x,y ...  |  E cx cy rx ry [start end]
    Colour lines: K name (pen colour for what follows)  |  F x,y (bucket fill, always moved to the end)."""
    strokes, fills, colour = [], [], None
    for line in reply.splitlines():
        words = line.split()
        if not words or words[0].upper() not in ("L", "C", "E", "K", "F"):
            continue
        kind = words[0].upper()
        try:
            if kind == "K":
                named = paintui.canonical(" ".join(words[1:]))
                if named:
                    colour = named
                    strokes.append({"k": colour})
                continue
            if kind == "F":
                x, y = map(float, words[1].split(","))
                fills.append({"f": [min(100.0, max(0.0, x)), min(100.0, max(0.0, y))], "c": colour or "black"})
                continue
            if kind == "E":
                stroke = _arc(*map(float, words[1:7]), steps=72)
            else:
                stroke = [tuple(map(float, w.split(","))) for w in words[1:]]
                if any(len(p) != 2 for p in stroke) or len(stroke) < 2:
                    continue
                if kind == "C":
                    stroke = _smooth(stroke)
            strokes.append([(min(100.0, max(0.0, x)), min(100.0, max(0.0, y))) for x, y in stroke])
        except (ValueError, TypeError):
            continue                         # skip one bad line, keep the rest
    max_strokes, max_points = (160, 12000) if detailed else (80, 6000)
    lines = [st for st in strokes if isinstance(st, list)]
    if not lines or len(lines) > max_strokes or sum(map(len, lines)) > max_points:
        raise DrawError("I could not plan that drawing. Try again or ask for something simpler.")
    return strokes + fills[:60]


PROMPT = """You are a professional illustrator drawing with pen strokes. Canvas 0..100, x right, y DOWN.
Output ONLY commands, one per line, no words:
L x,y x,y ...  straight lines
C x,y x,y ...  smooth curve through the points (repeat the first point to close it)
E cx cy rx ry [startDeg endDeg]  ellipse or arc (0=right, 90=down)
{colour}
Rules: one centred picture filling 8..92. Outline the main silhouette first, then secondary shapes, then
small details (face, fingers, folds, motion lines, ground shadow). Keep anatomy and proportions correct
(a standing person is about 7 heads tall; arms bend at elbows; hands and feet are drawn). Show action with
a pose, not a stick figure: use curves for muscles and clothes. Join parts exactly, no stray lines.
Example, a person throwing: E 40 14 6 7 / C 38,22 40,40 44,58 / C 40,26 56,20 70,10 / C 40,28 28,38 22,48 / C 44,58 36,76 30,92 / C 44,58 54,76 66,90
{size}"""
_COLOUR = """Colour is ON. Extra commands:
K name   pen colour for the lines that follow. Names: black gray lightgray white darkred red orange yellow green turquoise indigo purple brown pink gold lightyellow lime lightblue lavender
F x,y    paint-bucket fill at that point, inside a CLOSED outline, using the latest K colour
Draw every region you want coloured as a CLOSED shape (last point = first point) so fills cannot leak, with
black outlines. Put all F lines at the very end, one per region (skin, clothes, hair, sky, ground, objects),
each preceded by its K colour. Do not fill tiny details."""
_SIZE = {False: "Use 10 to 30 commands, whole numbers.",
         True: "This must look polished and detailed: use 40 to 90 commands, whole numbers."}
_DETAIL = re.compile(r"\b(professional(?:ly)?|highly|detailed|detail|realistic|high[- ]quality|masterpiece|"
                     r"beautiful|complex|intricate|best)\b", re.I)
_COLOUR_WORDS = re.compile(r"\b(colou?r(?:s|ed|ful)?|paint(?:ed)? it|fill(?:ed)?|vibrant)\b", re.I)
_PAINT = re.compile(r"\b(?:in|on|using|with)\s+(?:microsoft\s+|ms\s+)?paint\b", re.I)


def wants_color(text: str) -> bool:
    return bool(_COLOUR_WORDS.search(text) or _DETAIL.search(text))


def split_request(text: str) -> tuple[str, bool]:
    """('a man throwing a boomerang highly professional') -> ('a man throwing a boomerang', True)"""
    detailed = bool(_DETAIL.search(text))
    subject = _PAINT.sub("", _COLOUR_WORDS.sub("", _DETAIL.sub("", text)))
    subject = re.sub(r"\s+", " ", subject).strip(" ,.!?") or text.strip()
    return subject, detailed


def _cache_file():
    return paths.data_dir() / "draw_cache.json"


def _load_cache() -> dict:
    try:
        return json.loads(_cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache: dict) -> None:
    try:
        keep = dict(list(cache.items())[-40:])
        _cache_file().write_text(json.dumps(keep), encoding="utf-8")
    except OSError:
        pass


def plan_with_model(client, subject: str, detailed: bool = False, colored: bool = False) -> list:
    """Ask the model once for a drawing, then remember it on disk: repeats cost no tokens."""
    big = detailed or colored
    key = f"{'D' if detailed else 'S'}{'C' if colored else 'B'}:{subject.lower().strip()[:200]}"
    cache = _load_cache()
    if key in cache:
        return [item if isinstance(item, dict) else [tuple(p) for p in item] for item in cache[key]]
    messages = [{"role": "system", "content": PROMPT.format(colour=_COLOUR if colored else "", size=_SIZE[big])},
                {"role": "user", "content": f"Draw: {subject}"}]
    last_error = None
    for _ in range(2):                       # one retry if the model's reply cannot be parsed
        message = client.chat(messages, None, max_tokens=(4800 if colored else 3800) if big else 1800, effort="low")
        try:
            strokes = parse_strokes(message.get("content") or "", big)
            break
        except DrawError as exc:
            last_error = exc
    else:
        raise last_error
    cache[key] = strokes
    _save_cache(cache)
    return strokes


def _open_paint() -> int:
    def paint():
        return next((w for w in windows.list_windows() if w.exe == "mspaint"), None)
    os.startfile("mspaint")          # a fresh window, so we never draw over existing work
    time.sleep(2.5)
    front = windows.foreground_hwnd()
    win = next((w for w in windows.list_windows() if w.hwnd == front and w.exe == "mspaint"), None) or paint()
    if win is None:
        raise DrawError("Paint did not open, so nothing was drawn.")
    windows.focus(win.hwnd)
    windows.maximize(win.hwnd)
    time.sleep(1.0)
    if windows.foreground_hwnd() != win.hwnd:
        raise DrawError("Paint is not in front, so nothing was drawn.")
    return win.hwnd


def draw(strokes: list) -> str:
    """Draw in Paint. Returns '' or a short warning (for example colours could not be picked)."""
    hwnd = _open_paint()
    width, height = input_control.screen_size()
    size = int(height * 0.45)
    left, top = (width - size) // 2, int(height * 0.35)
    warning = ""
    ui = None
    if any(isinstance(item, dict) for item in strokes):
        try:
            ui = paintui.PaintUI(hwnd)
        except Exception:                       # package missing or UI Automation unavailable
            warning = "Colours need the uiautomation package, so I drew it in black."

    def screen(p):
        return int(left + p[0] * size / 100), int(top + p[1] * size / 100)

    last = None

    def go(x, y):
        nonlocal last
        stop.check()
        if last is not None:
            now = input_control.mouse_position()
            if abs(now[0] - last[0]) > 4 or abs(now[1] - last[1]) > 4:
                raise DrawError("You moved the mouse, so I stopped drawing.")
        input_control.drag_to(x, y)
        last = (x, y)
        time.sleep(0.004)

    filling = False
    for item in strokes:
        stop.check()
        if windows.foreground_hwnd() != hwnd:
            raise DrawError("Paint lost focus, so I stopped drawing.")
        if isinstance(item, dict):
            if ui is not None:
                if "f" in item and not filling:
                    filling = ui.pick_fill_tool()
                    if not filling:
                        warning = warning or "I could not find Paint's fill tool, so it is outlines only."
                        ui = None
                        continue
                if ui is not None and not ui.pick_color(item.get("c") or item.get("k")):
                    warning = warning or "I could not pick some colours in Paint."
                last = None                      # the ribbon click moved the mouse
            if "f" in item and ui is not None:
                x, y = screen(item["f"])
                go(x, y)
                input_control.click("left")
                time.sleep(0.15)
            continue
        points = [screen(p) for p in item]
        go(*points[0])
        input_control.button("left", True)
        try:
            for (x0, y0), (x1, y1) in zip(points, points[1:]):
                steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / 4))
                for i in range(1, steps + 1):
                    go(x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps)
        finally:
            input_control.button("left", False)
        time.sleep(0.03)
    return warning
