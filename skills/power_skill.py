"""Battery status and locking the screen. Both work with no internet."""
import ctypes
import os
import re
import subprocess
import threading

from core import lifecycle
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


SHUTDOWN_DELAY = 10.0              # time to say "cancel shutdown"
_pending: threading.Timer | None = None


def _power_off() -> None:
    # no /f: a program with unsaved work can still hold Windows back and ask you to save
    subprocess.run(["shutdown", "/s", "/t", "0"], check=False)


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

    def t_shutdown() -> ToolResult:
        global _pending
        if os.name != "nt":
            return ToolResult(False, "Shutting down needs Windows.")
        if _pending is not None:
            _pending.cancel()
        _pending = threading.Timer(SHUTDOWN_DELAY, _power_off)
        _pending.daemon = True
        _pending.start()
        return ToolResult(True, "Shutting down in 10 seconds.")

    def t_cancel() -> ToolResult:
        global _pending
        if _pending is None or not _pending.is_alive():
            return ToolResult(False, "No shutdown is waiting.")
        _pending.cancel()
        _pending = None
        return ToolResult(True, "Shutdown cancelled.")

    def t_exit() -> ToolResult:
        lifecycle.request_exit()
        return ToolResult(True, "Goodbye.")

    return [
        Tool("poweroff", "Shut down the computer", "safe", [], t_shutdown, say_errors=True),
        Tool("cancelpoweroff", "Cancel a pending shutdown", "safe", [], t_cancel, say_errors=True),
        Tool("quitjarvis", "Close JARVIS itself", "safe", [], t_exit),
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
    words = low.strip(" .!?")
    words = re.sub(r"(?: right)? now$", "", words)
    machine = r"(?:(?:the|my|this) )?(?:pc|computer|laptop|system)"
    if re.fullmatch(rf"(?:shut ?down|power off|switch off|turn off) {machine}|(?:shut|switch|turn|power) {machine} (?:down|off)", words):
        return ("poweroff", {})
    if re.fullmatch(r"(?:cancel|stop|abort)(?: the)? shut ?down", words):
        return ("cancelpoweroff", {})
    if re.fullmatch(r"(?:close|quit|exit|shut ?down|switch off|turn off) (?:yourself|jarvis|the assistant)|"
                    r"(?:close|quit|exit) (?:the )?jarvis (?:app|window)", words):
        return ("quitjarvis", {})
    return None
