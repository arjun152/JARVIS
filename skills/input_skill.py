"""Keyboard and mouse: type, key, move, click, scroll, wait. Includes the rules that stop JARVIS
typing into command windows or pressing system key combinations."""
import time

from automation import input_control, windows
from core import stop
from skills.base import Param, Tool, ToolResult, register_skill
from skills.windows_skill import one_window

# Programs that run typed text as commands. JARVIS must never type into them: that would let
# the AI do anything the keyboard can (including deleting files) outside every safety rule.
SHELL_EXES = {"cmd", "powershell", "pwsh", "powershell_ise", "windowsterminal", "wt", "conhost",
              "openconsole", "wsl", "wslhost", "bash", "sh", "mintty", "alacritty", "wezterm-gui",
              "python", "pythonw", "py", "ubuntu", "debian", "kali-linux"}
SHELL_TITLE_WORDS = ("command prompt", "powershell", "windows terminal", "run.bat")
_WIN_KEYS = {"win", "windows", "left windows", "right windows", "lwin", "rwin"}
_SAFE_WIN_COMBOS = {"win+d"}


def typing_block_reason(info) -> str | None:
    """Why JARVIS must not type into this window, or None if it is fine. Pure function."""
    title = (info.title or "").lower()
    if info.exe in SHELL_EXES or any(w in title for w in SHELL_TITLE_WORDS) or title.strip() == "run":
        return (f"'{info.title}' is a command window (or the Run box). JARVIS never types into those, "
                "because typed text there runs as commands.")
    return None


def key_block_reason(keys: str) -> str | None:
    """Key combinations that open command boxes or security screens are refused."""
    combo = "+".join(part.strip() for part in keys.lower().replace(" ", "").split("+") if part.strip())
    parts = set(combo.split("+"))
    if parts & _WIN_KEYS and combo not in _SAFE_WIN_COMBOS:
        return f"'{keys}' uses the Windows key, which can open the Run box or other command tools. Refused."
    if combo in {"ctrl+shift+esc", "ctrl+alt+delete", "ctrl+alt+del"}:
        return f"'{keys}' opens system tools. Refused."
    return None


@register_skill
def setup(ctx):
    auto = ctx.cfg["automation"]

    def focus_target(into: str | None) -> ToolResult | None:
        """Focus the destination window first; refuse command windows and the wrong place."""
        if into:
            win, note = one_window(into)
            if win is None:
                return ToolResult(False, note)
            reason = typing_block_reason(win)
            if reason:
                return ToolResult(False, reason)
            if not windows.focus(win.hwnd):
                return ToolResult(False, f"Could not bring '{win.title}' to the front, so nothing was typed.")
        # Whatever is in front now will receive the keys: check that one too, whatever was asked for.
        front = windows.foreground_hwnd()
        for info in windows.list_windows():
            if info.hwnd == int(front or 0):
                reason = typing_block_reason(info)
                if reason:
                    return ToolResult(False, reason)
                break
        return None

    def t_type(text: str, into: str | None = None) -> ToolResult:
        failed = focus_target(into)
        if failed:
            return failed
        count = input_control.type_text(text, int(auto["typing_interval_ms"]))
        where = f" into '{into}'" if into else " into the active window"
        return ToolResult(True, f"Sent {count} character(s){where}. "
                                "(Delivery can't be verified from outside the app; check the window.)")

    def t_key(keys: str, into: str | None = None) -> ToolResult:
        reason = key_block_reason(keys)
        if reason:
            return ToolResult(False, reason)
        failed = focus_target(into)
        if failed:
            return failed
        input_control.press_keys(keys)
        return ToolResult(True, f"Pressed {keys}. (The result can't be verified from outside the app.)")

    def t_mouse() -> ToolResult:
        x, y = input_control.mouse_position()
        w, h = input_control.screen_size()
        return ToolResult(True, f"Pointer is at ({x}, {y}); screen is {w}x{h}.")

    def t_move(x: int, y: int) -> ToolResult:
        if input_control.move_mouse(x, y):
            return ToolResult(True, f"Pointer moved to ({x}, {y}).")
        return ToolResult(False, f"Tried to move the pointer to ({x}, {y}) but it is at {input_control.mouse_position()}.")

    def t_click(x: int | None = None, y: int | None = None, button: str = "left") -> ToolResult:
        if (x is None) != (y is None):
            return ToolResult(False, "Give both x and y, or neither to click where the pointer is.")
        if x is not None and not input_control.move_mouse(x, y):
            return ToolResult(False, f"Could not move the pointer to ({x}, {y}); no click was made.")
        input_control.click(button)
        return ToolResult(True, f"Clicked {button} at {input_control.mouse_position()}.")

    def t_double_click(x: int | None = None, y: int | None = None) -> ToolResult:
        if (x is None) != (y is None):
            return ToolResult(False, "Give both x and y, or neither.")
        if x is not None and not input_control.move_mouse(x, y):
            return ToolResult(False, f"Could not move the pointer to ({x}, {y}); no click was made.")
        input_control.click("left", double=True)
        return ToolResult(True, f"Double-clicked at {input_control.mouse_position()}.")

    def t_scroll(amount: int) -> ToolResult:
        input_control.scroll(amount)
        return ToolResult(True, f"Scrolled {'up' if amount > 0 else 'down'} {abs(amount)} notch(es).")

    def t_wait(seconds: float) -> ToolResult:
        end = time.monotonic() + min(max(seconds, 0), 60)
        while time.monotonic() < end:
            stop.check()
            time.sleep(0.1)
        return ToolResult(True, f"Waited {seconds:g}s.")

    into = Param("into", required=False, flag_only=True)
    return [
        Tool("type", "Type text (optionally into a named window)", "safe", [Param("text", rest=True), into], t_type),
        Tool("key", "Press a key or combination, e.g. ctrl+a", "safe", [Param("keys"), into], t_key),
        Tool("mouse", "Show the pointer position", "safe", [], t_mouse, log=False),
        Tool("move", "Move the pointer to x y", "safe", [Param("x", int), Param("y", int)], t_move),
        Tool("click", "Click (optionally at x y)", "safe",
             [Param("x", int, False), Param("y", int, False), Param("button", str, False, default="left")], t_click),
        Tool("doubleclick", "Double-click (optionally at x y)", "safe",
             [Param("x", int, False), Param("y", int, False)], t_double_click),
        Tool("scroll", "Scroll the wheel (+up, -down)", "safe", [Param("amount", int)], t_scroll),
        Tool("wait", "Pause for some seconds", "safe", [Param("seconds", float)], t_wait, log=False),
    ]
