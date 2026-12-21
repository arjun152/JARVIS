"""Deterministic 60fps visual-state maths for the JARVIS audio core."""
import math
from ui import theme

BARS = 48
STATES = ("idle", "listening", "thinking", "speaking", "error")
STATE_COLORS = {
    "idle": theme.ACCENT,
    "listening": theme.GREEN,
    "thinking": theme.VIOLET,
    "speaking": theme.ACCENT,
    "error": theme.RED,
}


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def orb_frame(state: str, t: float, level: float = 0.0, spectrum=None) -> dict:
    level = clamp(level)
    breathe = 0.5 + 0.5 * math.sin(t * 2.1)

    # Noticeable alive motion even in idle so the core never looks frozen
    bars = [
        0.08 + 0.14 * (0.5 + 0.5 * math.sin(t * 2.4 + i * (2.0 * math.pi / BARS) * 4.0))
        for i in range(BARS)
    ]
    scale = 1.0 + 0.042 * breathe
    glow = 0.38 + 0.22 * breathe
    arc_visible = False
    ripples = []

    if state in ("listening", "speaking"):
        has_live_spectrum = bool(spectrum) and max(spectrum) > 0.01
        # Boost effective level so even quiet speech produces strong visual movement
        boosted = clamp((level ** 0.45) * 1.35) if level > 0.005 else (0.35 if state == "speaking" else 0.12)

        if has_live_spectrum:
            src = list(spectrum)
            n = len(src)
            bars = []
            for i in range(BARS):
                idx = int(i * n / BARS)
                raw = src[idx] if idx < n else 0.0
                wave = 0.80 + 0.25 * math.sin(t * 7.5 + i * 0.35)
                bars.append(clamp(0.10 + (raw ** 0.55) * 1.15 * wave))
        else:
            for i in range(BARS):
                theta = (2.0 * math.pi * i) / BARS
                w1 = abs(math.sin(t * 7.2 + theta * 3.0))
                w2 = abs(math.cos(t * 4.6 - theta * 5.0))
                w3 = 0.5 + 0.5 * math.sin(t * 11.0 + i * 0.7)
                envelope = 0.22 + 0.42 * w1 + 0.22 * w2 + 0.14 * w3
                bars[i] = clamp(0.10 + boosted * envelope * 1.15)

        scale = 1.0 + 0.11 * boosted + 0.03 * math.sin(t * 8.0)
        glow = 0.48 + 0.52 * boosted
        if state == "speaking":
            ripples = [((t * 0.62 + k / 3.0) % 1.0) for k in range(3)]
        else:
            ripples = [((t * 0.48 + k / 2.0) % 1.0) for k in range(2)]

    elif state == "thinking":
        scale = 1.0 + 0.055 * math.sin(t * 4.5)
        glow = 0.48 + 0.24 * math.sin(t * 4.5)
        arc_visible = True
        bars = [
            0.12 + 0.28 * (0.5 + 0.5 * math.sin(t * 5.2 - i * (2.0 * math.pi / BARS) * 3.0))
            for i in range(BARS)
        ]

    elif state == "error":
        pulse = 0.5 + 0.5 * math.sin(t * 9.0)
        scale = 1.0 + 0.05 * pulse
        glow = 0.65 + 0.30 * pulse
        bars = [0.18 + 0.25 * pulse] * BARS

    return {
        "scale": scale,
        "glow": clamp(glow),
        "bars": bars,
        "arc_visible": arc_visible,
        "arc_angle": (t * 180.0) % 360.0,
        "ripples": ripples,
    }