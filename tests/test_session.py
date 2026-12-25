"""Conversation mode: silence must never end the session; only a spoken phrase or a tap does."""
import copy
import time
import unittest

from core import config as config_mod
from ui import hud
from ui.controller import Controller


class FakeVoice:
    def __init__(self, **voice):
        self.cfg = copy.deepcopy(config_mod.DEFAULTS)
        self.cfg["voice"].update(voice)
        self.level = 0.0
        self.spectrum = [0.1] * 48

    def start(self): pass
    def cancel(self): pass
    def stop_and_transcribe(self): return "what time is it"


class FakeAgent:
    dictating = False
    def run(self, text): return ""


def make(**voice):
    return Controller(agent=FakeAgent(), voice=FakeVoice(**voice), speak=False)


class SessionTests(unittest.TestCase):
    def test_long_silence_does_not_stop_listening(self):
        ctl = make()
        ctl.voice_toggle()
        for waited in (5, 30, 600):
            ctl._last_voice_time = time.monotonic() - waited
            ctl.check_silence_timeout()
            self.assertTrue(ctl.recording, f"stopped after {waited}s of silence")
        self.assertTrue(ctl.session_active)

    def test_pause_after_speech_sends_sentence_but_keeps_session(self):
        ctl = make(end_of_speech_silence_seconds=1.0)
        ctl.voice_toggle()
        ctl.voice.level = 0.5
        ctl.check_silence_timeout()
        ctl.voice.level = 0.0
        ctl._last_voice_time = time.monotonic() - 2
        ctl.check_silence_timeout()
        time.sleep(0.3)
        self.assertFalse(ctl.recording)
        self.assertTrue(ctl.session_active)

    def test_idle_timeout_is_opt_in(self):
        from unittest import mock
        ctl = make(session_idle_timeout_seconds=5)
        with mock.patch("ui.controller.time.monotonic", return_value=500.0):
            ctl.voice_toggle()
            ctl._last_voice_time = 494.0          # 6 seconds of silence on a fixed clock
            ctl.check_silence_timeout()
        self.assertFalse(ctl.recording)
        self.assertFalse(ctl.session_active)

    def test_sleep_phrases(self):
        ctl = make()
        for phrase in ("Stand by", "Jarvis, that's all.", "go to sleep"):
            self.assertTrue(ctl._is_sleep_phrase(phrase), phrase)
        for phrase in ("what's the standby power of a fridge", "open notepad", "that's all wrong, redo it please now"):
            self.assertFalse(ctl._is_sleep_phrase(phrase), phrase)

    def test_tap_with_nothing_said_dismisses(self):
        ctl = make()
        ctl.voice_toggle()
        ctl.user_toggle()
        time.sleep(0.2)
        self.assertFalse(ctl.recording)
        self.assertFalse(ctl.session_active)

    def test_config_accepts_floats_and_rejects_bad_values(self):
        cfg = config_mod._merge(config_mod.DEFAULTS, {"voice": {"end_of_speech_silence_seconds": 2.5}})
        self.assertEqual(cfg["voice"]["end_of_speech_silence_seconds"], 2.5)
        cfg["voice"]["end_of_speech_silence_seconds"] = 99
        self.assertTrue(config_mod.validate(cfg))


class HudTests(unittest.TestCase):
    def test_compose_all_layouts_and_states(self):
        st = hud.HudState()
        st.boot_t0 -= 100
        st.say("YOU", "hello " * 40, hud.WHITE)
        for size in ((170, 48), (110, 36), (70, 30), (40, 12)):
            for state in ("idle", "listening", "thinking", "speaking"):
                st.tick(state, 0.4, [0.3] * 48)
                grid = hud.compose(st, *size)
                self.assertEqual((grid.w, grid.h), size)
                self.assertEqual(len(hud.to_runs(grid)), size[1])


if __name__ == "__main__":
    unittest.main()
