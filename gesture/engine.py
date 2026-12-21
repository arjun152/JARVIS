"""Watches the camera, finds the hand, and reports deliberate gestures. Nothing is recorded or sent anywhere: each
picture is used once, in memory, then dropped. (The optional preview shows the latest picture in the JARVIS window only.)"""
from __future__ import annotations

import logging
import threading
import time
import urllib.request

from core import paths
from gesture import camera as cam
from gesture.classify import PINCH_PRESS, PINCH_RELEASE, classify, hand_state
from gesture.tracker import GestureTracker

log = logging.getLogger(__name__)
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
MODEL_FILE = "hand_landmarker.task"
MIN_MODEL_BYTES = 3_000_000
HAND_LINES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
              (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]
LABELS = {"open_palm": "Open palm", "fist": "Fist", "thumb_up": "Thumbs up", "thumb_down": "Thumbs down", "point": "Pointing",
          "victory": "Peace sign", "ok": "OK sign", "call": "Call-me sign", "none": "-", "swipe_left": "Swipe left", "swipe_right": "Swipe right",
          "swipe_up": "Swipe up", "swipe_down": "Swipe down", "three": "Three fingers", "four": "Four fingers",
          "rock": "Rock sign", "l_shape": "L shape", "middle_pinch": "Middle pinch"}


def model_path():
    return paths.app_dir() / "models" / MODEL_FILE


def model_ready() -> bool:
    p = model_path()
    return p.exists() and p.stat().st_size >= MIN_MODEL_BYTES


def download_model(on_progress=None) -> None:
    target = model_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    with urllib.request.urlopen(urllib.request.Request(MODEL_URL, headers={"User-Agent": "JARVIS"}), timeout=60) as resp, open(tmp, "wb") as out:
        total, done = int(resp.headers.get("Content-Length") or 0), 0
        while True:
            block = resp.read(1 << 15)
            if not block:
                break
            out.write(block)
            done += len(block)
            if on_progress and total:
                on_progress(done / total)
    if tmp.stat().st_size < MIN_MODEL_BYTES:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("The hand model download was incomplete. Try again.")
    tmp.replace(target)


class MediaPipeDetector:
    """Finds one hand and returns its 21 landmarks as (x, y, z), or None."""

    def __init__(self, path=None):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        self.mp, self._last_ts = mp, -1
        options = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(path or model_path())),
            running_mode=vision.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5, min_tracking_confidence=0.4)
        self.landmarker = vision.HandLandmarker.create_from_options(options)

    def detect(self, frame_bgr, t_ms: int):
        import cv2
        ts = max(int(t_ms), self._last_ts + 1)                    # timestamps must only ever increase
        self._last_ts = ts
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        result = self.landmarker.detect_for_video(image, ts)
        if not result.hand_landmarks:
            return None
        return [(p.x, p.y, p.z) for p in result.hand_landmarks[0]]

    def close(self) -> None:
        try:
            self.landmarker.close()
        except Exception:
            pass


class GestureEngine:
    def __init__(self, cfg: dict, on_event, camera_factory=None, detector_factory=None, clock=time.monotonic, sleep=time.sleep):
        self.cfg, self.on_event, self.clock, self.sleep = cfg, on_event, clock, sleep
        self._camera_factory = camera_factory or (lambda src: cam.CvCamera(src))
        self._detector_factory = detector_factory or (lambda: MediaPipeDetector())
        self.tracker = GestureTracker()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._jpeg: bytes | None = None
        self._preview_until = 0.0
        self._preview = threading.Condition()
        self._jpeg_seq = 0
        self._live = False
        self.points: list = []
        self.progress = 0.0
        self.pinch = False
        self._camera = self._detector = None
        # public status
        self.running = False
        self.connecting = False
        self.error = ""
        self.hand = False
        self.gesture = "none"
        self.fps = 0.0
        self.last_event: tuple[str, float] | None = None
        self.mouse_mode = False
        self.source = 0
        # internals
        self._seen_hand_at = -1e9
        self._frames = 0
        self._fps_at = 0.0
        self._pinched = False
        self._mouse_xy: tuple[float, float] | None = None
        self._right = False
        self._scroll_y: float | None = None
        self._t0 = None

    # ---------------------------------------------------------------- control
    def start(self, source=0) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.source, self.error, self.connecting = source, "", True
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="GestureEngine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(3)
        self._release()

    def set_mouse_mode(self, on: bool) -> None:
        if not on and self._pinched:
            self.on_event("mouse_up", {})
        self.mouse_mode = bool(on)
        self._pinched, self._mouse_xy = False, None
        self._right, self._scroll_y = False, None
        self.tracker.reset()

    # ---------------------------------------------------------------- the loop
    def _run(self) -> None:
        try:
            try:
                import cv2
                cv2.setNumThreads(1)                               # small pictures: extra threads only burn processor
            except Exception:
                pass
            self._detector = self._detector_factory()
            self._camera = cam.LiveCamera(self._camera_factory(self.source), self._publish)
            self._live = True
            self.running, self.connecting = True, False
            while not self._stop.is_set():
                started = self.clock()
                if not self.step():
                    break
                busy = started - self._seen_hand_at < 4.0 or self.mouse_mode
                watching = self.clock() < self._preview_until
                interval = 1 / 20 if self.mouse_mode else 1 / 15 if busy else 1 / 10 if watching else 1 / 5  # relax when nobody is gesturing or looking
                self.sleep(max(0.0, interval - (self.clock() - started)))
        except Exception as exc:
            log.warning("Gesture camera stopped: %s", exc)
            self.error = str(exc) or "The camera stopped."
        finally:
            self.running = self.connecting = False
            self.hand, self.gesture = False, "none"
            self.points, self.progress, self.pinch, self._live = [], 0.0, False, False
            if self.mouse_mode:
                self.set_mouse_mode(False)
            self._release()

    def _release(self) -> None:
        for obj, method in ((self._camera, "release"), (self._detector, "close")):
            if obj is not None and hasattr(obj, method):
                try:
                    getattr(obj, method)()
                except Exception:
                    pass
        self._camera = self._detector = None

    def step(self) -> bool:
        """One camera frame. Returns False when the camera has gone."""
        import cv2
        ok, frame = self._camera.read()
        if not ok or frame is None:
            self._bad = getattr(self, "_bad", 0) + 1
            if self._bad > 40:
                self.error = "The camera stopped sending pictures."
                return False
            return True
        self._bad = 0
        now = self.clock()
        if self._t0 is None:
            self._t0 = now
        frame = cv2.flip(frame, 1)                                         # mirror, like a selfie: your right is the screen's right
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (384, max(1, round(384 * h / w)))) if w > 384 else frame   # enough detail for a hand further away
        lm = self._detector.detect(small, int((now - self._t0) * 1000))
        gcfg = self.cfg.get("gestures", {})
        self.tracker.hold = float(gcfg.get("hold_seconds", 0.7))
        name, wrist = None, None
        if lm:
            self._seen_hand_at = now
            square = [(p[0] * w / h, p[1]) for p in lm]                   # same units both ways, or hand shapes get squashed
            state = hand_state(square)
            name, wrist = classify(square), (lm[0][0], lm[0][1])
            state["index_tip"] = (lm[8][0], lm[8][1])                     # pointer and swipes stay in picture positions
            self._mouse(state, gcfg, now, name)
        else:
            self._right, self._scroll_y = False, None
        if not lm and self._pinched:
            self.on_event("mouse_up", {})
            self._pinched = False
        self.hand, self.gesture = bool(lm), name or "none"
        for event in self.tracker.feed(now, name, wrist):
            if self.mouse_mode and event.name != "call":
                continue                                                    # in mouse mode only the call-me sign (exit) counts
            self.last_event = (event.name, now)
            self.on_event(event.name, {"kind": event.kind})
        tr = self.tracker
        held = tr.stable != "none" and not self.mouse_mode
        self.progress = (1.0 if tr._fired else min(1.0, (now - tr._since) / max(tr.hold, 1e-6))) if held else 0.0
        self.points = [[round(p[0], 4), round(p[1], 4)] for p in lm] if lm else []
        self.pinch = self._pinched
        self._frames += 1
        if now - self._fps_at >= 1.0:
            self.fps, self._frames, self._fps_at = self._frames / max(now - self._fps_at, 1e-6), 0, now
        if not self._live and now < self._preview_until:
            self._jpeg = self._draw(frame, lm)
        return True

    def _mouse(self, state: dict, gcfg: dict, now: float, name: str = "none") -> None:
        if not self.mouse_mode:
            return
        if name == "victory" and not self._pinched:                        # two fingers: move the hand to scroll
            y = state["index_tip"][1]
            if self._scroll_y is None:
                self._scroll_y = y
            notches = int((self._scroll_y - y) / 0.03)
            if notches:
                self.on_event("mouse_scroll", {"notches": max(-5, min(5, notches))})
                self._scroll_y = y
            return
        self._scroll_y = None
        e = state["ext"]
        middle = state["middle_pinch"]
        if not self._right and not self._pinched and middle < PINCH_PRESS and middle < state["pinch"] and e["ring"] and e["pinky"]:
            self._right = True
            self.on_event("mouse_right", {})
        elif self._right and middle > PINCH_RELEASE:
            self._right = False
        x, y = state["index_tip"]
        nx, ny = min(1.0, max(0.0, (x - 0.15) / 0.7)), min(1.0, max(0.0, (y - 0.12) / 0.6))   # the middle of the picture covers the whole screen
        if self._mouse_xy is None:
            self._mouse_xy = (nx, ny)
        else:
            a = 0.3                                                        # smoothing: steadier than the raw hand
            self._mouse_xy = (self._mouse_xy[0] + (nx - self._mouse_xy[0]) * a, self._mouse_xy[1] + (ny - self._mouse_xy[1]) * a)
        self.on_event("mouse_move", {"x": self._mouse_xy[0], "y": self._mouse_xy[1]})
        pinch = state["pinch"]
        if not self._pinched and pinch < PINCH_PRESS and pinch <= state["middle_pinch"]:
            self._pinched = True
            self.on_event("mouse_down", {})
        elif self._pinched and pinch > PINCH_RELEASE:
            self._pinched = False
            self.on_event("mouse_up", {})

    # ---------------------------------------------------------------- preview
    def _draw(self, frame, lm) -> bytes | None:
        import cv2
        view = cv2.resize(frame, (320, round(320 * frame.shape[0] / frame.shape[1])))
        h, w = view.shape[:2]
        if lm:
            pts = [(int(p[0] * w), int(p[1] * h)) for p in lm]
            for a, b in HAND_LINES:
                cv2.line(view, pts[a], pts[b], (218, 191, 105), 2, cv2.LINE_AA)
            for p in pts:
                cv2.circle(view, p, 3, (58, 146, 232), -1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else None

    def _publish(self, raw) -> None:
        """Called by the camera thread for every picture: a clean mirrored JPEG, only while someone is watching."""
        if self.clock() >= self._preview_until:
            return
        import cv2
        view = cv2.flip(raw, 1)
        h, w = view.shape[:2]
        if w > 640:
            view = cv2.resize(view, (640, round(640 * h / w)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if ok:
            with self._preview:
                self._jpeg, self._jpeg_seq = buf.tobytes(), self._jpeg_seq + 1
                self._preview.notify_all()

    def next_jpeg(self, after: int, timeout: float = 1.0):
        """Waits for a picture newer than number `after`. Returns (number, jpeg or None)."""
        self._preview_until = self.clock() + 3.0
        with self._preview:
            if not self._preview.wait_for(lambda: self._jpeg_seq > after, timeout):
                return after, None
            return self._jpeg_seq, self._jpeg

    def hand_data(self) -> dict:
        """What the page needs to draw the lines over the video."""
        return {"running": self.running, "points": self.points, "gesture": self.gesture, "label": LABELS.get(self.gesture, "-"),
                "progress": round(self.progress, 3), "pinch": self.pinch, "fps": round(self.fps, 1)}

    def frame_jpeg(self) -> bytes | None:
        """The latest preview picture. Asking for it switches the preview on for a few seconds."""
        self._preview_until = self.clock() + 3.0
        return self._jpeg

    def status(self) -> dict:
        age = (self.clock() - self.last_event[1]) if self.last_event else None
        return {"running": self.running, "connecting": self.connecting, "error": self.error, "hand": self.hand,
                "gesture": self.gesture, "label": LABELS.get(self.gesture, "-"), "fps": round(self.fps, 1),
                "last": LABELS.get(self.last_event[0], self.last_event[0]) if self.last_event and age is not None and age < 4 else "",
                "mouse": self.mouse_mode, "source": cam.label_for(self.source)}
