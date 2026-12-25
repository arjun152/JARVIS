"""Continuous background wake-word listener ('Hey Jarvis') for hands-free activation."""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 1280  # 80 ms frames at 16 kHz (matches openWakeWord frame size)


class WakeWordListener:
    """Listens continuously on the microphone and fires on_wake when 'Hey <name>' is heard."""

    def __init__(
        self,
        on_wake: Callable[[], None],
        device: int | str | None = None,
        threshold: float = 0.4,
        cooldown_sec: float = 1.0,
        paused_check: Optional[Callable[[], bool]] = None,
        name_getter: Optional[Callable[[], str]] = None,
    ):
        self.name_getter = name_getter or (lambda: "JARVIS")
        self._spotter = None
        self._loaded_name: Optional[str] = None
        self.on_wake = on_wake
        self.device = device
        self.threshold = float(threshold)
        self.cooldown_sec = float(cooldown_sec)
        self.paused_check = paused_check

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_trigger = 0.0
        self._oww_model = None
        self._model_name: Optional[str] = None
        self.backend: str = "energy-fallback"

    def _load_openwakeword(self) -> bool:
        try:
            from openwakeword.model import Model  # type: ignore
        except Exception as exc:
            log.info("openwakeword unavailable (%s); using energy-burst fallback", exc)
            return False

        try:        # load only "hey jarvis": loading every model would also wake on other words
            self._oww_model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        except Exception as exc:
            log.warning("Could not load the wake word model: %s", exc)
            return False
        self._model_name = next(iter(self._oww_model.models))
        self.backend = f"openwakeword:{self._model_name}"
        log.info("Wake word engine initialized with %s", self.backend)
        return True

    def _load_for(self, name: str) -> bool:
        """Listen for "Hey <name>" only. JARVIS uses openWakeWord; other names use the name spotter."""
        self._loaded_name, self._spotter, self._oww_model = name, None, None
        if name.upper() == "JARVIS":
            return self._load_openwakeword()
        try:
            from voice.name_spotter import NameSpotter
            self._spotter = NameSpotter(name)
        except Exception as exc:
            log.warning("Could not set up the wake phrase 'Hey %s': %s", name, exc)
            return False
        self.backend = f"name-spotter:{name}"
        return True

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        if not self._load_for(self.name_getter()):
            log.warning("Wake word is off. Run setup.bat to install it.")
            return
        self._thread = threading.Thread(target=self._listen_loop, name="WakeWordLoop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)

    def _can_trigger(self, now: float) -> bool:
        if self.paused_check and self.paused_check():
            return False
        return (now - self._last_trigger) >= self.cooldown_sec

    def _fire(self, now: float) -> None:
        self._last_trigger = now
        try:
            self.on_wake()
        except Exception:
            log.exception("on_wake callback failed")

    def _listen_loop(self) -> None:
        try:
            import sounddevice as sd
        except Exception as exc:
            log.warning("WakeWordListener cannot open audio device: %s", exc)
            return

        import numpy as np

        was_paused = False
        try:
            with sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                device=self.device,
                blocksize=CHUNK_SAMPLES,
            ) as stream:
                while not self._stop_event.is_set():
                    raw, overflowed = stream.read(CHUNK_SAMPLES)
                    if overflowed:
                        log.debug("WakeWord audio buffer overflow")
                    if self._stop_event.is_set():
                        break

                    name = self.name_getter()
                    if name != self._loaded_name:       # renamed: switch to the new phrase at once
                        self._load_for(name)
                        was_paused = False
                    if self._spotter is None and self._oww_model is None:
                        continue                        # phrase unavailable: stay silent, never fall back

                    if self.paused_check and self.paused_check():
                        was_paused = True
                        continue
                    if was_paused:                      # forget audio heard before the pause
                        (self._spotter or self._oww_model).reset()
                        was_paused = False

                    if self._spotter is not None:
                        score = 1.0 if self._spotter.heard(bytes(raw)) else 0.0
                    else:
                        scores = self._oww_model.predict(np.frombuffer(bytes(raw), dtype=np.int16))
                        score = float(scores.get(self._model_name, 0.0))
                    now = time.monotonic()
                    if score >= self.threshold and self._can_trigger(now):
                        log.info("Wake word detected (score=%.2f)", score)
                        self._fire(now)
        except Exception as exc:
            if not self._stop_event.is_set():
                log.warning("WakeWordListener stopped due to audio error: %s", exc)
