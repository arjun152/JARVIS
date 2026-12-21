"""Battery status and locking the screen. Both work with no internet."""
import ctypes
import os
import re

from skills.base import Tool, ToolResult, register_phrase, register_skill


def battery_text() -> str:
    try:
        import psutil
        battery = psutil.sensors_battery()
    except Exception:
        battery = None
    if battery is None:
        return "This computer has no battery I can read; it is probably a desktop."
    pct = round(battery.percent)
    if battery.power_plugged:
        return f"Battery is at {pct} percent and charging." if pct < 100 else "Battery is full and plugged in."
    left = battery.secsleft
    if isinstance(left, (int, float)) and left > 0:
        hours, minutes = divmod(int(left) // 60, 60)
        eta = f" About {hours} hours {minutes} minutes left." if hours else f" About {minutes} minutes left."
    else:
        eta = ""
    return f"Battery is at {pct} percent, not charging.{eta}"


@register_skill
def setup(ctx):
    def t_battery() -> ToolResult:
        return ToolResult(True, battery_text())

    def t_lock() -> ToolResult:
        if os.name != "nt":
            return ToolResult(False, "Locking the screen needs Windows.")
        if not ctypes.windll.user32.LockWorkStation():
            return ToolResult(False, "Windows did not lock the screen.")
        return ToolResult(True, "Locked.")

    return [
        Tool("battery", "Tell the battery level and whether it is charging", "safe", [], t_battery, log=False, say_errors=True),
        Tool("lock", "Lock the computer screen", "safe", [], t_lock, say_errors=True),
    ]


@register_phrase
def phrases(low: str, said: str):
    if re.fullmatch(r"(?:what(?:'s| is) (?:my |the )?)?battery(?: level| status| percentage| left)?|how much battery(?: do i have)?(?: left)?|"
                    r"(?:check|show|tell me) (?:my |the )?battery(?: level| status)?|is (?:my |the )?(?:laptop|pc|computer) charging", low):
        return ("battery", {})
    if re.fullmatch(r"lock(?: the| my)?(?: screen| computer| pc| laptop| workstation)?|lock it", low):
        return ("lock", {})
    return None
