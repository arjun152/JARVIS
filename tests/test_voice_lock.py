import copy
import os
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from core import config as config_mod
from ui import voice_input
from voice import speaker, tts
from voice.recorder import Clip

RATE = 16000


def pcm(seconds=1.5, amp=8000, freq=200):
    t = np.arange(int(RATE * seconds)) / RATE
    return (np.sin(2 * np.pi * freq * t) * amp).astype(np.int16).tobytes()


class FakeGate(speaker.SpeakerGate):
    """Uses made-up 'voiceprints' so the decision logic can be tested without the model."""
    def __init__(self, cfg, vecs):
        super().__init__(cfg)
        self._vecs = vecs
        self._profile, self._loaded_profile = np.array([1.0, 0, 0], dtype=np.float32), True
    def model_ready(self): return True
    def embed(self, pcm_bytes, sample_rate=RATE): return self._vecs.pop(0)


def cfg_on(threshold=0.45):
    c = copy.deepcopy(config_mod.DEFAULTS)
    c["speaker"].update(enabled=True, threshold=threshold, adapt=True)
    return c


class GateTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(speaker, "libraries_ok", lambda: True)
        p.start(); self.addCleanup(p.stop)

    def test_owner_passes_and_stranger_is_refused(self):
        gate = FakeGate(cfg_on(), [np.array([0.9, 0.43, 0], dtype=np.float32), np.array([0.2, 0.98, 0], dtype=np.float32)])
        self.assertTrue(gate.check(pcm()).ok)
        verdict = gate.check(pcm())
        self.assertFalse(verdict.ok)
        self.assertLess(verdict.score, 0.45)

    def test_lock_off_or_not_enrolled_lets_everything_through(self):
        c = cfg_on(); c["speaker"]["enabled"] = False
        self.assertTrue(FakeGate(c, [np.array([0, 1, 0], dtype=np.float32)]).check(pcm()).ok)

    def test_very_short_clips_are_refused(self):
        self.assertFalse(FakeGate(cfg_on(), [np.array([0, 1, 0], dtype=np.float32)]).check(pcm(0.3)).ok)

    def test_short_clips_get_no_lower_bar(self):
        borderline = np.array([0.4, 0.917, 0], dtype=np.float32)       # score 0.40: under 0.45
        self.assertFalse(FakeGate(cfg_on(), [borderline]).check(pcm(1.5)).ok)
        self.assertFalse(FakeGate(cfg_on(), [borderline]).check(pcm(0.8)).ok)

    def test_errors_fail_closed(self):
        gate = FakeGate(cfg_on(), [])
        self.assertFalse(gate.check(pcm()).ok)                           # embed() raises IndexError -> refused

    def test_slow_adaptation_only_for_confident_matches(self):
        gate = FakeGate(cfg_on(), [np.array([0.99, 0.14, 0], dtype=np.float32)] * 3)
        before = gate._profile.copy()
        gate.check(pcm())
        self.assertFalse(np.allclose(before, gate._profile))
        weak = FakeGate(cfg_on(), [np.array([0.6, 0.8, 0], dtype=np.float32)])        # passes (0.60) but not by much
        kept = weak._profile.copy()
        self.assertTrue(weak.check(pcm()).ok)
        self.assertTrue(np.allclose(kept, weak._profile))
        self.assertAlmostEqual(float(np.linalg.norm(gate._profile)), 1.0, places=3)


class RealModelTests(unittest.TestCase):
    """Runs the real network when the model file is present (set JARVIS_TEST_MODEL)."""
    @unittest.skipUnless(os.environ.get("JARVIS_TEST_MODEL") and speaker.libraries_ok(), "model not available")
    def test_same_clip_matches_itself_and_enrolment_sets_a_sane_bar(self):
        folder = Path(os.environ["JARVIS_TEST_MODEL"])
        with mock.patch.object(speaker, "model_path", lambda: folder / speaker.MODEL_FILE), \
             mock.patch.object(speaker, "profile_path", lambda: folder / "test_profile.json"):
            gate = speaker.SpeakerGate(copy.deepcopy(config_mod.DEFAULTS))
            clips = [pcm(3, freq=f) for f in (180, 185, 190, 195, 200)]
            result = gate.enroll(clips)
            self.assertTrue(0.35 <= result["threshold"] <= 0.55)
            self.assertTrue(gate.active())
            self.assertTrue(gate.check(clips[0]).ok)
            (folder / "test_profile.json").unlink(missing_ok=True)


class VoiceInputTests(unittest.TestCase):
    def make(self, ok, score):
        cfg = copy.deepcopy(config_mod.DEFAULTS)
        vi = voice_input.VoiceInput(cfg)
        rec = mock.Mock(); rec.stop.return_value = Clip(pcm(2.0), RATE)
        vi._recorder = rec
        gate = mock.Mock(); gate.active.return_value = True
        gate.check.return_value = speaker.Verdict(ok, score, "")
        return vi, gate

    def test_stranger_is_dropped_but_owner_is_transcribed(self):
        for ok, score in ((False, 0.2), (True, 0.8)):
            vi, gate = self.make(ok, score)
            with mock.patch.object(speaker, "get_gate", lambda c: gate), mock.patch.object(voice_input.stt, "transcribe", lambda w, c: "open youtube"):
                if ok:
                    self.assertEqual(vi.stop_and_transcribe(), "open youtube")
                else:
                    with self.assertRaises(voice_input.ForeignVoice) as ctx:
                        vi.stop_and_transcribe()
                    self.assertAlmostEqual(ctx.exception.score, 0.2)


class SpeedAndVoiceTests(unittest.TestCase):
    def test_trimmed_clip_is_shorter_and_keeps_the_speech(self):
        quiet = np.zeros(RATE, dtype=np.int16).tobytes()
        clip = Clip(quiet + pcm(1.0) + quiet, RATE)
        trimmed = clip.trimmed()
        self.assertLess(trimmed.duration, clip.duration - 1.2)
        self.assertGreater(trimmed.duration, 1.0)

    def test_pure_silence_is_left_alone(self):
        clip = Clip(np.zeros(RATE * 2, dtype=np.int16).tobytes(), RATE)
        self.assertEqual(clip.trimmed().duration, clip.duration)

    def test_emotion_sounds_different(self):
        sorry = tts._detect_emotion_prosody("Sorry, that didn't work.", 4)
        hello = tts._detect_emotion_prosody("Hello, how can I help?", 4)
        done = tts._detect_emotion_prosody("Done.", 4)
        self.assertLess(int(sorry[0][:-1]), int(done[0][:-1]))           # apology is slower than a quick confirmation
        self.assertLess(int(sorry[1][:-2]), int(hello[1][:-2]))          # and lower in pitch than a greeting
        self.assertLess(int(sorry[2][:-1]), 0)                           # and softer
        for value in (sorry, hello, done):
            self.assertRegex(value[0], r"^[+-]\d+%$"); self.assertRegex(value[1], r"^[+-]\d+Hz$"); self.assertRegex(value[2], r"^[+-]\d+%$")
        self.assertEqual(tts._detect_emotion_prosody("Done.", 4), done)  # same sentence, same delivery

    def test_first_sentence_starts_sooner(self):
        parts = tts.split_for_speech("Opened YouTube for you and started the song. I also turned the volume down a little.")
        self.assertEqual(len(parts), 2)

    def test_defaults_are_faster_and_human(self):
        d = config_mod.DEFAULTS
        self.assertLessEqual(d["voice"]["end_of_speech_silence_seconds"], 0.8)
        self.assertIn("Multilingual", d["voice"]["tts_voice"])
        self.assertEqual(config_mod.validate(copy.deepcopy(d)), [])

    def test_replies_are_told_to_be_short(self):
        from ai import agent
        self.assertIn("SHORT", agent.SYSTEM_PROMPT)
        self.assertNotIn("one or two clear, friendly plain sentences", agent.SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()


class ShortcutTests(unittest.TestCase):
    def test_script_points_at_the_app_and_the_icon(self):
        from core import shortcut
        root = Path("C:/jarvis/jarvis")
        text = shortcut.script(root, "C:/jarvis/jarvis/.venv/Scripts/python.exe")
        self.assertIn("--app", text)
        self.assertIn("jarvis_inverted.ico", text)
        self.assertIn("GetFolderPath('Desktop')", text)
        self.assertIn("GetFolderPath('Programs')", text)

    def test_quotes_in_paths_cannot_break_the_script(self):
        from core import shortcut
        self.assertEqual(shortcut._ps("O'Brien"), "'O''Brien'")

    def test_not_windows_is_a_clean_message(self):
        from core import shortcut
        with mock.patch.object(shortcut.os, "name", "posix"):
            ok, message = shortcut.ensure()
        self.assertFalse(ok); self.assertIn("Windows", message)
