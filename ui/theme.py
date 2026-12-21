"""Stage 7 visual system: monochrome command centre with restrained cyan."""
BG = "#050607"
SURFACE = "#0a0d10"
SURFACE2 = "#10161b"
BORDER = "#263139"
TEXT = "#edf3f5"
MUTED = "#829099"
ACCENT = "#8deaff"
ACCENT_DARK = "#10242b"
VIOLET = "#aab8c0"
GREEN = "#b8e7d4"
RED = "#ff7474"
AMBER = "#e7c98a"
ON_ACCENT = "#061014"
UI_FONT = "Segoe UI"
MONO_FONT = "Consolas"

def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)

def lerp_color(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    ra, ga, ba = _rgb(a); rb, gb, bb = _rgb(b)
    return "#{:02x}{:02x}{:02x}".format(round(ra+(rb-ra)*t), round(ga+(gb-ga)*t), round(ba+(bb-ba)*t))
