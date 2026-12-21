"""Push-to-talk listening loop: hold the hotkey (or use Enter mode), speak, release."""
import logging
import time

from voice import stt, tts
from voice.recorder import AudioError, Recorder, parse_device

log = logging.getLogger(__name__)


def _keyboard():
    try:
        import keyboard
        return keyboard
    except ImportError as exc:
        raise AudioError("The 'keyboard' package is missing. Run: .venv\\Scripts\\pip install -r requirements.txt") from exc


def _capture_hotkey(recorder: Recorder, hotkey: str, speaker):
    kb = _keyboard()
    while not kb.is_pressed(hotkey):
        time.sleep(0.03)
    if speaker is not None and speaker.is_speaking():
        speaker.stop()                      # pressing the hotkey interrupts JARVIS
        print("(interrupted)")
    print("Listening... (release to finish)")
    recorder.start()
    while kb.is_pressed(hotkey):
        time.sleep(0.02)
    return recorder.stop()


def _capture_enter(recorder: Recorder, speaker):
    input("Press Enter to start recording... ")
    if speaker is not None:
        speaker.stop()
    recorder.start()
    input("Recording... press Enter to stop. ")
    return recorder.stop()


def run_listen_loop(cfg: dict, use_hotkey: bool = True) -> None:
    voice = cfg["voice"]
    recorder = Recorder(voice["sample_rate"], parse_device(voice["input_device"]))
    speaker = tts.Speaker(voice["tts_rate"]) if voice["speak_responses"] else None
    hotkey = voice["push_to_talk_hotkey"]
    if use_hotkey:
        print(f"Hold {hotkey.upper()} and speak. Press Ctrl+C in this window to quit.")
    while True:
        clip = _capture_hotkey(recorder, hotkey, speaker) if use_hotkey else _capture_enter(recorder, speaker)
        print(f"Captured {clip.duration:.1f}s, peak level {clip.peak}/32768")
        problem = clip.problem()
        if problem:
            print(problem)
            continue
        print("Transcribing...")
        try:
            text = stt.transcribe(clip.to_wav(), cfg)
        except stt.SttError as exc:
            print(f"Error: {exc}")
            continue
        if not text:
            print("I couldn't make out any words. Try again, a little closer to the microphone.")
            continue
        print(f"You said: {text}")
        if speaker is not None:
            try:
                speaker.say(f"You said: {text}", wait=False)
            except tts.TtsError as exc:
                print(f"(Could not speak: {exc})")
