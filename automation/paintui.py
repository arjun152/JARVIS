"""Pick colours and tools in Microsoft Paint's ribbon through Windows UI Automation (package: uiautomation).
Everything here is best-effort: if a button cannot be found the drawing simply continues in the current colour."""
import logging

log = logging.getLogger(__name__)

# Our colour words -> the names of Paint's palette swatches (Windows 10 Paint).
PALETTE = {
    "black": ["Black"], "gray": ["Gray-50%"], "lightgray": ["Gray-25%"], "white": ["White"],
    "darkred": ["Dark red"], "red": ["Red"], "orange": ["Orange"], "yellow": ["Yellow"],
    "green": ["Green"], "turquoise": ["Turquoise"], "indigo": ["Indigo"], "purple": ["Purple"],
    "brown": ["Brown"], "pink": ["Rose"], "gold": ["Gold"], "lightyellow": ["Light yellow"],
    "lime": ["Lime"], "lightblue": ["Light turquoise"], "lavender": ["Lavender"],
}
ALIASES = {"blue": "indigo", "darkblue": "indigo", "skyblue": "lightblue", "cyan": "turquoise", "grey": "gray",
           "lightgrey": "lightgray", "rose": "pink", "violet": "purple", "beige": "lightyellow"}
FILL_TOOL = ["Fill with color", "Fill with colour", "Fill"]


def canonical(name: str) -> str | None:
    name = name.lower().replace(" ", "").replace("-", "").replace("_", "")
    name = ALIASES.get(name, name)
    return name if name in PALETTE else None


class PaintUI:
    def __init__(self, hwnd: int):
        import uiautomation as auto          # ImportError is handled by the caller
        self.auto = auto
        self.window = auto.ControlFromHandle(hwnd)
        self._found: dict = {}

    def _find(self, names: list):
        for name in names:
            if name in self._found:
                return self._found[name]
            for props in ({"Name": name}, {"SubName": name}):
                try:
                    ctrl = self.auto.Control(searchFromControl=self.window, searchDepth=16, **props)
                    if ctrl.Exists(0.5, 0.1):
                        self._found[name] = ctrl
                        return ctrl
                except Exception as exc:     # UI Automation can fail in odd ways; never crash a drawing
                    log.debug("UIA lookup %s failed: %s", props, exc)
        return None

    def _press(self, ctrl) -> bool:
        try:
            ctrl.GetInvokePattern().Invoke()
            return True
        except Exception:
            pass
        try:
            ctrl.Click(simulateMove=False)
            return True
        except Exception as exc:
            log.debug("UIA click failed: %s", exc)
            return False

    def pick_color(self, name: str) -> bool:
        key = canonical(name)
        ctrl = self._find(PALETTE[key]) if key else None
        return bool(ctrl and self._press(ctrl))

    def pick_fill_tool(self) -> bool:
        ctrl = self._find(FILL_TOOL)
        return bool(ctrl and self._press(ctrl))
