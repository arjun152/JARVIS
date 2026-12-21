"""Microphone capture. Records 16-bit mono audio into memory (no temp files)."""
import array
import io
import logging
import math
import threading
import wave
from dataclasses import dataclass

log = logging.getLogger(__name__)

SILENCE_PEAK = 300      # below this (out of 32768) the clip is treated as silence
MIN_DURATION = 0.4      # seconds; shorter clips are accidental key taps


class AudioError(RuntimeError):
    """Raised for any microphone / audio-library problem, with a user-readable message."""


def _sounddevice():
    try:
        import sounddevice
        return sounddevice
    except ImportError as exc:
        raise AudioError("sounddevice is not installed. Run: .venv\\Scripts\\pip install -r requirements.txt") from exc
    except OSError as exc:
        raise AudioError(f"The audio library could not load: {exc}") from exc


def parse_device(setting) -> "int | str | None":
    """Turn the config value into what sounddevice expects ('' = system default)."""
    text = str(setting).strip()
    if not text:
        return None
    return int(text) if text.isdigit() else text


def list_input_devices() -> list[tuple[int, str, bool]]:
    """Return (index, name, is_default) for every device that can record."""
    sd = _sounddevice()
    try:
        default_index = sd.default.device[0]
        devices = sd.query_devices()
    except Exception as exc:
        raise AudioError(f"Could not query audio devices: {exc}") from exc
    return [(i, d["name"], i == default_index)
            for i, d in enumerate(devices) if d["max_input_channels"] > 0]


@dataclass
class Clip:
    pcm: bytes
    sample_rate: int

    def _samples(self) -> array.array:
        samples = array.array("h")
        samples.frombytes(self.pcm[: len(self.pcm) // 2 * 2])
        return samples

    @property
    def duration(self) -> float:
        return len(self.pcm) / 2 / self.sample_rate

    @property
    def peak(self) -> int:
        samples = self._samples()
        return max((abs(s) for s in samples), default=0)

    def levels(self, window_seconds: float = 0.25) -> list[float]:
        """Peak level (0.0 - 1.0) for each time window, for simple level meters."""
        samples = self._samples()
        step = max(1, int(self.sample_rate * window_seconds))
        return [max(abs(s) for s in samples[i:i + step]) / 32768
                for i in range(0, len(samples), step)]

    def trimmed(self, pad: float = 0.15) -> "Clip":
        """The same clip without the silence around the speech: a smaller upload, so speech recognition starts sooner."""
        try:
            import numpy as np
            x = np.frombuffer(self.pcm[: len(self.pcm) // 2 * 2], dtype=np.int16).astype(np.float32)
            win = max(1, int(self.sample_rate * 0.02))
            n = x.size // win
            if n < 12:
                return self
            energy = np.sqrt((x[: n * win].reshape(n, win) ** 2).mean(axis=1))
            limit = max(float(np.percentile(energy, 10)) * 3.0, 250.0)
            loud = np.where(energy > limit)[0]
            if loud.size == 0:
                return self
            keep = int(pad / 0.02)
            a, b = max(0, loud[0] - keep), min(n, loud[-1] + 1 + keep + 4)
            if (b - a) * win / self.sample_rate < 0.3:
                return self
            return Clip(self.pcm[a * win * 2: b * win * 2], self.sample_rate)
        except Exception:
            return self

    def to_wav(self) -> bytes:
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.sample_rate)
            wav.writeframes(self.pcm)
        return buffer.getvalue()

    def problem(self) -> str | None:
        """Return a human-readable reason this clip is unusable, or None if it's fine."""
        if self.duration < MIN_DURATION:
            return "That was too short. Hold the keys down while you speak."
        if self.peak < SILENCE_PEAK:
            return ("I only heard silence. Check that your microphone is not muted and that "
                    "the right device is selected (run: run.bat --mic-test).")
        return None


class Recorder:
    def __init__(self, sample_rate: int = 16000, device=None, max_seconds: int = 60):
        self.sample_rate = sample_rate
        self.device = device
        self._max_bytes = max_seconds * sample_rate * 2
        self._chunks: list[bytes] = []
        self._size = 0
        self._lock = threading.Lock()
        self._stream = None
        self.level = 0.0            # perceptual live loudness 0..1 for the UI visualiser
        self.spectrum = [0.0] * 48  # smoothed logarithmic FFT bands for the listening visualiser

    def _on_audio(self, indata, frames, time_info, status):
        if status:
            log.debug("Audio status: %s", status)
        chunk = bytes(indata)
        samples = array.array("h")
        samples.frombytes(chunk[: len(chunk) // 2 * 2])
        if samples:
            # Blend RMS + peak with perceptual compression so normal speech fills ~50-85% of the orb
            rms = math.sqrt(sum(v * v for v in samples) / len(samples)) / 32768.0
            peak = max(abs(v) for v in samples) / 32768.0
            raw_energy = rms * 0.72 + peak * 0.28
            # Noise floor gate below ~0.008 so room hum stays calm
            gated = max(0.0, raw_energy - 0.008) / 0.992
            perceptual = min(1.0, (gated ** 0.52) * 1.45)
        else:
            perceptual = 0.0

        # Fast attack, smooth exponential release
        if perceptual > self.level:
            self.level = self.level * 0.25 + perceptual * 0.75
        else:
            self.level = self.level * 0.74 + perceptual * 0.26

        # Bounded logarithmic FFT spectrum for the 48-bar orb
        try:
            import numpy as np
            values = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
            if values.size >= 64:
                fft = np.abs(np.fft.rfft(values * np.hanning(values.size)))
                edges = np.geomspace(1, max(2, len(fft) - 1), 49).astype(int)
                bands = []
                for a, b in zip(edges[:-1], edges[1:]):
                    mag = float(np.mean(fft[a:max(a + 1, b)])) / (values.size * 95.0)
                    bands.append(min(1.0, max(0.0, mag) ** 0.62))
                self.spectrum = [
                    (v * 0.75 + old * 0.25) if v > old else (old * 0.72 + v * 0.28)
                    for v, old in zip(bands, self.spectrum)
                ]
        except Exception:
            self.spectrum = [
                max(self.level * (0.35 + 0.65 * abs(math.sin(i * 0.31))), old * 0.72)
                for i, old in enumerate(self.spectrum)
            ]

        with self._lock:
            if self._size < self._max_bytes:
                self._chunks.append(chunk)
                self._size += len(chunk)

    def start(self) -> None:
        sd = _sounddevice()
        self._chunks, self._size = [], 0
        try:
            self._stream = sd.RawInputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                device=self.device,
                blocksize=512,
                callback=self._on_audio,
            )
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise AudioError(f"Could not open the microphone: {exc}") from exc

    def stop(self) -> Clip:
        stream, self._stream = self._stream, None
        self.level = 0.0
        self.spectrum = [0.0] * 48
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                log.warning("Error closing audio stream: %s", exc)
        with self._lock:
            return Clip(b"".join(self._chunks), self.sample_rate)