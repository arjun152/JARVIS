"""Hand gestures for the terminal: the /camera commands and a separate video window with lines over the hand."""
from __future__ import annotations

import queue
import threading

from core import config as config_mod
from gesture import camera as gcam
from gesture import engine as gengine
from gesture.actions import LEGEND, GestureActions
from ui import hud

WINDOW = "JARVIS camera (press Q to close)"
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
         (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]
USAGE = "/camera on | off | view | list | download | NUMBER or phone URL     /mouse on | off     /gestures"


def draw_hand(cv2, frame, data) -> None:
    """Outlined bones, ringed joints, corner brackets and a name tag (the same look as the app)."""
    pts = data.get("points") or []
    if len(pts) != 21:
        return
    h, w = frame.shape[:2]
    p = [(int(x * w), int(y * h)) for x, y in pts]
    known = data.get("gesture") not in (None, "none")
    color = (82, 175, 148) if data.get("pinch") else (140, 216, 255) if known else (218, 191, 105)   # BGR
    aa = cv2.LINE_AA
    for width, shade in ((5, (12, 8, 3)), (2, color)):
        for a, b in BONES:
            cv2.line(frame, p[a], p[b], shade, width, aa)
    for i, point in enumerate(p):
        r = 5 if i in (4, 8, 12, 16, 20) else 4
        cv2.circle(frame, point, r, (22, 16, 7), -1, aa)
        cv2.circle(frame, point, r, color, 2, aa)
        cv2.circle(frame, point, 1, (255, 255, 255), -1, aa)
    x0, y0 = max(2, min(x for x, _ in p) - 16), max(2, min(y for _, y in p) - 16)
    x1, y1 = min(w - 3, max(x for x, _ in p) + 16), min(h - 3, max(y for _, y in p) + 16)
    n = max(4, min(20, (x1 - x0) // 4, (y1 - y0) // 4))
    for x, y, sx, sy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        cv2.line(frame, (x, y), (x + sx * n, y), color, 2, aa)
        cv2.line(frame, (x, y), (x, y + sy * n), color, 2, aa)
    text = data["label"] if known else "Tracking"
    (tw, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    ty = y0 - 32 if y0 > 34 else min(h - 30, y1 + 6)
    tx = max(2, min(x0, w - tw - 22))
    cv2.rectangle(frame, (tx, ty), (tx + tw + 18, ty + 26), (15, 11, 6), -1)
    cv2.putText(frame, text, (tx + 9, ty + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, aa)
    filled = int((tw + 18) * data.get("progress", 0))
    if filled:
        cv2.rectangle(frame, (tx, ty + 24), (tx + filled, ty + 26), color, -1)


class TerminalCamera:
    def __init__(self, app):
        self.app = app
        self.engine = None
        self.actions = None
        self.messages: queue.Queue = queue.Queue()      # other threads post here; the screen thread prints
        self._view = None
        self._closing = threading.Event()

    def say(self, text, color=hud.TXT2) -> None:
        self.messages.put((text, color))

    def pump(self) -> None:
        while not self.messages.empty():
            self.app.line(*self.messages.get())

    @property
    def viewing(self) -> bool:
        return bool(self._view and self._view.is_alive())

    def _gestures_cfg(self) -> dict:
        return self.app._cfg().setdefault("gestures", {})

    def _answer(self, yes: bool) -> None:
        pending, self.app.pending = self.app.pending, None
        if pending:
            pending.resolve(bool(yes))

    def start(self, source_text=None, view=True) -> None:
        g = self._gestures_cfg()
        try:
            source = gcam.parse_source(source_text or g.get("source", "0"))
        except ValueError as exc:
            return self.say(str(exc), hud.ORANGE)
        if not gcam.libraries_ok():
            return self.say("Hand tracking needs one add-on: run  .venv\\Scripts\\pip install mediapipe  and restart.", hud.ORANGE)
        if not gengine.model_ready():
            return self.say("Type /camera download first (the hand model).", hud.ORANGE)
        self.shutdown()
        self.actions = GestureActions(self.app.ctl, self.app._cfg, lambda: self.app.pending, self._answer,
                                      lambda text: self.say("Gesture: " + text), engine=lambda: self.engine)
        self.engine = gengine.GestureEngine(self.app._cfg(), lambda n, i: self.actions.handle(n, i))
        self.engine.start(source)
        g["source"], g["enabled"] = str(source), True
        config_mod.save(self.app._cfg())
        self.say("Camera on: hand gestures are active. Nothing is recorded or sent anywhere.", hud.GREEN)
        if view:
            self.show()

    def stop(self) -> None:
        self.shutdown()
        self._gestures_cfg()["enabled"] = False
        config_mod.save(self.app._cfg())
        self.say("Camera off.", hud.GREEN)

    def shutdown(self) -> None:
        """Close the window and release the camera, keeping the on/off setting for next time."""
        self._closing.set()
        if self.viewing:
            self._view.join(2)
        if self.engine is not None:
            self.engine.stop()
        self.engine = self.actions = None

    def show(self) -> None:
        if self.engine is None:
            return self.start()
        if not self.viewing:
            self._closing = threading.Event()
            self._view = threading.Thread(target=self._window, args=(self.engine, self._closing), daemon=True)
            self._view.start()

    def _window(self, engine, closing) -> None:
        import cv2
        import numpy as np
        seq, shown = 0, False
        try:
            while not closing.is_set() and (engine.running or engine.connecting):
                seq, jpeg = engine.next_jpeg(seq, 0.05)
                if jpeg:
                    frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
                    draw_hand(cv2, frame, engine.hand_data())
                    cv2.imshow(WINDOW, frame)
                    shown = True
                if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                    break
                if shown and cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
            if engine.error:
                self.say(engine.error, hud.RED)
        except Exception as exc:
            self.say(f"Couldn't show the camera window: {exc}", hud.RED)
        finally:
            if shown:
                try:
                    cv2.destroyWindow(WINDOW)
                    cv2.waitKey(1)
                except Exception:
                    pass

    def download(self) -> None:
        def work():
            try:
                gengine.download_model(lambda f: None)
                self.say("Hand model downloaded. Type /camera on.", hud.GREEN)
            except Exception as exc:
                self.say(f"Download failed: {exc}", hud.RED)

        self.say("Downloading the hand model...")
        threading.Thread(target=work, daemon=True).start()

    def list(self) -> None:
        def work():
            found = gcam.list_cameras()
            self.say("\n".join(f"{c['index']}: {c['label']}" for c in found) + "\nUse one with /camera NUMBER"
                     if found else "No camera found.")

        self.say("Looking for cameras...")
        threading.Thread(target=work, daemon=True).start()

    def command(self, text: str) -> None:
        name, _, arg = text.partition(" ")
        name, arg = name.lower(), arg.strip()
        low = arg.lower()
        if name == "/gestures":
            self.say("\n".join(f"{sign}: {does}" for sign, does in LEGEND))
        elif name == "/mouse":
            if low not in ("on", "off") or self.engine is None:
                return self.say("Usage: /mouse on | off   (turn the camera on first)", hud.ORANGE)
            if low == "on" and not self._gestures_cfg().get("air_mouse", True):
                return self.say("Air mouse is disabled in your settings.", hud.ORANGE)
            self.engine.set_mouse_mode(low == "on")
            self.say(f"Air mouse {low}.", hud.GREEN)
        elif low in ("", "help"):
            self.say(USAGE)
        elif low == "on":
            self.start()
        elif low == "off":
            self.stop()
        elif low == "view":
            self.show()
        elif low == "list":
            self.list()
        elif low == "download":
            self.download()
        else:
            self.start(arg)
