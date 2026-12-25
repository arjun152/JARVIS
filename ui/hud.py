"""Clean terminal dashboard: conversation on the left, status on the right.

No Textual import here: `compose()` turns a `HudState` into a character grid and
`to_runs()` turns that grid into coloured text runs.
"""
import collections
import math
import random
import textwrap
import time

# --------------------------------------------------------------------------- colours
BG = "#0d1117"
LINE = "#262e39"
LINE2 = "#3a4553"
TXT = "#c9d1d9"
TXT2 = "#8b949e"
TXT3 = "#59636e"
WHITE = "#f0f6fc"
LAND = "#d3e6f2"
ORANGE = "#e3a857"
RED = "#f47067"
GREEN = "#6fcf97"
CYAN = "#6cb6ff"
STATE_COLOR = {"idle": "#6cb6ff", "listening": "#6fcf97", "thinking": "#e3a857", "speaking": "#b39dfa"}
STATE_LABEL = {"idle": "Ready", "listening": "Listening", "thinking": "Working", "speaking": "Speaking"}


SAFE = False        # True = draw only characters every console font has (no braille)
_SAFE_MAP = {"◢": ">", "◂": "<", "▸": ">", "✔": "+", "✖": "x", "◉": "●", "┈": "·", "⠿": "•", "⠂": "·",
             "┆": "|", "▪": "•", "▌": "|", "▕": "|", "…": "~", "▎": "|", "⚠": "!", "◆": "*", "·": "-", "─": "-", "━": "=", "│": "|",
             "╭": "+", "╮": "+", "╰": "+", "╯": "+"}


def set_safe(flag):
    global SAFE
    SAFE = bool(flag)


def _rgb(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


_mix_cache = {}


def mix(a, b, t):
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    key = (a, b, round(t * 24))
    hit = _mix_cache.get(key)
    if hit:
        return hit
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    t = key[2] / 24
    out = "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))
    _mix_cache[key] = out
    return out


def fade(color, f):
    return mix(BG, color, f)


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def ease(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def fit(s, w):
    s = str(s)
    return s if len(s) <= w else (s[: max(0, w - 1)] + "…" if w > 0 else "")


# --------------------------------------------------------------------------- grid + braille layer
class Grid:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.ch = [[" "] * w for _ in range(h)]
        self.fg = [[None] * w for _ in range(h)]

    def put(self, x, y, c, color=None):
        if 0 <= y < self.h and 0 <= x < self.w:
            self.ch[y][x] = c
            self.fg[y][x] = color

    def text(self, x, y, s, color, clip=None, skip_space=False):
        if y < 0 or y >= self.h:
            return
        end = self.w if clip is None else min(clip, self.w)
        for i, c in enumerate(s):
            xx = x + i
            if xx >= end:
                break
            if xx >= 0 and not (skip_space and c == " "):
                self.ch[y][xx] = c
                self.fg[y][xx] = color

    def hline(self, x, y, n, c="─", color=LINE):
        for i in range(n):
            self.put(x + i, y, c, color)

    def vline(self, x, y, n, c="│", color=LINE):
        for i in range(n):
            self.put(x, y + i, c, color)

    def clear(self, x, y, w, h):
        for yy in range(max(0, y), min(self.h, y + h)):
            for xx in range(max(0, x), min(self.w, x + w)):
                self.ch[yy][xx] = " "
                self.fg[yy][xx] = None


# --------------------------------------------------------------------------- state
class HudState:
    """Everything the HUD shows. The Textual app feeds it events and calls tick() every frame."""

    def __init__(self):
        now = time.monotonic()
        self.t0 = self.boot_t0 = now
        self.state, self.state_since = "idle", now
        self.accent = STATE_COLOR["idle"]
        self.level, self.spectrum = 0.0, []
        self.level_s = 0.0
        self.rot = 0.0
        self.pulses = []                         # (start, colour) expanding rings
        self.transitions = collections.deque([(now, "idle")], maxlen=400)
        self.cpu = self.ram = 0.0
        self.cores = []
        self.cpu_hist = collections.deque([0.0] * 160, maxlen=160)
        self.ram_hist = collections.deque([0.0] * 160, maxlen=160)
        self.down_hist = collections.deque([0.0] * 160, maxlen=160)
        self.up_hist = collections.deque([0.0] * 160, maxlen=160)
        self.mic_hist = collections.deque([0.0] * 240, maxlen=240)
        self.bands_hist = collections.deque([[0.0] * 6 for _ in range(120)], maxlen=120)
        self.down_rate = self.up_rate = 0.0
        self._net_last = None
        self._sample_at = 0.0
        self._hist_at = 0.0
        self.lines = []                          # transcript: dict(t, who, text, color)
        self.partial = None
        self.feed = collections.deque(maxlen=60)  # tasks: (time, label, status)
        self.scroll = 0
        self.session = False
        self.session_started = 0.0
        self.wake_on = False
        self.stt_engine = "?"
        self.llm_model = ""
        self.ai_label = ""                       # e.g. "Groq 2", shown in the header and the AI panel
        self.ai_model = ""
        self.mic_name = "default"
        self.conversation = True
        self.idle_timeout = 0
        self.end_silence = 1.8
        self.stt_latency = None
        self.reply_latency = None
        self._t_stop = self._t_heard = None
        self.peak = 0.0
        self.peak_at = 0.0
        _r = random.Random(7)
        self.streams = [_r.getrandbits(32) for _ in range(60)]
        self.volume = self.brightness = None
        self.boot_done = False
        self.net_active = 0.0

    # ----- data in
    def set_state(self, state):
        if state != self.state:
            now = time.monotonic()
            self.state, self.state_since = state, now
            self.transitions.append((now, state))
            self.pulses.append((now, STATE_COLOR.get(state, CYAN)))
            self.pulses = self.pulses[-4:]

    def say(self, who, text, color):
        self.lines.append({"t": time.strftime("%H:%M:%S"), "who": who, "text": str(text), "color": color})
        if len(self.lines) > 400:
            del self.lines[:100]
        self.scroll = 0

    def task(self, label, status):
        self.feed.appendleft((time.strftime("%H:%M:%S"), str(label), status))

    def apply_event(self, kind, payload):
        now = time.monotonic()
        if kind == "heard":
            self._t_heard = now
            if self._t_stop:
                self.stt_latency = now - self._t_stop
            self.say("YOU", payload, WHITE)
            self.task("VOICE INPUT  " + fit(payload, 40), "ok")
        elif kind == "voice" and payload == "idle":
            self._t_stop = now
        elif kind in ("step", "note"):
            self.task(payload, "run")
        elif kind == "ok":
            self.task(payload, "ok")
        elif kind in ("failed", "error"):
            if kind == "error":                  # keep the plain first sentence, drop codes
                short = str(payload).split(": ")[0].split(". ")[0]
                self.say("ERR", "That didn't work." if "HTTP" in short else short.rstrip(".") + ".", RED)
            self.task("That step didn't work", "fail")
        elif kind == "reply":
            self.say("JARVIS", payload, "#c9b8ff")
            self._reply_done()
        elif kind == "reply_start":
            self.partial = ""
            self._reply_done(start=True)
        elif kind == "reply_word":
            self.partial = (self.partial or "") + str(payload)
        elif kind == "reply_end":
            if self.partial:
                self.say("JARVIS", self.partial.strip(), "#c9b8ff")
            self.partial = None
        elif kind == "confirm":
            self.say("ASK", f"{payload.question}  (type y or n)", ORANGE)
        elif kind == "session":
            self.session = bool(payload)
            if payload:
                self.session_started = now
                self.say("SYS", "Conversation open. Say 'stand by' or tap Right Ctrl to end.", TXT2)
            else:
                self.say("SYS", "Standing by. Say your wake phrase or tap Right Ctrl.", TXT2)
        elif kind == "wake":
            self.pulses.append((now, WHITE))

    def _reply_done(self, start=False):
        if self._t_heard and self.reply_latency is None or start:
            if self._t_heard:
                self.reply_latency = time.monotonic() - self._t_heard
        self.reply_latency = self.reply_latency

    # ----- per frame
    def tick(self, state, level, spectrum):
        now = time.monotonic()
        dt = min(0.2, now - getattr(self, "_last", now))
        self._last = now
        self.set_state(state)
        self.level, self.spectrum = level, list(spectrum or [])
        self.level_s += (level - self.level_s) * (0.5 if level > self.level_s else 0.2)
        speed = {"idle": 0.10, "listening": 0.14, "thinking": 0.32, "speaking": 0.18}.get(state, 0.16)
        self.rot += dt * speed
        target = STATE_COLOR.get(state, CYAN)
        self.accent = mix(self.accent, target, 0.18)
        if self.level_s > self.peak or now - self.peak_at > 1.2:
            self.peak, self.peak_at = max(self.level_s, self.peak * 0.97), now
        if now - self._hist_at > 0.08:
            self._hist_at = now
            self.mic_hist.append(self.level_s)
            sp = self.spectrum or []
            if sp:
                n = len(sp) // 6
                self.bands_hist.append([sum(sp[i * n:(i + 1) * n]) / max(1, n) for i in range(6)])
            else:
                self.bands_hist.append([0.0] * 6)
        if now - self._sample_at > 0.5:
            self._sample_at = now
            self._sample_system()
        self.pulses = [p for p in self.pulses if now - p[0] < 1.6]

    def _sample_system(self):
        try:
            import psutil
            self.cores = psutil.cpu_percent(percpu=True)
            self.cpu = sum(self.cores) / max(1, len(self.cores))
            self.ram = psutil.virtual_memory().percent
            net = psutil.net_io_counters()
            now = time.monotonic()
            if self._net_last:
                dt = max(0.05, now - self._net_last[0])
                self.down_rate = max(0.0, (net.bytes_recv - self._net_last[1]) / dt)
                self.up_rate = max(0.0, (net.bytes_sent - self._net_last[2]) / dt)
            self._net_last = (now, net.bytes_recv, net.bytes_sent)
        except Exception:
            self.cores = self.cores or []
            t = time.monotonic()
            self.cpu = 30 + 20 * math.sin(t / 3)                      # no psutil: gentle demo signal
            self.ram = 52 + 3 * math.sin(t / 11)
            self.down_rate = 40000 * (1 + math.sin(t))
            self.up_rate = 9000 * (1 + math.sin(t / 2))
        self.cpu_hist.append(self.cpu)
        self.ram_hist.append(self.ram)
        self.down_hist.append(math.log10(1 + self.down_rate))
        self.up_hist.append(math.log10(1 + self.up_rate))
        self.net_active = clamp(math.log10(1 + self.down_rate + self.up_rate) / 6)


def panel(g, r, title):
    """Rounded frame with a title. Returns the padded inner rect, or None if too small."""
    x, y, w, h = r
    if w < 12 or h < 3:
        return None
    g.hline(x + 1, y, w - 2, "─", LINE)
    g.hline(x + 1, y + h - 1, w - 2, "─", LINE)
    g.vline(x, y + 1, h - 2, "│", LINE)
    g.vline(x + w - 1, y + 1, h - 2, "│", LINE)
    for cx, cy, ch in ((x, y, "╭"), (x + w - 1, y, "╮"), (x, y + h - 1, "╰"), (x + w - 1, y + h - 1, "╯")):
        g.put(cx, cy, ch, LINE)
    g.text(x + 2, y, f" {title} ", TXT2, x + w - 1)
    return (x + 3, y + 1, w - 6, h - 2)


def meter(g, x, y, w, label, value, color):
    g.text(x, y, label, TXT2, x + w)
    bar = max(4, w - 17)
    full = 0 if value is None else int(round(clamp(value / 100) * bar))
    for i in range(bar):
        g.put(x + 11 + i, y, "━" if i < full else "─", color if i < full else LINE2)
    shown = "  n/a" if value is None else f"{value:4.0f}%"
    g.text(x + w - 5, y, shown, TXT, x + w)


def _dots(st):
    return "." * (int(time.monotonic() * 3) % 4)


def draw_header(g, W, st):
    g.text(2, 0, "◆", st.accent)
    g.text(4, 0, "JARVIS", WHITE)
    label = STATE_LABEL.get(st.state, st.state.title()).upper()
    g.text(12, 0, f"● {label}", st.accent)
    clock = time.strftime("%a %d %b  %H:%M")
    g.text(W - len(clock) - 2, 0, clock, TXT2)
    if st.ai_label and W >= 70:
        chip = f"{st.ai_label}" + (f" · {st.ai_model}" if st.ai_model and W >= 90 else "")
        g.text(max(26, W - len(clock) - len(chip) - 7), 0, chip, TXT)
    g.hline(0, 1, W, "─", LINE)


def draw_footer(g, y, W):
    x = 2
    for key, what in (("Right Ctrl", "talk"), ("Esc", "stop"), ("PgUp/PgDn", "scroll"),
                      ("/help", "commands"), ("F3", "dock"), ("Ctrl+Q", "quit")):
        if x + len(key) + len(what) + 1 >= W:
            break
        g.text(x, y, key, WHITE)
        g.text(x + len(key) + 1, y, what, TXT3)
        x += len(key) + len(what) + 5


def draw_statusbar(g, y, W, st):
    """One compact line for narrow (docked) windows, where the side panels do not fit."""
    parts = [(f"● {STATE_LABEL.get(st.state, st.state).title()}", st.accent)]
    if st.ai_label:
        parts.append((st.ai_label, TXT))
    if st.reply_latency:
        parts.append((f"reply {st.reply_latency:.1f}s", TXT2))
    parts.append((f"CPU {st.cpu:.0f}%  MEM {st.ram:.0f}%", TXT3))
    x = 2
    for text, color in parts:
        if x + len(text) >= W - 1:
            break
        g.text(x, y, text, color)
        x += len(text) + 3


_NAMES = {"YOU": ("You", WHITE, CYAN), "JARVIS": ("Jarvis", "#c9b8ff", "#b39dfa"),
          "ASK": ("Confirm", ORANGE, ORANGE), "ERR": ("⚠ Problem", RED, RED)}


def _wrapped(st, width):
    """Rows of (x, text, colour) pieces: a name line with a right-aligned time, the message beside a
    coloured rail, and a blank line between messages."""
    entries = [(ln["who"], ln["text"], ln["t"][:5]) for ln in st.lines]
    if st.partial is not None:
        entries.append(("JARVIS", st.partial + "▌" if st.partial else "", ""))
    elif st.state == "thinking":
        waited = time.monotonic() - st.state_since
        entries.append(("JARVIS", f"Thinking{_dots(st):<3}  {waited:.1f}s", ""))
    rows = []
    wrap_at = max(8, min(width - 4, 96))
    for who, text, stamp in entries:
        body = []
        for para in str(text).split("\n"):
            body += textwrap.wrap(para, wrap_at) or [""]
        if who == "SYS":
            rows.append([(0, "·  " + body[0], TXT3)])
            rows += [[(3, part, TXT3)] for part in body[1:]]
            rows.append([])
            continue
        name, name_color, rail = _NAMES.get(who, (who, TXT2, LINE2))
        head = [(0, "▎", rail), (2, name, name_color)]
        if stamp:
            head.append((width - len(stamp), stamp, TXT3))
        rows.append(head)
        for part in body:
            rows.append([(0, "▎", rail), (2, part, TXT)])
        rows.append([])
    return rows[:-1] if rows else rows


def draw_transcript(g, r, st):
    x, y, w, h = r[0] + 2, r[1], r[2] - 3, r[3]
    if w < 12 or h < 3:
        return
    g.text(x, y, "CONVERSATION", TXT3)
    g.hline(x + 13, y, max(0, w - 13), "─", LINE)
    y, h = y + 2, h - 2
    rows = _wrapped(st, w)
    st.scroll = min(st.scroll, max(0, len(rows) - h))
    end = len(rows) - st.scroll
    for i, pieces in enumerate(rows[max(0, end - h):end]):
        for dx, text, color in pieces:
            g.text(x + dx, y + i, text, color, x + w)
    if st.scroll:
        tag = f" ↓ {st.scroll} more "
        g.text(x + w - len(tag), y + h - 1, tag, ORANGE)
    if not rows:
        g.text(x, y, "Type a request below, or tap Right Ctrl and speak.", TXT2, x + w)
        g.text(x, y + 2, 'Try: "open YouTube", "what\'s on my screen", "switch to Gemini"', TXT3, x + w)


def draw_status(g, r, st):
    inner = panel(g, r, "Voice")
    if not inner:
        return
    x, y, w, h = inner
    blocks = " ▁▂▃▄▅▆▇█"
    hist = list(st.mic_hist)[-w:]
    for i, v in enumerate(hist):
        g.put(x + w - len(hist) + i, y, blocks[int(clamp(v * 1.5) * 8)] if v > 0.02 else "▁", st.accent if v > 0.02 else LINE2)
    rows = [("Wake word", "On" if st.wake_on else "Off"), ("Session", "Open" if st.session else "Closed"),
            ("Speech", st.stt_engine.title())]
    for i, (k, v) in enumerate(rows[:h - 1]):
        kv(g, x, y + 1 + i, w, k, v, kw=11)


def draw_ai(g, r, st):
    inner = panel(g, r, "Assistant")
    if not inner:
        return
    x, y, w, h = inner
    heard = f"{st.stt_latency:.1f}s" if st.stt_latency else "-"
    replied = f"{st.reply_latency:.1f}s" if st.reply_latency else "-"
    rows = [("Provider", st.ai_label or "-"), ("Model", st.ai_model or "-"),
            ("Heard in", heard), ("Reply in", replied)]
    for i, (k, v) in enumerate(rows[:h]):
        kv(g, x, y + i, w, k, v, kw=11)


def draw_system(g, r, st):
    inner = panel(g, r, "System")
    if not inner:
        return
    x, y, w, h = inner
    for i, (label, value) in enumerate((("CPU", st.cpu), ("Memory", st.ram), ("Volume", st.volume),
                                        ("Brightness", st.brightness))[:h]):
        meter(g, x, y + i, w, label, value, CYAN)


def draw_tasks(g, r, st):
    inner = panel(g, r, "Activity")
    if not inner:
        return
    x, y, w, h = inner
    marks = {"ok": ("✔", GREEN), "run": ("●", ORANGE), "fail": ("✖", RED)}
    for i, (_, label, status) in enumerate(list(st.feed)[:h]):
        mark, color = marks.get(status, ("·", TXT2))
        g.put(x, y + i, mark, color)
        g.text(x + 2, y + i, fit(" ".join(label.split()), w - 2), TXT2, x + w)
    if not st.feed:
        g.text(x, y, "Nothing yet", TXT3, x + w)


def kv(g, x, y, w, key, value, vcolor=TXT, kw=10):
    g.text(x, y, key, TXT2, x + w)
    g.text(x + kw, y, fit(value, w - kw), vcolor, x + w)


def compose(st, W, H, now=None):
    g = Grid(W, H)
    draw_header(g, W, st)
    top, height = 2, H - 3
    side = 40 if W >= 96 else 0
    if not side and H >= 12:                      # docked/narrow: one status line instead of side panels
        draw_statusbar(g, H - 2, W, st)
        height -= 2
    draw_transcript(g, (1, top, W - side - 2, height), st)
    if side:
        x, y, bottom = W - side, top, top + height
        for fn, rows in ((draw_status, 6), (draw_ai, 6), (draw_system, 6)):
            if y + rows <= bottom:
                fn(g, (x, y, side - 1, rows), st)
                y += rows
        draw_tasks(g, (x, y, side - 1, bottom - y), st)
    draw_footer(g, H - 1, W)
    return g


# --------------------------------------------------------------------------- output
def to_runs(g):
    """Yield, per row, a list of (text, colour) runs with identical colour merged."""
    rows = []
    for y in range(g.h):
        runs, cur, buf = [], object(), []
        for x in range(g.w):
            c = g.fg[y][x] or BG
            if c != cur:
                if buf:
                    runs.append(("".join(buf), cur))
                cur, buf = c, []
            ch = g.ch[y][x]
            buf.append(_SAFE_MAP.get(ch, ch) if SAFE else ch)
        if buf:
            runs.append(("".join(buf), cur))
        rows.append(runs)
    return rows
