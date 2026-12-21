"""Custom-drawn 60fps widgets: the animated orb, round/pill buttons, and a toggle switch."""
import math
import tkinter as tk

from ui import orbmath, theme
from ui.theme import lerp_color


class Orb(tk.Canvas):
    """High-visibility 60fps radial audio core with wide spectrum bars and pulsing rings."""

    GLOW_RINGS = 8

    def __init__(self, parent, bg: str = theme.BG, height: int = 300):
        super().__init__(parent, bg=bg, height=height, highlightthickness=0, bd=0)
        self.bg = bg
        self._color = theme.ACCENT
        self._glow = [self.create_oval(0, 0, 0, 0, outline="", fill=bg) for _ in range(self.GLOW_RINGS)]
        self._bars = [self.create_line(0, 0, 0, 0, width=2.4, capstyle="round", fill=bg) for _ in range(orbmath.BARS)]
        self._core = [self.create_oval(0, 0, 0, 0, outline=theme.BORDER, fill=bg, width=1.4) for _ in range(5)]
        self._arcs = [self.create_arc(0, 0, 0, 0, style="arc", width=2.0, outline=bg, start=0, extent=54) for _ in range(4)]
        self._ripples = [self.create_oval(0, 0, 0, 0, outline=bg, fill="", width=1.8) for _ in range(3)]
        self._spectrum = [0.0] * orbmath.BARS
        self._last_label_text = ""
        self._state_label = self.create_text(0, 0, text="READY", fill=theme.MUTED, font=(theme.MONO_FONT, 8, "bold"))

    def draw(self, state: str, t: float, level: float, spectrum=None) -> None:
        w, h = max(self.winfo_width(), 2), max(self.winfo_height(), 2)
        cx, cy = w * 0.5, h * 0.5
        r = max(44.0, min(h * 0.24, w * 0.21))

        active_spectrum = None
        if state in ("listening", "speaking") and spectrum:
            incoming = list(spectrum)[:orbmath.BARS]
            if len(incoming) < orbmath.BARS:
                incoming.extend([0.0] * (orbmath.BARS - len(incoming)))
            self._spectrum = [
                (a * 0.25 + b * 0.75) if b > a else (a * 0.62 + b * 0.38)
                for a, b in zip(self._spectrum, incoming)
            ]
            if max(self._spectrum) > 0.01:
                active_spectrum = self._spectrum
        else:
            self._spectrum = [a * 0.65 for a in self._spectrum]

        frame = orbmath.orb_frame(state, t, level, active_spectrum)
        target_color = orbmath.STATE_COLORS.get(state, theme.ACCENT)
        if self._color != target_color:
            self._color = lerp_color(self._color, target_color, 0.24)

        color = self._color
        rr = r * frame["scale"]

        for k, item in enumerate(self._glow):
            radius = rr * (1.02 + 0.095 * k)
            self.coords(item, cx - radius, cy - radius, cx + radius, cy + radius)
            alpha = frame["glow"] * (1.0 - k / self.GLOW_RINGS) * 0.30
            self.itemconfigure(item, fill=lerp_color(self.bg, color, alpha))

        for k, item in enumerate(self._core):
            pulse_offset = 0.03 * math.sin(t * 6.0 - k * 0.7) if state in ("listening", "speaking") else 0.0
            radius = rr * (0.94 - k * 0.145 + pulse_offset)
            self.coords(item, cx - radius, cy - radius, cx + radius, cy + radius)
            core_outline = lerp_color(theme.BORDER, color, 0.32 + k * 0.14 + level * 0.25)
            core_fill = lerp_color(self.bg, theme.SURFACE2, 0.42 + k * 0.11)
            self.itemconfigure(item, outline=core_outline, fill=core_fill)

        inner = rr * 1.15
        step = (2.0 * math.pi) / orbmath.BARS
        for i, item in enumerate(self._bars):
            val = frame["bars"][i]
            angle = step * i - math.pi * 0.5
            # Much longer radial travel so bar movement stands out clearly
            length = 10.0 + r * 1.15 * val
            ca, sa = math.cos(angle), math.sin(angle)
            self.coords(item, cx + ca * inner, cy + sa * inner, cx + ca * (inner + length), cy + sa * (inner + length))
            self.itemconfigure(
                item,
                fill=lerp_color(theme.BORDER, color, 0.35 + 0.65 * val),
                width=1.8 + val * 2.2,
            )

        arc_r = rr * 1.58
        arc_outline = color if frame["arc_visible"] else lerp_color(self.bg, theme.BORDER, 0.65)
        for k, item in enumerate(self._arcs):
            self.coords(item, cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r)
            self.itemconfigure(item, start=frame["arc_angle"] + 90.0 * k, extent=54 + 8 * k, outline=arc_outline)

        ripples = frame["ripples"]
        for k, item in enumerate(self._ripples):
            if k < len(ripples):
                p = ripples[k]
                radius = rr * (1.14 + 0.72 * p)
                self.coords(item, cx - radius, cy - radius, cx + radius, cy + radius)
                self.itemconfigure(item, outline=lerp_color(self.bg, color, 0.72 * (1.0 - p)), state="normal")
            else:
                self.itemconfigure(item, state="hidden")

        self.coords(self._state_label, cx, cy + rr * 1.95)
        label_text = state.upper()
        if label_text != self._last_label_text:
            self._last_label_text = label_text
            self.itemconfigure(self._state_label, text=label_text)


def _round_rect(canvas, x1, y1, x2, y2, r, **kw):
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class RoundButton(tk.Canvas):
    """A circle or pill button that eases at 60fps between normal, hover, and live audio ring states."""

    def __init__(
        self,
        parent,
        size: int = 44,
        icon: str = "",
        text: str = "",
        kind: str = "circle",
        width: int | None = None,
        base: str = theme.ACCENT,
        hover: str | None = None,
        fg: str = theme.ON_ACCENT,
        bg: str = theme.BG,
        command=None,
        font_size: int = 10,
    ):
        w = width if (kind == "pill" and width) else size
        super().__init__(parent, width=w, height=size, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.size, self.w, self.icon, self.text, self.kind = size, w, icon, text, kind
        self.base, self.hover_color = base, hover or lerp_color(base, "#ffffff", 0.25)
        self.fg, self.bgc, self.command, self.font_size = fg, bg, command, font_size
        self.enabled, self._t, self._target, self._job, self.level, self.ring = True, 0.0, 0.0, None, 0.0, None
        self.bind("<Enter>", lambda _e: self._hover(1.0))
        self.bind("<Leave>", lambda _e: self._hover(0.0))
        self.bind("<ButtonRelease-1>", self._click)
        self.render()

    def _hover(self, target: float) -> None:
        self._target = target if self.enabled else 0.0
        if self._job is None:
            self._step()

    def _step(self) -> None:
        self._job = None
        self._t += (self._target - self._t) * 0.35
        if abs(self._target - self._t) < 0.015:
            self._t = self._target
        else:
            self._job = self.after(16, self._step)
        self.render()

    def _click(self, event) -> None:
        if self.enabled and self.command and 0 <= event.x <= self.w and 0 <= event.y <= self.size:
            self.command()

    def configure_button(self, **kw) -> None:
        changed = False
        for key in ("icon", "text", "base", "fg", "hover_color"):
            if key in kw and getattr(self, key) != kw[key]:
                setattr(self, key, kw[key])
                changed = True
        if "enabled" in kw and self.enabled != kw["enabled"]:
            self.enabled = kw["enabled"]
            self.configure(cursor="hand2" if self.enabled else "arrow")
            changed = True
        if changed:
            self.render()

    def set_level(self, level: float, ring: str | None) -> None:
        if abs(self.level - level) < 0.006 and self.ring == ring:
            return
        self.level, self.ring = level, ring
        self.render()

    def render(self) -> None:
        self.delete("all")
        s, w = self.size, self.w
        fill = lerp_color(self.base, self.hover_color, self._t)
        if not self.enabled:
            fill = lerp_color(self.bgc, self.base, 0.25)
        if self.ring and self.kind == "circle":
            halo_r = s / 2 - 1.5
            self.create_oval(
                s / 2 - halo_r, s / 2 - halo_r, s / 2 + halo_r, s / 2 + halo_r,
                outline=lerp_color(self.bgc, self.ring, 0.45 + 0.55 * self.level), width=2.0
            )
            ring_r = s / 2 - 8 + 7.0 * self.level
            self.create_oval(
                s / 2 - ring_r, s / 2 - ring_r, s / 2 + ring_r, s / 2 + ring_r,
                outline=self.ring, width=2.4
            )
            pad = 9
        else:
            pad = 0
        if self.kind == "circle":
            self.create_oval(pad, pad, w - pad, s - pad, fill=fill, outline="")
        else:
            _round_rect(self, 1, 1, w - 1, s - 1, s / 2 - 1, fill=fill, outline="")
        cx, cy, u = w / 2, s / 2, s
        fg = self.fg if self.enabled else lerp_color(self.bgc, self.fg, 0.5)
        if self.icon == "send":
            self.create_polygon(
                cx - 0.17 * u, cy - 0.17 * u, cx + 0.22 * u, cy, cx - 0.17 * u, cy + 0.17 * u,
                cx - 0.08 * u, cy, fill=fg, outline=""
            )
        elif self.icon == "stop":
            self.create_rectangle(cx - 0.14 * u, cy - 0.14 * u, cx + 0.14 * u, cy + 0.14 * u, fill=fg, outline="")
        elif self.icon == "mic":
            self.create_rectangle(cx - 0.08 * u, cy - 0.2 * u, cx + 0.08 * u, cy + 0.02 * u, fill=fg, outline="")
            self.create_oval(cx - 0.08 * u, cy - 0.27 * u, cx + 0.08 * u, cy - 0.11 * u, fill=fg, outline="")
            self.create_oval(cx - 0.08 * u, cy - 0.06 * u, cx + 0.08 * u, cy + 0.10 * u, fill=fg, outline="")
            self.create_arc(
                cx - 0.17 * u, cy - 0.15 * u, cx + 0.17 * u, cy + 0.19 * u,
                start=200, extent=140, style="arc", outline=fg, width=2
            )
            self.create_line(cx, cy + 0.19 * u, cx, cy + 0.27 * u, fill=fg, width=2)
            self.create_line(cx - 0.07 * u, cy + 0.27 * u, cx + 0.07 * u, cy + 0.27 * u, fill=fg, width=2)
        elif self.icon == "gear":
            self.create_text(cx, cy, text="\u2699", fill=fg, font=(theme.UI_FONT, int(s * 0.42)))
        if self.text:
            self.create_text(cx, cy, text=self.text, fill=fg, font=(theme.UI_FONT, self.font_size))


class Toggle(tk.Canvas):
    """An on/off switch with a smooth 60fps sliding knob."""

    def __init__(self, parent, value: bool = False, command=None, bg: str = theme.SURFACE):
        super().__init__(parent, width=46, height=26, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.bgc, self.value, self.command, self._pos = bg, bool(value), command, 1.0 if value else 0.0
        self.bind("<Button-1>", lambda _e: self.set(not self.value, notify=True))
        self.render()

    def set(self, value: bool, notify: bool = False) -> None:
        self.value = bool(value)
        self._slide()
        if notify and self.command:
            self.command(self.value)

    def _slide(self) -> None:
        target = 1.0 if self.value else 0.0
        self._pos += (target - self._pos) * 0.40
        if abs(target - self._pos) < 0.02:
            self._pos = target
        else:
            self.after(16, self._slide)
        self.render()

    def render(self) -> None:
        self.delete("all")
        _round_rect(self, 1, 1, 45, 25, 12, fill=lerp_color(theme.BORDER, theme.ACCENT, self._pos), outline="")
        x = 13 + 20 * self._pos
        self.create_oval(x - 9, 4, x + 9, 22, fill="#ffffff", outline="")