"""Click-to-talk microphone input: start recording, then stop and transcribe."""
import threading

from voice import speaker, stt
from voice.recorder import Recorder, parse_device


class VoiceError(RuntimeError):
    pass


class ForeignVoice(VoiceError):
    """The speech was not the owner's voice (voice lock)."""

    def __init__(self, score):
        super().__init__("That wasn't your voice.")
        self.score = score


class VoiceInput:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._recorder = None
        self.last_score = None

    def start(self) -> None:
        if self._recorder is not None:
            try:
                self._recorder.stop()
            except Exception:
                pass
            self._recorder = None

        voice = self.cfg["voice"]
        recorder = Recorder(voice["sample_rate"], parse_device(voice["input_device"]))
        recorder.start()
        self._recorder = recorder

    @property
    def level(self) -> float:
        return float(getattr(self._recorder, "level", 0.0) or 0.0) if self._recorder is not None else 0.0

    def cancel(self) -> None:
        """Stop recording and throw the audio away (no transcription, no API call)."""
        recorder, self._recorder = self._recorder, None
        if recorder is not None:
            try:
                recorder.stop()
            except Exception:
                pass

    def stop_and_transcribe(self) -> str:
        recorder = self._recorder
        self._recorder = None
        if recorder is None:
            raise VoiceError("No active recording to transcribe.")
        clip = recorder.stop()
        problem = clip.problem()
        if problem:
            raise VoiceError(problem)
        fast = clip.trimmed()                      # no silence either side: faster upload and recognition
        gate = speaker.get_gate(self.cfg)
        box: dict = {}
        checker = None
        if gate.active():                          # voice lock: check who is speaking while the words are recognised
            checker = threading.Thread(target=lambda: box.update(v=gate.check(fast.pcm, fast.sample_rate)), daemon=True)
            checker.start()
        try:
            text = stt.transcribe(fast.to_wav(), self.cfg)
        finally:
            if checker is not None:
                checker.join(8)
        verdict = box.get("v")
        self.last_score = verdict.score if verdict else None
        if checker is not None and (verdict is None or not verdict.ok):     # no answer in time = refused
            raise ForeignVoice(verdict.score if verdict else None)
        return text
