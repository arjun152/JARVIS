"""Speech-to-text. Cloud engine = Groq's hosted Whisper (standard library only)."""
import io
import json
import logging
import re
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
_model_name = None
_model_lock = threading.Lock()


def offline_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def _load_model(cfg: dict):
    """Load the local Whisper model once (about 75 MB for tiny.en; runs on the CPU, int8)."""
    global _model, _model_name
    name = cfg["voice"].get("speech_model", "tiny.en")
    if cfg["voice"].get("multilingual"):
        name = name.removesuffix(".en")            # ".en" models understand English only
    with _model_lock:
        if _model is None or _model_name != name:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise SttError("Offline speech needs faster-whisper. Run install_offline_stt.bat once.") from exc
            try:
                _model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=2)
                _model_name = name
            except Exception:
                if _model is None:                   # not downloaded and offline: English is better than nothing
                    _model = WhisperModel("tiny.en", device="cpu", compute_type="int8", cpu_threads=2)
                    _model_name = "tiny.en"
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
    if cfg["voice"].get("multilingual") and not str(_model_name or "").endswith(".en"):
        language = cfg["voice"].get("speech_language") or None
    segments, _ = model.transcribe(io.BytesIO(wav_bytes), language=language, beam_size=1, vad_filter=True,
                                   condition_on_previous_text=False, initial_prompt=_VOCAB_HINT)
    return " ".join(seg.text.strip() for seg in segments).strip()


# Whisper tends to invent these when it only hears silence or background noise.
_PHANTOMS = {"thank you", "thank you very much", "thanks for watching",
             "thank you for watching", "you"}


def transcribe(wav_bytes: bytes, cfg: dict, sleep=time.sleep) -> str:
    text = _recognise(wav_bytes, cfg, sleep)
    if text.lower().strip(" .!,") in _PHANTOMS:
        log.info("Ignoring likely noise transcript: %r", text)
        return ""
    return text


def _recognise(wav_bytes: bytes, cfg: dict, sleep=time.sleep) -> str:
    voice = cfg["voice"]
    engine = voice["stt_engine"]
    if engine == "auto":
        engine = "offline" if offline_available() and not voice.get("multilingual") else "cloud"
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


def _wrong_language(data: dict, text: str) -> bool:
    """True if Whisper heard something other than English, Hindi or Malayalam."""
    heard = str(data.get("language", "")).lower()
    other_script = re.search(r"[\u0980-\u0cff\u0d80-\u0dff\u0600-\u06ff]", text)
    return bool(other_script) or heard not in ("", "english", "hindi", "malayalam", "en", "hi", "ml")


def _transcribe_cloud(wav_bytes: bytes, cfg: dict, sleep=time.sleep) -> str:
    voice = cfg["voice"]
    names = [secrets.key_name("groq", n) for n in secrets.slots_with_keys("groq")]
    names.sort(key=lambda n: n != secrets.active_name("groq"))
    keys = [secrets.get_key(n) for n in names] or [secrets.get_active_key("groq")]
    key = keys[0]
    if not key:
        raise SttError("No Groq API key stored. Run: run.bat --set-key groq")

    fields = {"model": voice["stt_model"], "language": cfg["general"]["language"],
              "response_format": "json", "temperature": "0", "prompt": _VOCAB_HINT}
    if voice.get("multilingual"):            # let Whisper detect the language; the full model is better at Indian ones
        fields = {"model": "whisper-large-v3", "response_format": "verbose_json", "temperature": "0"}
        if voice.get("speech_language"):
            fields["language"] = voice["speech_language"]
    body, content_type = build_multipart(fields, "file", "speech.wav", wav_bytes, "audio/wav")
    request = urllib.request.Request(_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": content_type,
        "User-Agent": "JARVIS/0.2", "Accept": "application/json"})

    attempt, spare = 1, keys[1:]
    while attempt <= 3:
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.loads(response.read().decode("utf-8"))
            text = str(data.get("text", "")).strip()
            if voice.get("multilingual") and not voice.get("speech_language") and _wrong_language(data, text):
                # Malayalam is often mistaken for Tamil, Kannada or Telugu: listen again as Malayalam
                again = {**cfg, "voice": {**voice, "speech_language": "ml"}}
                return _transcribe_cloud(wav_bytes, again, sleep)
            return text
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if exc.code in (401, 403, 429) and spare:       # this key is refused or used up: next one, no wait
                request.add_header("Authorization", f"Bearer {spare.pop(0)}")
                continue
            if exc.code in (401, 403):
                raise SttError("Groq rejected the API key. Re-enter it with --set-key groq.") from exc
            if exc.code == 429:
                raise SttError("Groq free-tier limit reached. Wait a minute and try again.") from exc
            if exc.code >= 500 and attempt < 3:
                log.warning("Groq server error %s, retrying", exc.code)
                sleep(0.5)
                attempt += 1
                continue
            raise SttError(f"Speech recognition failed (HTTP {exc.code}): {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < 3:
                log.warning("Network problem (%s), retrying", exc)
                sleep(0.5)
                attempt += 1
                continue
            raise SttError("Could not reach Groq. Check your internet connection.") from exc
    raise SttError("Speech recognition failed after 3 attempts.")
