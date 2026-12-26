"""What each gesture does. Only harmless actions: nothing here closes, deletes or sends anything."""
from __future__ import annotations

import threading

DEFAULT_MAP = {
    "open_palm": "stop", "fist": "playpause", "thumb_up": "volume_up", "thumb_down": "volume_down", "point": "listen",
    "victory": "screenshot", "ok": "yes", "call": "air_mouse", "swipe_right": "next_track", "swipe_left": "prev_track",
    "swipe_up": "page_down", "swipe_down": "page_up", "three": "switch_window", "four": "show_desktop",
    "rock": "presentation", "l_shape": "brightness",
}
ACTION_LABELS = {"stop": "Stop", "playpause": "Play / pause", "volume_up": "Volume up", "volume_down": "Volume down",
                 "listen": "Listen", "screenshot": "Screenshot", "yes": "Yes", "no": "No", "air_mouse": "Air mouse on/off",
                 "next_track": "Next track", "prev_track": "Previous track",
                 "page_down": "Page down", "page_up": "Page up", "switch_window": "Switch window", "show_desktop": "Show desktop",
                 "presentation": "Presentation mode", "brightness": "Brightness mode", "next_slide": "Next slide",
                 "prev_slide": "Previous slide", "brightness_up": "Brightness up", "brightness_down": "Brightness down"}
LEGEND = [("Open palm", "Stop (or No)"), ("Fist", "Play / pause"), ("Thumbs up / down", "Volume up / down"), ("Pointing", "Listen to me"),
          ("Peace sign", "Take a screenshot"), ("OK sign", "Yes"), ("Swipe right / left", "Next / previous track"),
          ("Call-me sign", "Air mouse on / off"),
          ("Open hand swipe up / down", "Page down / up"), ("Three fingers", "Switch window"), ("Four fingers", "Show desktop"),
          ("Rock sign", "Presentation mode: swipes change slides"), ("L shape", "Brightness mode: thumbs set brightness"),
          ("Air mouse: middle-finger pinch", "Right click"), ("Air mouse: two fingers up / down", "Scroll")]


class GestureActions:
    def __init__(self, ctl, get_cfg, get_pending, answer, say, engine=lambda: None):
        self.ctl, self.get_cfg, self.get_pending, self.answer, self.say, self.engine = ctl, get_cfg, get_pending, answer, say, engine
        self._down = False
        self.presenting = self.dimming = False

    def mode_label(self) -> str:
        return " + ".join(n for n, on in (("Presentation mode", self.presenting), ("Brightness mode", self.dimming)) if on)

    def mapping(self) -> dict:
        return {**DEFAULT_MAP, **self.get_cfg().get("gestures", {}).get("map", {})}

    def handle(self, name: str, info: dict | None = None) -> None:
        if name.startswith("mouse_"):
            return self._mouse(name, info or {})
        action = self.mapping().get(name)
        if self.get_pending() is not None and name in ("ok", "open_palm"):      # a question is waiting: OK = yes, open palm = no
            action = "yes" if name == "ok" else "no"
        if self.presenting:
            action = {"next_track": "next_slide", "prev_track": "prev_slide"}.get(action, action)
        if self.dimming:
            action = {"volume_up": "brightness_up", "volume_down": "brightness_down"}.get(action, action)
        if not action:
            return
        try:
            result = self._run(action)
        except Exception as exc:
            self.say(f"Gesture failed: {exc}")
            return
        self.say(f"{ACTION_LABELS.get(action, action)}" + (f" ({result})" if result else ""))

    def _run(self, action: str):
        from automation import system_controls
        if action == "stop":
            self.ctl.stop()
        elif action == "listen":
            threading.Thread(target=self.ctl.user_toggle, daemon=True).start()
        elif action in ("volume_up", "volume_down"):
            step = int(self.get_cfg().get("gestures", {}).get("volume_step", 5)) * (1 if action == "volume_up" else -1)
            return f"{system_controls.set_volume(max(0, min(100, system_controls.get_volume() + step)))}%"
        elif action in ("playpause", "next_track", "prev_track"):
            import keyboard
            keyboard.send({"playpause": "play/pause media", "next_track": "next track", "prev_track": "previous track"}[action])
        elif action in ("page_down", "page_up", "switch_window", "show_desktop", "next_slide", "prev_slide"):
            import keyboard
            keyboard.send({"page_down": "page down", "page_up": "page up", "switch_window": "alt+tab",
                           "show_desktop": "windows+d", "next_slide": "right", "prev_slide": "left"}[action])
        elif action == "presentation":
            self.presenting = not self.presenting
            return "on" if self.presenting else "off"
        elif action == "brightness":
            self.dimming = not self.dimming
            return "on" if self.dimming else "off"
        elif action in ("brightness_up", "brightness_down"):
            step = int(self.get_cfg().get("gestures", {}).get("volume_step", 5)) * (1 if action == "brightness_up" else -1)
            return f"{system_controls.set_brightness(system_controls.get_brightness() + step)}%"
        elif action == "screenshot":
            self.ctl.submit("take a screenshot")
        elif action == "yes":
            self.answer(True)
        elif action == "no":
            self.answer(False)
        elif action == "air_mouse":
            eng = self.engine()
            if eng is not None and not self.get_cfg().get("gestures", {}).get("air_mouse", True):
                return "turned off in settings"
            if eng is not None:
                eng.set_mouse_mode(not eng.mouse_mode)
                return "on" if eng.mouse_mode else "off"
        return None

    def _mouse(self, name: str, info: dict) -> None:
        from automation import input_control
        try:
            if name == "mouse_move":
                w, h = input_control.screen_size()
                input_control.move_mouse(int(info["x"] * (w - 1)), int(info["y"] * (h - 1)), glide=False)
            elif name == "mouse_right":
                input_control.button("right", True)
                input_control.button("right", False)
            elif name == "mouse_scroll":
                input_control.scroll(int(info["notches"]))
            elif name == "mouse_down" and not self._down:
                self._down = True
                input_control.button("left", True)
            elif name == "mouse_up" and self._down:
                self._down = False
                input_control.button("left", False)
        except Exception:
            self._down = False
