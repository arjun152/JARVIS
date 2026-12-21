"""Close a window and answer its "save changes?" prompt.
Default: Don't Save. With save=True: save first, and never discard anything."""
import ctypes
import time
from datetime import datetime

from automation import input_control, windows

DISCARD = {"don't save", "dont save"}


class CloseError(RuntimeError):
    pass


def _norm(name: str) -> str:
    return (name or "").replace("\u2019", "'").replace("&", "").strip().lower()


def _controls(hwnd):
    """Every control of the window and of the dialogs it owns."""
    import uiautomation as auto
    owned = [c for c in auto.GetRootControl().GetChildren()
             if ctypes.windll.user32.GetWindow(c.NativeWindowHandle, 4) == hwnd]
    for root in [auto.ControlFromHandle(hwnd)] + owned:
        for control, _depth in auto.WalkControl(root, includeTop=True, maxDepth=9):
            yield control


def find_discard(controls):
    """The "Don't save" button. A plain "No" counts only in a Yes/No/Cancel save question."""
    buttons, mentions_save = {}, False
    for c in controls:
        name = _norm(c.Name)
        if c.ControlTypeName == "ButtonControl":
            buttons[name] = c
        elif c.ControlTypeName == "TextControl" and "save" in name:
            mentions_save = True
    for name in DISCARD:
        if name in buttons:
            return buttons[name]
    if mentions_save and {"yes", "no", "cancel"} <= set(buttons):
        return buttons["no"]
    return None


def _save(win) -> str:
    if not windows.focus(win.hwnd):
        raise CloseError(f"I couldn't bring '{win.title}' to the front, so I left it open.")
    input_control.press_keys("ctrl+s")
    time.sleep(0.9)
    controls = list(_controls(win.hwnd))
    box = next((c for c in controls if c.ControlTypeName == "EditControl"
                and _norm(c.Name).startswith("file name")), None)
    if box is None:
        return ""
    name = datetime.now().strftime("jarvis-%Y%m%d-%H%M%S")
    button = next((c for c in controls if c.ControlTypeName in ("ButtonControl", "SplitButtonControl")
                   and _norm(c.Name) == "save"), None)
    if button is None:
        raise CloseError("A Save As box is open but I couldn't use it, so I left the window open.")
    box.GetValuePattern().SetValue(name)
    button.GetInvokePattern().Invoke()
    time.sleep(0.6)
    return f" I saved it as {name} in the folder the Save box showed."


def close(win, save: bool = False) -> str:
    try:
        import uiautomation as auto
    except ImportError as exc:
        raise CloseError("Run setup.bat again: a component for closing windows is missing.") from exc
    with auto.UIAutomationInitializerInThread():
        note = _save(win) if save else ""
        if windows.close(win.hwnd, timeout=1.2):
            return f"Closed '{win.title}'.{note}"
        if save:
            raise CloseError(f"'{win.title}' is still asking something, so I left it open. Nothing was discarded.")
        for _ in range(10):                      # one prompt per unsaved tab or document
            button = find_discard(_controls(win.hwnd))
            if button is None:
                break
            button.GetInvokePattern().Invoke()
            time.sleep(0.8)
            if not ctypes.windll.user32.IsWindow(win.hwnd):
                return f"Closed '{win.title}' without saving."
    raise CloseError(f"'{win.title}' is still open. Please check it for a message.")
