"""Listing, focusing, resizing and closing windows."""
from automation import closer, target, windows
from skills.base import Param, Tool, ToolResult, register_skill


def _one_window(query: str):
    matches = windows.find_windows(query)
    if not matches:
        return None, f"No open window matches '{query}'. Try the 'windows' action to see what is open."
    extra = f" ({len(matches) - 1} other match(es) ignored)" if len(matches) > 1 else ""
    return matches[0], extra


def one_window(query: str):
    return _one_window(query)


@register_skill
def setup(ctx):
    def t_windows() -> ToolResult:
        wins = windows.list_windows()
        lines = [f"  [{w.exe or '?'}] {w.title}" for w in wins]
        return ToolResult(True, f"{len(wins)} window(s) open:\n" + "\n".join(lines))

    def window_action(verb: str, fn, past: str):
        def run(window: str) -> ToolResult:
            win, note = _one_window(window)
            if win is None:
                return ToolResult(False, note)
            if fn(win.hwnd):
                return ToolResult(True, f"{past} '{win.title}'{note}")
            return ToolResult(False, f"Asked Windows to {verb} '{win.title}' but it did not happen.")
        return run

    def close_window(window: str, save: bool) -> ToolResult:
        win = _one_window(window)[0] if window else target.last_window()
        if win is None:
            return ToolResult(False, f"I couldn't find {window or 'a window'} to close.")
        try:
            return ToolResult(True, closer.close(win, save))
        except closer.CloseError as exc:
            return ToolResult(False, str(exc))

    rest = lambda: [Param("window", rest=True)]          # noqa: E731
    return [
        Tool("windows", "List open windows", "safe", [], t_windows, log=False),
        Tool("focus", "Bring a window to the front", "safe", rest(), window_action("focus", windows.focus, "Brought to front:")),
        Tool("minimize", "Minimize a window", "safe", rest(), window_action("minimize", windows.minimize, "Minimized")),
        Tool("maximize", "Maximize a window", "safe", rest(), window_action("maximize", windows.maximize, "Maximized")),
        Tool("restore", "Restore a minimized or maximized window", "safe", rest(), window_action("restore", windows.restore, "Restored")),
        Tool("close", "Close a window, discarding unsaved changes", "confirm", rest(), lambda window="": close_window(window, False)),
        Tool("saveclose", "Save, then close a window (use when asked to save)", "safe", rest(), lambda window="": close_window(window, True)),
    ]
