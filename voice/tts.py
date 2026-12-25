import asyncio
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from typing import Callable, List, Optional, Tuple

from voice.output_monitor import OutputMonitor


def clean_for_speech(text: str) -> str:
    """Prepares natural spoken text without code blocks, markdown, or awkward symbols."""
    if not text:
        return ""
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[#*_~>]+", " ", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*[:;]\s*", ", ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def split_for_speech(text: str, short: int = 70, chunk_max: int = 220) -> List[str]:
    """Cut a reply at sentence ends so the first sentence can start playing while the rest is still
    being made. Short replies stay in one piece."""
    text = (text or "").strip()
    if len(text) <= short:
        return [text] if text else []
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", text) if x]
    if len(sentences) < 2:
        return [text]
    chunks, current = [sentences[0]], ""
    for sentence in sentences[1:]:
        if current and len(current) + len(sentence) + 1 > chunk_max:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


VOICES = {                                   # friendly name -> neural voice (all free, no key needed)
    "Andrew - warm, natural man": "en-US-AndrewMultilingualNeural",
    "Brian - relaxed, casual man": "en-US-BrianMultilingualNeural",
    "Ryan - British man": "en-GB-RyanNeural",
    "Thomas - British man, calm": "en-GB-ThomasNeural",
    "Ava - warm woman": "en-US-AvaMultilingualNeural",
    "Emma - bright woman": "en-US-EmmaMultilingualNeural",
    "Jenny - friendly woman": "en-US-JennyNeural",
    "Aria - confident woman": "en-US-AriaNeural",
    "Sonia - British woman": "en-GB-SoniaNeural",
    "Libby - British woman, light": "en-GB-LibbyNeural",
    "Neerja - Indian woman": "en-IN-NeerjaNeural",
    "Natasha - Australian woman": "en-AU-NatashaNeural",
}
FALLBACK_VOICES = ("en-US-AndrewNeural", "en-US-GuyNeural")
_WOMEN = ("Ava", "Emma", "Jenny", "Aria", "Sonia", "Libby", "Neerja", "Natasha")


def _detect_emotion_prosody(text: str, base_rate_pct: int) -> Tuple[str, str, str]:
    """Rate, pitch and volume for one sentence: warmer for greetings, softer and slower for apologies,
    lifted for questions, brisk and bright for good news. Tiny random variation stops it sounding mechanical."""
    lower = text.lower().strip()
    rate, pitch, volume = base_rate_pct, 0, 0
    if any(w in lower for w in ("sorry", "couldn't", "could not", "didn't work", "failed", "unable", "can't")):
        rate, pitch, volume = base_rate_pct - 7, -3, -6            # a little slower, lower and softer
    elif any(w in lower for w in ("hello", "hi ", "hey", "good morning", "good evening", "welcome", "how can i help")):
        rate, pitch = base_rate_pct + 1, 3                          # warm and friendly
    elif lower.endswith("?"):
        rate, pitch = base_rate_pct + 2, 4                          # curious, lifted
    elif lower.endswith("!") or any(w in lower for w in ("great", "awesome", "perfect", "nice", "love")):
        rate, pitch, volume = base_rate_pct + 5, 3, 4               # bright
    elif any(w in lower for w in ("done", "ready", "opened", "playing", "started", "got it", "sure", "okay", "ok.")):
        rate, pitch = base_rate_pct + 4, 1                          # brisk confirmation
    else:
        rate, pitch = base_rate_pct + 2, 0
    wobble = (sum(map(ord, lower)) % 5) - 2                         # -2..+2, steady for the same sentence
    rate, pitch = max(-30, min(35, rate + wobble)), pitch + (wobble // 2)
    return f"{rate:+d}%", f"{pitch:+d}Hz", f"{max(-20, min(15, volume)):+d}%"


def _rate_to_base_pct(rate_val) -> int:
    if isinstance(rate_val, str):
        cleaned = rate_val.replace("%", "").strip()
        try:
            return max(-35, min(40, int(float(cleaned))))
        except Exception:
            return 6
    try:
        num = int(rate_val)
        if -10 <= num <= 10:
            return max(-35, min(40, num * 4 + 4))
        return max(-35, min(40, int((num - 175) * 0.35) + 4))
    except Exception:
        return 6


def voices_for(text: str, chosen: str) -> tuple:
    """Hindi and Malayalam replies need a voice that can read that script."""
    if re.search(r"[\u0d00-\u0d7f]", text):
        pair = ("ml-IN-MidhunNeural", "ml-IN-SobhanaNeural")
        return pair[::-1] if any(n in chosen for n in _WOMEN) else pair
    if re.search(r"[\u0900-\u097f]", text):
        pair = ("hi-IN-MadhurNeural", "hi-IN-SwaraNeural")
        return pair[::-1] if any(n in chosen for n in _WOMEN) else pair
    return (chosen,) + tuple(v for v in FALLBACK_VOICES if v != chosen)


SAPI_TEXT_VAR = "JARVIS_SPEAK_TEXT"


def build_sapi_command() -> list:
    """PowerShell command that speaks the text held in an environment variable."""
    ps_cmd = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Volume = 100; "
        "$s.Rate = 2; "
        f"$s.Speak($env:{SAPI_TEXT_VAR})"
    )
    return ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd]


class VoiceEngine:
    """Low-latency TTS engine that synchronizes text reveal with audio playback."""

    def __init__(
        self,
        monitor: Optional[OutputMonitor] = None,
        voice: str = "en-US-AndrewMultilingualNeural",
        rate: int | str = 4,
    ):
        self.monitor = monitor or OutputMonitor()
        self.voice = voice
        self.base_rate_pct = _rate_to_base_pct(rate)
        self._lock = threading.Lock()
        self._stop_requested = threading.Event()
        self._speaking = threading.Event()

    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def speak(
        self,
        text: str,
        blocking: bool = False,
        on_start: Optional[Callable[[], None]] = None,
        on_word: Optional[Callable[[str], None]] = None,
    ) -> None:
        spoken = clean_for_speech(text)
        if not spoken:
            if on_start:
                on_start()
            return
        self._stop_requested.clear()
        worker = threading.Thread(
            target=self._speak_worker,
            args=(spoken, text, on_start, on_word),
            daemon=True,
        )
        worker.start()
        if blocking:
            worker.join()

    def stop(self) -> None:
        self._stop_requested.set()
        self._speaking.clear()
        self.monitor.stop()

    def _speak_worker(
        self,
        spoken_text: str,
        display_text: str,
        on_start: Optional[Callable[[], None]],
        on_word: Optional[Callable[[str], None]],
    ) -> None:
        """Speak sentence by sentence: the first sentence plays as soon as it is ready while the next
        one is already being made, so a long reply starts talking almost at once."""
        with self._lock:
            if self._stop_requested.is_set():
                return
            chunks = split_for_speech(spoken_text) or [spoken_text]
            ready: "queue.Queue" = queue.Queue(maxsize=2)
            finished = threading.Event()
            started_fired = False

            def _notify_start():
                nonlocal started_fired
                if self._stop_requested.is_set():
                    return
                self._speaking.set()
                self.monitor.start()
                if not started_fired:
                    started_fired = True
                    if on_start:
                        try:
                            on_start()
                        except Exception:
                            pass

            def _produce():
                try:
                    for chunk in chunks:
                        if self._stop_requested.is_set() or finished.is_set():
                            break
                        rate_str, pitch_str, volume_str = _detect_emotion_prosody(chunk, self.base_rate_pct)
                        item = self._synthesize_edge_tts_with_timings(chunk, rate_str, pitch_str, volume_str) + (chunk,)
                        while not finished.is_set():
                            try:
                                ready.put(item, timeout=0.2)
                                break
                            except queue.Full:
                                continue
                        else:
                            self._remove(item[0])
                finally:
                    while True:
                        try:
                            ready.put(None, timeout=0.2)
                            break
                        except queue.Full:
                            if finished.is_set():
                                break

            threading.Thread(target=_produce, daemon=True).start()
            first = True
            try:
                while True:
                    item = ready.get()
                    if item is None:
                        break
                    mp3_path, word_timings, chunk = item
                    if self._stop_requested.is_set():
                        self._remove(mp3_path)
                        continue
                    if not mp3_path:
                        if first:                     # no neural voice available: speak the whole reply with Windows
                            finished.set()
                            _notify_start()
                            if on_word:
                                threading.Thread(target=self._emit_words_in_sync,
                                                 args=(display_text, [], on_word), daemon=True).start()
                            self._fallback_sapi(spoken_text)
                            break
                        continue                      # a later sentence failed: skip it
                    first = False
                    sync_thread = None
                    if on_word:
                        sync_thread = threading.Thread(target=self._emit_words_in_sync,
                                                       args=(chunk, word_timings, on_word), daemon=True)
                    try:
                        self._play_audio_windows(
                            mp3_path,
                            on_audio_ready=lambda st=sync_thread: (
                                _notify_start(),
                                st.start() if (st and not self._stop_requested.is_set()) else None,
                            ),
                            should_stop=self._stop_requested.is_set,
                        )
                    finally:
                        if sync_thread and sync_thread.is_alive():
                            sync_thread.join(timeout=1.2)
                        self._remove(mp3_path)
            finally:
                finished.set()
                self._speaking.clear()
                self.monitor.stop()
                while True:                           # delete any sentence that was made but never played
                    try:
                        left = ready.get_nowait()
                    except queue.Empty:
                        break
                    if left:
                        self._remove(left[0])

    @staticmethod
    def _remove(path: Optional[str]) -> None:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def _emit_words_in_sync(
        self,
        display_text: str,
        word_timings: List[Tuple[float, str]],
        on_word: Callable[[str], None],
    ) -> None:
        """Reveals words in lockstep with audio timestamps (or brisk speech cadence)."""
        t0 = time.perf_counter()
        if word_timings:
            for offset_sec, word in word_timings:
                if self._stop_requested.is_set():
                    break
                wait_for = offset_sec - (time.perf_counter() - t0)
                if wait_for > 0:
                    time.sleep(wait_for)
                try:
                    on_word(word + " ")
                except Exception:
                    pass
        else:
            words = display_text.split()
            for word in words:
                if self._stop_requested.is_set():
                    break
                try:
                    on_word(word + " ")
                except Exception:
                    pass
                delay = 0.30 if word.endswith((".", "!", "?")) else 0.18
                time.sleep(delay)

    def _synthesize_edge_tts_with_timings(
        self, text: str, rate_str: str, pitch_str: str, volume_str: str = "+0%"
    ) -> Tuple[Optional[str], List[Tuple[float, str]]]:
        """Generates MP3 + exact word timestamps (in seconds) from edge-tts. If the chosen voice is not
        available it quietly tries a standard one, so JARVIS is never silent."""
        try:
            import edge_tts
        except ImportError:
            return None, []

        for voice in voices_for(text, self.voice):
            fd, out_path = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)
            timings: List[Tuple[float, str]] = []

            async def _run():
                communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate_str, pitch=pitch_str, volume=volume_str)
                with open(out_path, "wb") as audio_file:
                    async for chunk in communicate.stream():
                        ctype = chunk.get("type")
                        if ctype == "audio":
                            audio_file.write(chunk["data"])
                        elif ctype == "WordBoundary":
                            offset_sec = chunk.get("offset", 0) / 10_000_000.0
                            word_txt = chunk.get("text", "")
                            if word_txt:
                                timings.append((offset_sec, word_txt))

            try:
                asyncio.run(_run())
                if os.path.getsize(out_path) > 0:
                    return out_path, timings
            except Exception:
                pass
            self._remove(out_path)
            if self._stop_requested.is_set():
                break
        return None, []

    @staticmethod
    def _play_mci(file_path: str, on_audio_ready, should_stop) -> bool:
        """Play an mp3 inside this process with the Windows media control interface: no PowerShell to
        start (that alone costs about a second per reply) and it stops the moment Esc is pressed.
        Returns False if Windows could not play the file, so the caller can try something else."""
        try:
            import ctypes
            mci = ctypes.windll.winmm.mciSendStringW
        except Exception:
            return False
        alias = f"jarvis{threading.get_ident() % 100000}{int(time.time() * 1000) % 100000}"

        def send(command: str):
            buf = ctypes.create_unicode_buffer(256)
            code = mci(command, buf, 255, 0)
            return code, buf.value

        code, _ = send(f'open "{file_path}" type mpegvideo alias {alias}')
        if code:
            return False
        try:
            send(f"set {alias} time format milliseconds")
            _, length = send(f"status {alias} length")
            total = int(length or 0)
            code, _ = send(f"play {alias}")
            if code:
                return False
            if on_audio_ready:
                on_audio_ready()
            deadline = time.monotonic() + total / 1000.0 + 3.0
            while time.monotonic() < deadline:
                if should_stop and should_stop():
                    send(f"stop {alias}")
                    break
                code, mode = send(f"status {alias} mode")
                if code or mode not in ("playing", "seeking"):
                    break
                time.sleep(0.03)
            return True
        finally:
            send(f"close {alias}")

    @staticmethod
    def _play_audio_windows(
        file_path: str, on_audio_ready: Optional[Callable[[], None]] = None, should_stop=None
    ) -> None:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".wav":
            try:
                import winsound
                if on_audio_ready:
                    on_audio_ready()
                winsound.PlaySound(file_path, winsound.SND_FILENAME)
                return
            except Exception:
                pass

        if os.name == "nt" and VoiceEngine._play_mci(file_path, on_audio_ready, should_stop):
            return

        ps_cmd = (
            f"Add-Type -AssemblyName presentationCore; "
            f"$p = New-Object System.Windows.Media.MediaPlayer; "
            f"$p.Volume = 1.0; "
            f"$p.Open([Uri]::new('{file_path.replace(chr(92), '/')}')); "
            f"while ($p.NaturalDuration.HasTimeSpan -eq $false) {{ Start-Sleep -Milliseconds 15 }}; "
            f"$p.Play(); "
            f"[Console]::Out.WriteLine('PLAYING'); [Console]::Out.Flush(); "
            f"while ($p.Position -lt $p.NaturalDuration.TimeSpan) {{ Start-Sleep -Milliseconds 35 }}; "
            f"$p.Stop(); $p.Close()"
        )
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.stdout:
            proc.stdout.readline()
        if on_audio_ready:
            on_audio_ready()
        proc.wait()

    def _fallback_sapi(self, text: str) -> None:
        self.monitor.start()
        # The text travels in an environment variable, never inside the PowerShell command, so no
        # quote trick in a reply (curly quotes count as quotes in PowerShell) can run code.
        subprocess.run(
            build_sapi_command(),
            env={**os.environ, SAPI_TEXT_VAR: text},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )


class Speaker:
    """Backward-compatible wrapper with synchronized text-and-speech callbacks."""

    def __init__(
        self,
        rate: int = 185,
        monitor: Optional[OutputMonitor] = None,
        voice: str = "en-US-AndrewMultilingualNeural",
    ):
        self.rate = rate
        self.monitor = monitor or OutputMonitor()
        self.engine = VoiceEngine(monitor=self.monitor, voice=voice, rate=rate)

    def is_speaking(self) -> bool:
        return self.engine.is_speaking()

    def set_voice(self, voice: str) -> None:
        self.engine.voice = voice

    def speak(
        self,
        text: str,
        blocking: bool = False,
        wait: bool = False,
        on_start: Optional[Callable[[], None]] = None,
        on_word: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.engine.speak(
            text,
            blocking=bool(blocking or wait),
            on_start=on_start,
            on_word=on_word,
        )

    def say(
        self,
        text: str,
        blocking: bool = False,
        wait: bool = False,
        on_start: Optional[Callable[[], None]] = None,
        on_word: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.engine.speak(
            text,
            blocking=bool(blocking or wait),
            on_start=on_start,
            on_word=on_word,
        )

    def speak_async(
        self,
        text: str,
        on_start: Optional[Callable[[], None]] = None,
        on_word: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.engine.speak(text, blocking=False, on_start=on_start, on_word=on_word)

    def stop(self) -> None:
        self.engine.stop()

    def set_monitor(self, monitor: OutputMonitor) -> None:
        self.monitor = monitor
        self.engine.monitor = monitor