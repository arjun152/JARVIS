"""Talk over JARVIS and it stops and listens.

Only loudness is measured (nothing is recorded or sent anywhere). While JARVIS is working or speaking,
the mic level is compared with the room's normal level; sustained speech well above it fires one
barge-in, exactly like tapping Right Ctrl. Headphones work best: with loud speakers the assistant's
own voice can reach the mic, which is why the bar is higher while it is speaking."""
from __future__ import annotations

import collections
import logging
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK = 640                      # 40 ms


class VoiceGate:
    """The decision, kept free of audio so it can be tested: feed it one loudness reading at a time."""

    def __init__(self, sensitivity: float = 1.0, sustain: float = 0.30, cooldown: float = 1.5):
        self.sensitivity = max(0.2, float(sensitivity))
        self.sustain, self.cooldown = sustain, cooldown
        self.baseline = 0.004            # the room's normal loudness (adapts slowly)
        self._since = None
        self._last_fire = -1e9

    def trigger_level(self, speaking: bool) -> float:
        factor, margin = (2.4, 0.030) if speaking else (3.2, 0.018)
        return (self.baseline * factor + margin) / self.sensitivity

    def feed(self, rms: float, now: float, active: bool, speaking: bool) -> bool:
        """True exactly when the user has started talking over JARVIS."""
        if not active:
            self._since = None
            self.baseline += (rms - self.baseline) * 0.02          # learn the quiet level
            return False
        limit = self.trigger_level(speaking)
        if rms < limit:
            self._since = None
            self.baseline += (rms - self.baseline) * (0.01 if speaking else 0.03)
            return False
        if self._since is None:
            self._since = now
        if now - self._since >= self.sustain and now - self._last_fire >= self.cooldown:
            self._since, self._last_fire = None, now
            return True
        return False


class SpeechInterrupter:
    def __init__(self, controller, cfg: dict, device=None):
        self.ctl, self.device = controller, device
        cap = cfg.get("capsule", {})
        self.gate = VoiceGate(float(cap.get("interrupt_sensitivity", 1.0)))
        self.enabled = bool(cap.get("voice_interrupt", True))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._cfg = cfg
        self._recent = collections.deque(maxlen=25)        # the last second of mic audio

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="SpeechInterrupter", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _speaking(self) -> bool:
        try:
            return bool(self.ctl.speaker is not None and self.ctl.speaker.is_speaking())
        except Exception:
            return False

    def _is_owner(self) -> bool:
        """With the voice lock on, only the owner's voice may interrupt."""
        try:
            from voice import speaker
            gate = speaker.get_gate(self._cfg)
            if not gate.active():
                return True
            return gate.check(b"".join(self._recent), SAMPLE_RATE, relaxed=True).ok
        except Exception:
            return False

    def _loop(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
        except Exception as exc:
            log.warning("Voice interrupt is off (no audio): %s", exc)
            return
        try:
            with sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                   device=self.device, blocksize=BLOCK) as stream:
                while not self._stop.is_set():
                    raw, _ = stream.read(BLOCK)
                    self._recent.append(bytes(raw))
                    samples = np.frombuffer(bytes(raw), dtype=np.int16).astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
                    speaking = self._speaking()
                    active = self.enabled and not self.ctl.recording and (self.ctl.busy or speaking)
                    if self.gate.feed(rms, time.monotonic(), active, speaking):
                        if not self._is_owner():
                            log.info("Someone else spoke; not stopping")
                            continue
                        log.info("Spoke over JARVIS: stopping and listening")
                        threading.Thread(target=self.ctl.user_toggle, daemon=True).start()
        except Exception as exc:
            if not self._stop.is_set():
                log.warning("Voice interrupt stopped: %s", exc)
