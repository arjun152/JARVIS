"""Cameras: the laptop's own, a USB camera, a phone used as a webcam (it shows up as a normal camera), or a phone's
network stream (http://...)."""
from __future__ import annotations

import os
import threading
import time


def libraries_ok() -> bool:
    try:
        import cv2  # noqa: F401
        import mediapipe  # noqa: F401
        import numpy  # noqa: F401
        return True
    except Exception:
        return False


def parse_source(text) -> int | str:
    """'0' -> camera number 0; 'http://192.168.1.5:8080/video' -> a stream."""
    text = str(text if text is not None else "0").strip()
    if text.isdigit():
        return int(text)
    if text.lower().startswith(("http://", "https://", "rtsp://")):
        return text
    raise ValueError("Use a camera number (0, 1, 2...) or a stream address that starts with http://")


def label_for(source) -> str:
    return f"Camera {source}" if isinstance(source, int) else "Phone / network camera"


class CvCamera:
    def __init__(self, source):
        import cv2
        self.cv2 = cv2
        backend = cv2.CAP_DSHOW if os.name == "nt" and isinstance(source, int) else cv2.CAP_ANY   # DirectShow opens fast on Windows
        self.cap = cv2.VideoCapture(source, backend)
        if not self.cap.isOpened():
            self.cap.release()
            raise RuntimeError("I couldn't open that camera. Is another app using it, or is the camera switched off?")
        if isinstance(source, int):                            # compressed USB video: most webcams only reach 30 fps this way
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)               # always the newest picture, never a queue of old ones
        if isinstance(source, int) and not self._delivers():   # some webcams refuse the settings above: use their own
            self.cap.release()
            self.cap = cv2.VideoCapture(source, backend)

    def _delivers(self, tries: int = 10) -> bool:
        for _ in range(tries):
            ok, frame = self.cap.read()
            if ok and frame is not None and frame.any():
                return True
            time.sleep(0.05)
        return False

    def read(self):
        return self.cap.read()

    def release(self) -> None:
        try:
            self.cap.release()
        except Exception:
            pass


class LiveCamera:
    """Reads a camera on its own thread, so the video never waits for hand tracking and old pictures never queue up."""

    def __init__(self, camera, on_frame=None):
        self.camera, self.on_frame = camera, on_frame
        self._cond = threading.Condition()
        self._latest, self._seq, self._taken = (False, None), 0, 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._pump, name="CameraReader", daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        try:
            while not self._stop.is_set():
                started = time.monotonic()
                try:
                    ok, frame = self.camera.read()
                    if ok and frame is not None and self.on_frame:
                        self.on_frame(frame)
                except Exception:
                    ok, frame = False, None
                with self._cond:
                    self._latest, self._seq = (ok, frame), self._seq + 1
                    self._cond.notify_all()
                if not ok:
                    self._stop.wait(0.05)
                elif time.monotonic() - started < 0.005:       # a source that never blocks must not spin the processor
                    self._stop.wait(0.015)
        finally:
            try:
                self.camera.release()                          # released by the only thread that reads it
            except Exception:
                pass

    def read(self):
        """The newest picture not yet handed out."""
        with self._cond:
            if not self._cond.wait_for(lambda: self._seq > self._taken or self._stop.is_set(), 0.5):
                return False, None
            self._taken = self._seq
            return self._latest

    def release(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread is not threading.current_thread():
            self._thread.join(2)


def list_cameras(limit: int = 4) -> list[dict]:
    """Quickly try the first few camera numbers. (Opening a camera briefly lights its indicator.)"""
    found = []
    try:
        import cv2
    except Exception:
        return found
    for i in range(limit):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
        try:
            ok, frame = cap.read() if cap.isOpened() else (False, None)
            if ok and frame is not None:
                h, w = frame.shape[:2]
                found.append({"index": i, "label": f"Camera {i} ({w}x{h})"})
        finally:
            cap.release()
    return found
