"""UI logic with no window code: runs the agent on a worker thread, turns its events into a
queue the window polls, and turns y/n questions into requests the window must answer."""
import logging
import queue
import re
import threading
import time

from ai.llm import LLMError
from core import stop

log = logging.getLogger(__name__)


_TECHNICAL = re.compile(r"HTTP \d{3}|Traceback|\b\w+(?:Error|Exception)\b|FAILED:|\b0x[0-9A-Fa-f]{4,}|[Ee]rror code")


_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "yes yes", "go ahead", "do it", "yes do it",
        "yes go ahead", "allow", "allow it", "confirm",
        "हाँ", "हां", "जी हाँ", "हाँ करो", "അതെ", "ശരി", "ചെയ്യൂ"}
_NO = {"no", "nope", "cancel", "stop", "don't", "dont", "never",
       "नहीं", "नही", "मत", "रुको", "വേണ്ട", "അല്ല", "നിർത്തൂ"}


_STOP_WORDS = {"stop", "cancel", "stop it", "रुको", "बंद करो", "ruko", "നിർത്തൂ", "നിർത്ത്", "മതി", "nirthu", "mathi"}


def _is_stop(text: str) -> bool:
    words = re.sub(r"(?i)\b(hey|jarvis|please)\b|[.,!?]", " ", text).split()
    return " ".join(words).lower() in _STOP_WORDS


def parse_answer(text: str):
    """True / False for a clear spoken yes or no, otherwise None (never guess a yes)."""
    words = [w for w in re.findall(r"[a-z'\u0900-\u097f\u0d00-\u0d7f]+", text.lower().replace("\u2019", "'")) if w not in ("jarvis", "please")]
    if len(words) <= 6 and _NO.intersection(words):
        return False
    return True if " ".join(words) in _YES else None


def spoken_question(question: str) -> str:
    """Turn "Allow close(window='X')?" into something natural to hear."""
    close = re.match(r"Allow (?:save)?close\(window=['\"](.*)['\"]\)\?$", question)
    typed = re.match(r"Allow type\(text=['\"](.*?)['\"](?:, into=['\"](.*)['\"])?\)\?$", question, re.S)
    if close:
        question = f"Close {close[1]}?"
    elif typed:
        text = typed[1] if len(typed[1]) <= 120 else typed[1][:120] + ", and more"
        question = f"Type {text}" + (f", into {typed[2]}?" if typed[2] else "?")
    return question + " Yes or no?"


class ConfirmRequest:
    def __init__(self, question: str):
        self.question = question
        self.answer = False
        self._event = threading.Event()

    def resolve(self, answer: bool) -> None:
        self.answer = bool(answer)
        self._event.set()

    def wait(self, timeout: float) -> bool:
        return self._event.wait(timeout)


class Controller:
    def __init__(self, agent=None, speaker=None, voice=None, output_monitor=None, speak: bool = True):
        self.agent, self.speaker, self.voice = agent, speaker, voice
        self.output_monitor = output_monitor
        self.speak = bool(speak)
        self.events: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._busy = False
        self._recording = False
        self._last_voice_time = 0.0
        self._pending: ConfirmRequest | None = None
        self._active_run_id = 0
        self._run_lock = threading.Lock()   # one command at a time: they share mouse and history
        self._spoke = False
        self._quiet_told = False
        self._speech_started = 0.0
        self._peak = 0.0
        self._followup = False
        self._session = False            # conversation mode: stay listening until dismissed
        self._session_idle_since = 0.0
        self._manual_stop = False
        self._confirming = False          # a yes/no question is being asked aloud
        self._confirm_listening = False   # ...and the mic is open for the answer
        self.session_started = 0.0
        self.last_heard = ""
        self.last_reply = ""

    # ----- called from the agent's worker thread -----
    def on_event(self, kind: str, text: str) -> None:
        self.events.put((kind, text))

    def confirm(self, question: str) -> bool:
        """Block the worker until the window answers. Emergency stop counts as 'no'."""
        request = ConfirmRequest(question)
        self._pending = request
        self.events.put(("confirm", request))
        if self.voice is not None and hasattr(self.voice, "cancel") and self._vcfg("confirm_by_voice", True):
            try:
                self._ask_aloud(request)
            except Exception as exc:                      # the Yes / No buttons still work
                log.warning("Could not ask by voice: %s", exc)
        while not request.wait(0.05):
            if stop.stop_event.is_set():
                request.resolve(False)
        self._pending = None
        return request.answer

    def _ask_aloud(self, request: ConfirmRequest, wait_sec: float = 8.0, threshold: float = 0.015) -> None:
        """Speak the question and take a spoken yes or no. Tries twice, then leaves it to the buttons."""
        def done():
            return request.wait(0) or stop.stop_event.is_set()

        self._confirming = True
        try:
            for _ in range(2):
                if done():
                    return
                if self.speak and self.speaker is not None:
                    self.speaker.say(spoken_question(request.question), wait=True)
                if done():
                    return
                self.voice.start()
                self._confirm_listening = True
                silence = float(self._vcfg("end_of_speech_silence_seconds", 0.8) or 0.8)
                start = last = time.monotonic()
                spoke = False
                while not done():
                    now = time.monotonic()
                    if self.voice.level >= threshold:
                        spoke, last = True, now
                    if (spoke and now - last >= silence) or (not spoke and now - start >= wait_sec) or now - start >= 15:
                        break
                    time.sleep(0.03)
                self._confirm_listening = False
                if done() or not spoke:
                    self.voice.cancel()
                    continue
                try:
                    text = self.voice.stop_and_transcribe()      # the voice lock applies here too
                except Exception as exc:
                    log.info("Answer not understood: %s", exc)
                    continue
                answer = parse_answer(text)
                if answer is not None:
                    self.events.put(("note", "You said yes." if answer else "You said no."))
                    request.resolve(answer)
                    return
        finally:
            self._confirming = False
            if self._confirm_listening:
                self._confirm_listening = False
                self.voice.cancel()

    # ----- voice session settings -----
    def _vcfg(self, key, default):
        try:
            return self.voice.cfg["voice"].get(key, default)
        except Exception:
            return default

    @property
    def session_active(self) -> bool:
        return self._session

    def end_session(self, announce: bool = True) -> None:
        """Leave conversation mode (back to standby)."""
        was = self._session
        self._session = False
        self._session_idle_since = 0.0
        if was and announce:
            self.events.put(("session", False))

    # ----- called from the window -----
    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def recording(self) -> bool:
        return self._recording or self._confirm_listening

    def _start(self, target, *args) -> bool:
        with self._lock:
            self._active_run_id += 1
            run_id = self._active_run_id
            already_busy = self._busy
            self._busy = True

        if self._pending is not None:
            self._pending.resolve(False)
        self.events.put(("busy", True))
        threading.Thread(
            target=self._guard,
            args=(run_id, already_busy, target, *args),
            daemon=True,
        ).start()
        return True

    def _guard(self, run_id: int, preempted: bool, target, *args) -> None:
        try:
            if preempted:
                self.events.put(("note", "Switching to new instruction..."))
            with self._run_lock:
                if run_id != self._active_run_id:
                    return
                stop.clear()
                target(*args)
        except stop.Stopped:
            if run_id == self._active_run_id:
                self.events.put(("note", "Interrupted for new instruction."))
        except LLMError as exc:
            if run_id == self._active_run_id:
                self.events.put(("error", str(exc)))
                self._explain(exc)
        except Exception as exc:
            known = type(exc).__name__ in ("AudioError", "SttError", "TtsError", "VoiceError")
            if not known:
                log.exception("UI task failed")
            if run_id == self._active_run_id:
                self.events.put(("error", str(exc) if known else f"Unexpected error: {type(exc).__name__}"))
                self._explain(exc)
        finally:
            with self._lock:
                if run_id == self._active_run_id:
                    self._busy = False
                    still_busy = False
                else:
                    still_busy = self._busy
            if not still_busy:
                self.events.put(("busy", False))

    def _explain(self, exc: Exception) -> None:
        """Answer out loud when something fails, so JARVIS never just goes quiet."""
        from ui import account
        low, code, name = str(exc).lower(), getattr(exc, "code", None), account.call_name()
        if code == 429 or "limit" in low:
            why = "the AI limit is used up. Try again shortly, or add another key."
        elif code in (401, 403) or "api key" in low or "key is stored" in low:
            why = "your API key is missing or not working. Please check AI Core."
        elif "could not reach" in low:
            why = "I can't reach the internet right now."
        elif type(exc).__name__ == "VoiceError":
            why = "I couldn't hear you. Please check your microphone."
        else:
            why = "I couldn't get an answer. Please try again."
        message = f"Sorry{', ' + name if name else ''}, {why}"
        self.last_reply = message
        self.events.put(("reply", message))
        if self.speak and self.speaker is not None:
            try:
                self.speaker.say(message, wait=True)
            except Exception as error:
                log.warning("Could not speak: %s", error)

    def submit(self, text: str) -> bool:
        """Submit a text command immediately; if already running, preempt the current run."""
        text = text.strip()
        if not text or self.agent is None:
            return False
        if self._unnamed(text).lower().strip(" .!") in ("stop", "cancel"):
            self.stop()
            return True
        if self._busy:
            stop.request_stop()
            if self.speaker is not None:
                try:
                    self.speaker.stop()
                except Exception:
                    pass
        return self._start(self._run_agent, text)

    def _run_agent(self, text: str) -> None:
        reply = self.agent.run(text)
        if reply and _TECHNICAL.search(reply):
            log.warning("Technical reply replaced: %s", reply)
            reply = "Sorry, that didn't work."
        if getattr(self.agent, "dictating", False) is True:
            self.events.put(("dictate", None))
        if not reply:
            return
        self.last_reply = reply

        if self.speak and self.speaker is not None:
            started = []

            def on_start():
                started.append(True)
                self.events.put(("reply_start", None))

            try:
                self.speaker.say(
                    reply,
                    wait=True,
                    on_start=on_start,
                    on_word=lambda chunk: self.events.put(("reply_word", chunk)),
                )
                # if the audio never started, still put the answer on screen
                self.events.put(("reply_end", None) if started else ("reply", reply))
                return
            except TypeError:
                self.events.put(("reply_start", None))
                self.speaker.say(reply, wait=True)
                for word in reply.split():
                    self.events.put(("reply_word", word + " "))
                self.events.put(("reply_end", None))
                return
            except Exception as exc:
                log.warning("Could not speak: %s", exc)
                self.events.put(("error", "Voice output failed."))

        self.events.put(("reply", reply))

    def voice_toggle(self, followup: bool = False) -> None:
        """First press starts voice mode (preempting active work if needed); second stops & runs."""
        if self.voice is None:
            self.events.put(("error", "Voice input is not available."))
            return
        with self._lock:
            if not self._recording:
                if self._busy:
                    stop.request_stop()
                if self.speaker is not None:
                    try:
                        self.speaker.stop()
                    except Exception:
                        pass
                try:
                    self.voice.start()
                except Exception as exc:
                    self._recording = False
                    self._last_voice_time = 0.0
                    self.events.put(("error", str(exc)))
                    return
                self._recording = True
                self._followup = followup
                self._spoke = False
                self._quiet_told = False
                self._peak = 0.0
                self._last_voice_time = time.monotonic()
                if self._vcfg("conversation_mode", False) and not self._session:
                    self._session = True
                    self.session_started = time.monotonic()
                    self.events.put(("session", True))
                self.events.put(("voice_mode", True))
                self.events.put(("voice", "recording"))
                return

            self._recording = False
            self._last_voice_time = 0.0
            self.events.put(("voice", "idle"))
            manual_stop = self._manual_stop
            self._manual_stop = False
            silent_followup = (self._followup or self._session) and not self._spoke
            if manual_stop and not self._spoke:
                self._session = False           # a deliberate tap with nothing said = dismiss
                self.events.put(("session", False))

        if silent_followup:                 # nothing was said: drop it, no API call
            self._followup = False
            self.voice.cancel()
            self.events.put(("voice_mode", False))
            if self._session and not manual_stop:
                self.events.put(("session", False))
                self._session = False
            return
        self._followup = False
        self._start(self._transcribe_and_run)

    def user_toggle(self) -> None:
        """Hotkey / button press by the person.

        Recording -> send what was said. Replying/working -> barge in and listen.
        Idle inside an open session -> dismiss the session. Otherwise start listening."""
        if self._confirming:                       # answering a question: a tap only cuts the question short
            if self.speaker is not None and self.speaker.is_speaking():
                self.speaker.stop()
            return
        if self._recording:
            self._manual_stop = True
            self.voice_toggle()
            return
        speaking = False
        try:
            speaking = bool(self.speaker is not None and self.speaker.is_speaking())
        except Exception:
            pass
        if self._session and not self._busy and not speaking:
            self.end_session()
            return
        self.events.put(("voice_start", "manual"))       # Right Ctrl / mic button: a voice command begins
        self.voice_toggle()

    def followup_listen(self) -> None:
        """Open the mic for a short follow-up after JARVIS spoke, so no wake word is needed."""
        if self._recording or self._busy or self.voice is None or not hasattr(self.voice, "cancel"):
            return
        if not self._session and not self._vcfg("conversation_mode", False):
            return
        if self.speaker is not None and self.speaker.is_speaking():
            return
        self.voice_toggle(followup=True)

    def check_silence_timeout(self, silence_sec: float = 1.5, threshold: float = 0.015,
                              start_sec: float = 6.0) -> None:
        """End ONE utterance after a pause (so it can be sent), but never end the session on silence.

        silence_sec comes from voice.end_of_speech_silence_seconds. Before anything is said the mic
        simply keeps waiting; only voice.session_idle_timeout_seconds (0 = never) can stand it down.
        """
        if not self._recording:
            return
        silence_sec = float(self._vcfg("end_of_speech_silence_seconds", silence_sec) or silence_sec)
        now = time.monotonic()
        level = self.mic_level()
        self._peak = max(self._peak, level)
        # much quieter than the person's own voice counts as a pause, even with a video playing behind
        if level >= max(threshold, self._peak * 0.45):
            if not self._spoke:
                self._speech_started = now
            self._last_voice_time = now
            self._spoke = True
            if now - self._speech_started < float(self._vcfg("max_command_seconds", 12)):
                return
            log.info("Command reached the length limit; sending it")
            self.voice_toggle()
            return
        if self._spoke:
            if self._last_voice_time > 0.0 and (now - self._last_voice_time) >= silence_sec:
                log.info("End of utterance after %.1fs pause", silence_sec)
                self.voice_toggle()
            return
        if not self._followup and not self._quiet_told and self._last_voice_time > 0.0 and now - self._last_voice_time >= start_sec + 4:
            log.info("Nothing heard after %.0fs", start_sec + 4)
            self._quiet_told = True             # say so once, but keep listening
            self.events.put(("reply", "I can't hear you yet. If you're speaking, check your microphone."))
        idle_limit = float(self._vcfg("session_idle_timeout_seconds", 0) or 0)
        if idle_limit > 0 and self._last_voice_time > 0.0 and (now - self._last_voice_time) >= idle_limit:
            log.info("Standing by after %.0fs without speech", idle_limit)
            self._manual_stop = True
            self.voice_toggle()

    def wake_trigger(self) -> None:
        """Called when 'Hey Jarvis' is detected; enters voice mode immediately."""
        if self._recording or self._confirming:
            return
        if self.speaker is not None:
            try:
                self.speaker.stop()
            except Exception:
                pass
        if self._busy:
            stop.request_stop()
        self.events.put(("wake", True))
        self.voice_toggle()      # followup=False

    def _transcribe_and_run(self) -> None:
        dictating = getattr(self.agent, "dictating", False) is True
        try:
            text = self.voice.stop_and_transcribe()
        except Exception as exc:
            if type(exc).__name__ == "ForeignVoice":          # voice lock: not the owner, so do nothing
                score = getattr(exc, "score", None)
                self.events.put(("note", "Ignored a voice that isn't yours" + (f" ({score:.2f})" if score is not None else "") + "."))
                if self._session:
                    self.events.put(("relisten", None))
                return
            broken = type(exc).__name__ == "SttError" and any(
                w in str(exc).lower() for w in ("key", "limit", "could not reach", "http"))
            if self._session and not broken and type(exc).__name__ in ("VoiceError", "SttError"):
                self.events.put(("relisten", None))      # background noise: quietly keep listening
                return
            if not dictating:
                raise
            text = ""                       # a quiet pause must not end dictation
        if not text and dictating:
            self.events.put(("dictate", None))
            return
        if not text and self._session:
            self.events.put(("relisten", None))
            return
        if not text:
            self.events.put(("error", "I couldn't make out any words. Try again, closer to the microphone."))
            return
        self.events.put(("heard", text))
        self.last_heard = text
        said = self._unnamed(text)
        if _is_stop(said):                       # anything running was already interrupted by the wake word
            self.events.put(("note", "Stopped."))
            if self._session:
                self.events.put(("relisten", None))
            return
        if self._is_sleep_phrase(said):
            self.end_session(announce=False)
            self.events.put(("session", False))
            self.events.put(("note", "Standing by."))
            if self.speak and self.speaker is not None:
                try:
                    self.speaker.say("Standing by.", wait=True)
                except Exception:
                    pass
            return
        self._run_agent(text)

    def _unnamed(self, text: str) -> str:
        """The words without the user's own name for the assistant in front."""
        from ai import naming
        try:
            return naming.strip_address(text, self.voice.cfg)
        except AttributeError:
            return text

    def _is_sleep_phrase(self, text: str) -> bool:
        spoken = "".join(ch if ch.isalnum() or ch in " '" else " " for ch in text.lower()).split()
        spoken = " ".join(spoken).replace("jarvis", "").strip()
        for phrase in self._vcfg("sleep_phrases", []):
            p = str(phrase).lower().replace("jarvis", "").strip()
            if p and (spoken == p or spoken.startswith(p + " ") or spoken.endswith(" " + p)) and len(spoken.split()) <= len(p.split()) + 3:
                return True
        return False

    def stop(self) -> None:
        stop.request_stop()
        if getattr(self.agent, "dictating", False) is True:
            self.agent.dictating = False
        with self._lock:
            self._active_run_id += 1
            self._recording = False
            self._last_voice_time = 0.0
            self._busy = False
            self._session = False
        if self._pending is not None:
            self._pending.resolve(False)
        if self.output_monitor is not None:
            self.output_monitor.stop()
        if self.speaker is not None:
            try:
                self.speaker.stop()
            except Exception:
                pass
        self.events.put(("busy", False))

    def mic_level(self) -> float:
        return float(getattr(self.voice, "level", 0.0) or 0.0) if self.recording else 0.0

    def visual_spectrum(self) -> list[float]:
        if self.recording and self.voice is not None:
            return list(getattr(self.voice, "spectrum", []) or [])
        if self.output_monitor is not None:
            return list(getattr(self.output_monitor, "spectrum", []) or [])
        return []

    def visual_level(self) -> float:
        if self.recording:
            return self.mic_level()
        if self.output_monitor is not None:
            return float(getattr(self.output_monitor, "level", 0.0) or 0.0)
        return 0.0

    def visual_state(self) -> str:
        """What the animated orb should show: listening, thinking, speaking or idle."""
        if self.recording:
            return "listening"
        if self._busy:
            return "thinking"
        if self.speaker is not None:
            try:
                if self.speaker.is_speaking():
                    return "speaking"
            except Exception:
                pass
        if self.output_monitor is not None:
            self.output_monitor.stop()
        return "idle"

    def drain(self) -> list:
        items = []
        while True:
            try:
                items.append(self.events.get_nowait())
            except queue.Empty:
                return items