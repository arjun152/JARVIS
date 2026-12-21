import math
import queue
import struct
import threading
import time
import wave
from typing import Callable, List, Optional


class OutputMonitor:
    """Monitors speech playback at ~60Hz and pushes smooth perceptual modulation levels (0.0..1.0) to the UI."""

    def __init__(
        self,
        ui_queue: Optional[queue.Queue] = None,
        on_level: Optional[Callable[[float], None]] = None,
        on_state: Optional[Callable[[str], None]] = None,
    ):
        self.ui_queue = ui_queue
        self.on_level = on_level
        self.on_state = on_state
        self.level: float = 0.0
        self.spectrum: List[float] = [0.0] * 48
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _update_spectrum(self, level: float, t: float = 0.0) -> None:
        if level <= 0.002:
            self.spectrum = [0.0] * 48
            return
        self.spectrum = [
            max(
                0.0,
                min(
                    1.0,
                    level
                    * (
                        0.30
                        + 0.45 * abs(math.sin(t * 6.2 + i * 0.28))
                        + 0.25 * abs(math.cos(t * 3.7 - i * 0.41))
                    ),
                ),
            )
            for i in range(48)
        ]

    def _emit_level(self, value: float, t: float = 0.0) -> None:
        clamped = max(0.0, min(1.0, float(value)))
        # Fast attack, smooth release so TTS speech envelopes feel fluid at 60fps
        if clamped > self.level:
            self.level = self.level * 0.22 + clamped * 0.78
        else:
            self.level = self.level * 0.68 + clamped * 0.32
        self._update_spectrum(self.level, t)
        if self.on_level:
            self.on_level(self.level)
        if self.ui_queue is not None:
            self.ui_queue.put({"type": "level", "value": self.level})

    def _emit_state(self, state: str) -> None:
        if self.on_state:
            self.on_state(state)
        if self.ui_queue is not None:
            self.ui_queue.put({"type": "mode", "value": state})

    def start(self, media_path: Optional[str] = None) -> None:
        """Called by the UI controller when speech output begins."""
        if media_path and media_path.lower().endswith(".wav"):
            self.start_wav_monitor(media_path)
            return
        self.stop()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._cadence_worker, daemon=True)
        self._thread.start()

    def start_monitor(self, media_path: Optional[str] = None) -> None:
        self.start(media_path)

    def start_wav_monitor(self, wav_path: str) -> None:
        """Streams real RMS + frame-delta modulation from a PCM WAV file at ~60Hz."""
        self.stop()
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._monitor_wav_worker, args=(wav_path,), daemon=True
        )
        self._thread.start()

    def _cadence_worker(self) -> None:
        """Natural syllable/phrase-like modulation envelope when raw PCM isn't available."""
        self._emit_state("speaking")
        t = 0.0
        try:
            while not self._stop_event.is_set():
                phrase = 0.58 + 0.42 * math.sin(t * 2.3)
                syllable = abs(math.sin(t * 8.8) * 0.65 + math.sin(t * 4.4 + 0.7) * 0.35)
                val = min(1.0, (0.18 + 0.78 * syllable) * phrase)
                self._emit_level(val, t)
                t += 0.016
                time.sleep(0.016)
        finally:
            self.level = 0.0
            self.spectrum = [0.0] * 48
            self._emit_state("idle")

    def _monitor_wav_worker(self, wav_path: str) -> None:
        self._emit_state("speaking")
        t = 0.0
        try:
            with wave.open(wav_path, "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                step_sec = 0.016
                chunk_frames = max(1, int(framerate * step_sec))

                prev_rms = 0.0
                while not self._stop_event.is_set():
                    frames = wf.readframes(chunk_frames)
                    if not frames:
                        break

                    samples = self._decode_pcm(frames, sampwidth, channels)
                    if not samples:
                        continue

                    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
                    # Perceptual loudness curve so neural TTS syllables pop cleanly on the orb
                    norm_rms = min(1.0, (rms / 0.16) ** 0.62)
                    modulation = min(1.0, abs(norm_rms - prev_rms) * 3.4)
                    prev_rms = norm_rms

                    combined = min(1.0, norm_rms * 0.72 + modulation * 0.28)
                    self._emit_level(combined, t)
                    t += step_sec
                    time.sleep(step_sec)
        except Exception:
            self._cadence_worker()
        finally:
            self.level = 0.0
            self.spectrum = [0.0] * 48
            self._emit_state("idle")

    @staticmethod
    def _decode_pcm(raw: bytes, sampwidth: int, channels: int):
        if sampwidth == 2:
            count = len(raw) // 2
            ints = struct.unpack(f"<{count}h", raw[: count * 2])
            scale = 32768.0
        elif sampwidth == 1:
            ints = [b - 128 for b in raw]
            scale = 128.0
        else:
            return []

        if channels > 1:
            ints = ints[::channels]
        return [v / scale for v in ints]

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.3)
        self.level = 0.0
        self.spectrum = [0.0] * 48