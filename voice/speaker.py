"""Voice lock: JARVIS only acts on YOUR voice.

A small speaker-recognition model (wespeaker ResNet34 through sherpa-onnx, ~26 MB, runs on the CPU in about
0.1 s) turns a clip of speech into a 256-number "voiceprint". During setup you read a few sentences and the
average becomes your profile (only the numbers are saved, never the audio). Afterwards every spoken request is
compared with it; a clip that does not match well enough is ignored.

Fails open: if the model or library is missing, JARVIS keeps answering rather than locking you out."""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from dataclasses import dataclass

from core import paths

log = logging.getLogger(__name__)
MODEL_FILE = "wespeaker_en_voxceleb_resnet34.onnx"
MODEL_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + MODEL_FILE
MIN_MODEL_BYTES = 20_000_000
RATE = 16000
PROMPTS = [
    "The quick brown fox jumps over the lazy dog.",
    "Hey Jarvis, open Chrome and play my favorite song.",
    "What's the weather like today, and what's on my schedule?",
    "Set a timer for ten minutes, then turn the volume down.",
    "Please take a screenshot and tell me what's on my screen.",
]
RECORD_SECONDS = 5.0
UI_REQUEST: dict = {"panel": None}            # a voice command can ask the app window to open the voice panel


def model_path():
    return paths.app_dir() / "models" / MODEL_FILE


def profile_path():
    return paths.app_dir() / "voiceprint.json"


def libraries_ok() -> bool:
    try:
        import numpy  # noqa: F401
        import sherpa_onnx  # noqa: F401
        return True
    except Exception:
        return False


def download_model(on_progress=None) -> None:
    """Fetch the model once (about 26 MB)."""
    target = model_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    with urllib.request.urlopen(urllib.request.Request(MODEL_URL, headers={"User-Agent": "JARVIS"}), timeout=60) as resp, \
            open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            block = resp.read(1 << 16)
            if not block:
                break
            out.write(block)
            done += len(block)
            if on_progress and total:
                on_progress(done / total)
    if tmp.stat().st_size < MIN_MODEL_BYTES:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("The voice model download was incomplete. Try again.")
    tmp.replace(target)


@dataclass
class Verdict:
    ok: bool
    score: float | None = None
    reason: str = ""


def to_float(pcm: bytes, sample_rate: int):
    import numpy as np
    x = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    if sample_rate != RATE and x.size:
        x = np.interp(np.linspace(0, x.size - 1, int(x.size * RATE / sample_rate)), np.arange(x.size), x).astype(np.float32)
    return x


class SpeakerGate:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._extractor = None
        self._profile = None
        self._updates = 0
        self._loaded_profile = False

    # ---- state
    @property
    def settings(self) -> dict:
        return self.cfg.setdefault("speaker", {})

    def model_ready(self) -> bool:
        return model_path().exists() and model_path().stat().st_size >= MIN_MODEL_BYTES

    def enrolled(self) -> bool:
        return self.profile() is not None

    def active(self) -> bool:
        """True when the lock is switched on and a voice is set up. If it then can't check, it refuses."""
        return bool(self.settings.get("enabled")) and self.enrolled()

    def profile(self):
        if not self._loaded_profile:
            self._loaded_profile = True
            try:
                import numpy as np
                data = json.loads(profile_path().read_text(encoding="utf-8"))
                self._profile = np.asarray(data["embedding"], dtype=np.float32)
            except Exception:
                self._profile = None
        return self._profile

    # ---- embeddings
    def _extract(self):
        if self._extractor is None:
            import sherpa_onnx
            conf = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model_path()), num_threads=2, debug=False, provider="cpu")
            self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(conf)
        return self._extractor

    def embed(self, pcm: bytes, sample_rate: int = RATE):
        import numpy as np
        wave = to_float(pcm, sample_rate)
        with self._lock:
            ex = self._extract()
            stream = ex.create_stream()
            stream.accept_waveform(sample_rate=RATE, waveform=wave)
            stream.input_finished()
            vec = np.asarray(ex.compute(stream), dtype=np.float32)
        return vec / (np.linalg.norm(vec) + 1e-9)

    def preload(self) -> None:
        try:
            if self.model_ready() and libraries_ok():
                import numpy as np
                self.embed((np.zeros(RATE, dtype=np.int16)).tobytes())
        except Exception as exc:
            log.warning("Voice lock could not warm up: %s", exc)

    # ---- enrolment
    def enroll(self, clips: list[bytes], sample_rate: int = RATE) -> dict:
        import numpy as np
        if len(clips) < 3:
            raise ValueError("Need at least 3 recordings.")
        vecs = [self.embed(c, sample_rate) for c in clips]
        mean = np.mean(vecs, axis=0)
        mean /= np.linalg.norm(mean) + 1e-9
        loo = []                                           # each clip against the average of the OTHERS
        for i, v in enumerate(vecs):
            others = np.mean([w for j, w in enumerate(vecs) if j != i], axis=0)
            loo.append(float(v @ (others / (np.linalg.norm(others) + 1e-9))))
        threshold = max(0.35, min(0.55, min(loo) - 0.12))
        profile_path().parent.mkdir(parents=True, exist_ok=True)
        profile_path().write_text(json.dumps({"version": 1, "embedding": [float(x) for x in mean], "samples": len(clips),
                                              "created": time.strftime("%Y-%m-%d %H:%M"), "loo_min": min(loo)}), encoding="utf-8")
        self._profile, self._loaded_profile = mean, True
        self.settings.update({"enabled": True, "threshold": round(threshold, 2)})
        return {"threshold": round(threshold, 2), "consistency": round(min(loo), 2)}

    def clear(self) -> None:
        profile_path().unlink(missing_ok=True)
        self._profile, self._loaded_profile = None, True
        self.settings["enabled"] = False

    # ---- the check
    def check(self, pcm: bytes, sample_rate: int = RATE, relaxed: bool = False) -> Verdict:
        """Is this clip your voice? With the lock on, anything that can't be confirmed is refused."""
        if not self.active():
            return Verdict(True, None, "lock off")
        if not (self.model_ready() and libraries_ok()):
            return Verdict(False, None, "lock unavailable")
        seconds = len(pcm) / 2 / sample_rate
        if seconds < float(self.settings.get("min_seconds", 0.5)):
            return Verdict(False, None, "too short to judge")
        try:
            vec = self.embed(pcm, sample_rate)
            score = float(vec @ self.profile())
        except Exception as exc:
            log.warning("Voice lock check failed (%s); refusing", exc)
            return Verdict(False, None, "error")
        bar = max(0.55, float(self.settings.get("threshold", 0.55)))        # strict: never easier than this
        ok = score >= bar
        if ok and self.settings.get("adapt", False) and score >= bar + 0.15 and not relaxed:
            self._adapt(vec)
        return Verdict(ok, score, "match" if ok else "different voice")

    def _adapt(self, new) -> None:
        """Very slowly follow small changes in your voice and microphone (reuses the voiceprint already computed)."""
        try:
            import numpy as np
            mixed = 0.96 * self._profile + 0.04 * new
            self._profile = mixed / (np.linalg.norm(mixed) + 1e-9)
            self._updates += 1
            if self._updates % 8 == 0:
                data = json.loads(profile_path().read_text(encoding="utf-8"))
                data["embedding"] = [float(x) for x in self._profile]
                profile_path().write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass


_gate: SpeakerGate | None = None


def get_gate(cfg: dict) -> SpeakerGate:
    global _gate
    if _gate is None or _gate.cfg is not cfg:
        _gate = SpeakerGate(cfg)
    return _gate


class Enrollment:
    """The guided set-up: read five sentences, five seconds each."""

    def __init__(self, gate: SpeakerGate, cfg: dict):
        self.gate, self.cfg = gate, cfg
        self.active = False
        self.step = 0
        self.level = 0.0
        self.recording = False
        self.message = ""
        self.result: dict | None = None
        self._clips: list[bytes] = []

    @property
    def prompt(self) -> str:
        return PROMPTS[self.step] if self.active and self.step < len(PROMPTS) else ""

    def start(self) -> None:
        self.active, self.step, self.result, self._clips = True, 0, None, []
        self.message = "Read the sentence out loud, then press Record."

    def cancel(self) -> None:
        self.active, self.recording = False, False

    def record(self) -> None:
        """Record one sentence (blocks for a few seconds; run it in a thread)."""
        if not self.active or self.recording:
            return
        from voice.recorder import Recorder, parse_device
        voice = self.cfg["voice"]
        self.recording, self.message = True, "Listening... read the sentence now."
        try:
            rec = Recorder(voice["sample_rate"], parse_device(voice["input_device"]))
            rec.start()
            end = time.monotonic() + RECORD_SECONDS
            while time.monotonic() < end:
                self.level = float(getattr(rec, "level", 0.0) or 0.0)
                time.sleep(0.05)
            clip = rec.stop()
            self.level = 0.0
            problem = clip.problem()
            if problem:
                self.message = f"{problem} Try that one again."
                return
            self._clips.append(clip.pcm)
            self._sample_rate = clip.sample_rate
            self.step += 1
            if self.step >= len(PROMPTS):
                self.result = self.gate.enroll(self._clips, self._sample_rate)
                self.message = "Done. JARVIS will now only answer to your voice."
                self.active = False
            else:
                self.message = "Got it. Next sentence."
        except Exception as exc:
            self.message = f"That didn't work: {exc}"
        finally:
            self.recording = False
