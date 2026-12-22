"""Speech-to-text. Cloud engine = Groq's hosted Whisper (standard library only)."""
import io
import json
import logging
import threading
import time
import urllib.error
import urllib.request
import uuid

from core import secrets

log = logging.getLogger(__name__)

_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
# A hint that makes Whisper spell our vocabulary correctly.
_VOCAB_HINT = "JARVIS, Chrome, YouTube, Notepad, Windows, Python."


class SttError(RuntimeError):
    """Speech recognition failed; the message is safe to show the user."""


def build_multipart(fields: dict, file_field: str, filename: str,
                    file_bytes: bytes, file_type: str) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
                  f'filename="{filename}"\r\nContent-Type: {file_type}\r\n\r\n').encode())
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


_model = None
_model_lock = threading.Lock()


def offline_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _load_model(cfg: dict):
    """Load the local Whisper model once (about 75 MB for tiny.en; runs on the CPU, int8)."""
    global _model
    with _model_lock:
        if _model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise SttError("Offline speech needs faster-whisper. Run install_offline_stt.bat once.") from exc
            _model = WhisperModel(cfg["voice"].get("speech_model", "tiny.en"), device="cpu",
                                  compute_type="int8", cpu_threads=2)
        return _model


def preload(cfg: dict) -> None:
    """Warm up the offline model in the background so the first command is not slow."""
    if offline_available():                  # also warms the spare model used when the internet is down
        try:
            _load_model(cfg)
        except Exception as exc:
            log.warning("Could not preload the offline speech model: %s", exc)


def _transcribe_offline(wav_bytes: bytes, cfg: dict) -> str:
    model = _load_model(cfg)
    language = cfg["general"]["language"]
    segments, _ = model.transcribe(io.BytesIO(wav_bytes), language=language, beam_size=1, vad_filter=True,
                                   condition_on_previous_text=False, initial_prompt=_VOCAB_HINT)
    return " ".join(seg.text.strip() for seg in segments).strip()


def transcribe(wav_bytes: bytes, cfg: dict, sleep=time.sleep) -> str:
    voice = cfg["voice"]
    engine = voice["stt_engine"]
    if engine == "auto":
        engine = "offline" if offline_available() else "cloud"
    if engine == "offline":
        try:
            return _transcribe_offline(wav_bytes, cfg)
        except SttError:
            if voice["stt_engine"] == "offline":
                raise
        except Exception as exc:
            log.warning("Offline speech failed (%s)", exc)
            if voice["stt_engine"] == "offline":
                raise SttError(f"Offline speech recognition failed: {exc}") from exc
        # 'auto' falls through to the cloud engine
    try:
        return _transcribe_cloud(wav_bytes, cfg, sleep)
    except SttError as exc:
        # The internet is down or Groq is limiting us: use the offline model if it is installed.
        if voice["stt_engine"] != "offline" and offline_available() and _is_connectivity(exc):
            log.warning("Cloud speech failed (%s); using offline speech instead", exc)
            try:
                return _transcribe_offline(wav_bytes, cfg)
            except Exception as offline_error:
                log.warning("Offline speech also failed (%s)", offline_error)
                raise exc from offline_error
        raise


def _is_connectivity(exc: SttError) -> bool:
    text = str(exc).lower()
    return any(w in text for w in ("could not reach", "limit reached", "no groq api key", "failed after", "http 5"))


def _transcribe_cloud(wav_bytes: bytes, cfg: dict, sleep=time.sleep) -> str:
    voice = cfg["voice"]
    key = secrets.get_active_key("groq")
    if not key:
        raise SttError("No Groq API key stored. Run: run.bat --set-key groq")

    fields = {"model": voice["stt_model"], "language": cfg["general"]["language"],
              "response_format": "json", "temperature": "0", "prompt": _VOCAB_HINT}
    body, content_type = build_multipart(fields, "file", "speech.wav", wav_bytes, "audio/wav")
    request = urllib.request.Request(_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": content_type,
        "User-Agent": "JARVIS/0.2", "Accept": "application/json"})

    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read().decode("utf-8"))
            return str(data.get("text", "")).strip()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code in (401, 403):
                raise SttError("Groq rejected the API key. Re-enter it with --set-key groq.") from exc
            if exc.code == 429:
                raise SttError("Groq free-tier limit reached. Wait a minute and try again.") from exc
            if exc.code >= 500 and attempt < 3:
                log.warning("Groq server error %s, retrying", exc.code)
                sleep(2)
                continue
            raise SttError(f"Speech recognition failed (HTTP {exc.code}): {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < 3:
                log.warning("Network problem (%s), retrying", exc)
                sleep(2)
                continue
            raise SttError("Could not reach Groq. Check your internet connection.") from exc
    raise SttError("Speech recognition failed after 3 attempts.")