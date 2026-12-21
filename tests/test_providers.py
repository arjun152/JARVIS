import unittest

from ai.llm import build_client, provider_model, set_provider_model, switch_client
from core import config as config_mod
import copy


def cfg():
    return copy.deepcopy(config_mod.DEFAULTS)


class ProviderSwitchTests(unittest.TestCase):
    def test_groq_main_by_default(self):
        c = build_client(cfg())
        self.assertEqual(c.provider, "groq")
        self.assertIn("gemini", [b.provider for b in c.backups])

    def test_gemini_main_makes_groq_a_backup(self):
        conf = cfg(); conf["ai"]["provider"] = "gemini"
        c = build_client(conf)
        self.assertEqual((c.provider, c.key_name), ("gemini", "gemini"))
        names = [b.provider for b in c.backups]
        self.assertEqual(names[0], "groq")
        self.assertNotIn("gemini", names)

    def test_switch_in_place_keeps_same_object(self):
        conf = cfg(); c = build_client(conf)
        ref = c
        conf["ai"]["provider"] = "gemini"
        switch_client(c, conf)
        self.assertIs(ref, c)
        self.assertEqual(c.provider, "gemini")
        conf["ai"]["provider"] = "groq"
        switch_client(c, conf)
        self.assertEqual((c.provider, c.key_name), ("groq", "groq"))

    def test_model_change(self):
        conf = cfg()
        set_provider_model(conf, "gemini", "gemini-x")
        self.assertEqual(provider_model(conf, "gemini"), "gemini-x")
        set_provider_model(conf, "groq", "some/model")
        self.assertEqual(build_client(conf).model, "some/model")
        self.assertEqual(config_mod.validate(conf), [])


if __name__ == "__main__":
    unittest.main()


# ---------------- key slots and voice switching ----------------
from unittest import mock

from ai import quick, switcher
from core import secrets


class FakeKeyring:
    def __init__(self): self.store = {}
    def set_password(self, service, name, value): self.store[name] = value
    def get_password(self, service, name): return self.store.get(name)
    def delete_password(self, service, name): self.store.pop(name)


class SlotTests(unittest.TestCase):
    def setUp(self):
        self.kr = FakeKeyring()
        patches = [mock.patch.object(secrets, "_keyring", lambda: self.kr),
                   mock.patch.object(config_mod, "save", lambda *a, **k: None)]
        for p in patches:
            p.start(); self.addCleanup(p.stop)
        self.cfg = cfg()
        self.client = build_client(self.cfg)
        switcher.bind(self.client, self.cfg)

    def keys(self):
        secrets.set_key("groq", "gsk_" + "a" * 30)
        secrets.set_key("groq~2", "gsk_" + "b" * 30)
        secrets.set_key("gemini", "AIza" + "c" * 30)

    def test_slot_names(self):
        self.assertEqual((secrets.key_name("groq", 1), secrets.key_name("groq", 2)), ("groq", "groq~2"))
        self.keys()
        self.assertEqual(secrets.slots_with_keys("groq"), [1, 2])
        self.assertEqual(secrets.next_free_slot("groq"), 3)

    def test_key_validation_per_slot(self):
        with self.assertRaises(ValueError):
            secrets.set_key("groq~2", "not-a-groq-key")
        with self.assertRaises(ValueError):
            secrets.set_key("gemini~2", "short")

    def test_spoken_switch(self):
        self.keys()
        self.assertEqual(quick.parse("Change to Groq 2."), ("control", ("aiswitch", {"provider": "groq", "slot": 2})))
        ok, msg = switcher.switch("groq", 2)
        self.assertTrue(ok, msg)
        self.assertEqual(self.client.key_name, "groq~2")
        self.assertEqual(self.cfg["ai"]["key_slots"]["groq"], 2)
        ok, _ = switcher.switch("gemini")
        self.assertTrue(ok)
        self.assertEqual((self.client.provider, self.client.key_name), ("gemini", "gemini"))
        self.assertEqual(self.client.backups[0].key_name, "groq~2")      # Groq stays on the slot you chose

    def test_missing_slot_and_missing_provider_key(self):
        secrets.set_key("groq", "gsk_" + "a" * 30)
        ok, msg = switcher.switch("groq", 3)
        self.assertFalse(ok); self.assertIn("slot 3", msg)
        ok, msg = switcher.switch("gemini")
        self.assertFalse(ok); self.assertIn("/key gemini", msg)
        self.assertEqual(self.client.provider, "groq")                   # nothing changed

    def test_next_key_wraps(self):
        self.keys()
        self.assertTrue(switcher.next_key()[0])
        self.assertEqual(self.client.key_name, "groq~2")
        self.assertTrue(switcher.next_key()[0])
        self.assertEqual(self.client.key_name, "groq")

    def test_parse_target_and_homophones(self):
        self.assertEqual(switcher.parse_target("groq 2"), ("groq", 2))
        self.assertEqual(switcher.parse_target("grok two"), ("groq", 2))
        self.assertEqual(switcher.parse_target("groq new"), ("groq", "new"))
        self.assertIsNone(switcher.parse_target("chrome"))
        self.assertEqual(quick.parse("use groq to"), ("control", ("aiswitch", {"provider": "groq", "slot": 2})))
        self.assertIsNone(quick.parse("switch to chrome"))


# ---------------- speech pipeline ----------------
import os
import tempfile
import threading

from voice import tts


class SplitTests(unittest.TestCase):
    def test_short_reply_is_one_piece(self):
        self.assertEqual(tts.split_for_speech("Done. Opened YouTube."), ["Done. Opened YouTube."])

    def test_long_reply_starts_with_one_sentence(self):
        text = "Sure thing. " + "This is a longer explanation sentence that keeps going. " * 6
        chunks = tts.split_for_speech(text)
        self.assertEqual(chunks[0], "Sure thing.")
        self.assertGreater(len(chunks), 1)
        self.assertEqual(" ".join(chunks).split(), text.split())      # nothing lost or reordered
        self.assertTrue(all(len(c) <= 330 for c in chunks[1:]))


class PipelineTests(unittest.TestCase):
    def test_all_sentences_played_in_order_and_files_cleaned(self):
        engine = tts.VoiceEngine()
        made, played, files = [], [], []

        def fake_synth(text, rate, pitch, volume="+0%"):
            made.append(text)
            fd, path = tempfile.mkstemp(suffix=".mp3"); os.close(fd)
            files.append(path)
            return path, [(0.0, text.split()[0])]

        def fake_play(path, on_audio_ready=None, should_stop=None):
            played.append(path)
            if on_audio_ready:
                on_audio_ready()

        text = "First sentence here. " + "Another fairly long sentence goes right here for testing. " * 5
        started, words = [], []
        with mock.patch.object(engine, "_synthesize_edge_tts_with_timings", fake_synth), \
                mock.patch.object(engine, "_play_audio_windows", fake_play):
            engine.speak(text, blocking=True, on_start=lambda: started.append(1), on_word=words.append)
        self.assertEqual(played, files)                                 # same order as made
        self.assertEqual(len(made), len(tts.split_for_speech(tts.clean_for_speech(text))))
        self.assertEqual(started, [1])                                  # "started speaking" fires once
        self.assertTrue(words)
        self.assertFalse(any(os.path.exists(f) for f in files))         # temp files removed
        self.assertFalse(engine.is_speaking())

    def test_stop_halts_later_sentences(self):
        engine = tts.VoiceEngine()
        files, played = [], []

        def fake_synth(text, rate, pitch, volume="+0%"):
            fd, path = tempfile.mkstemp(suffix=".mp3"); os.close(fd); files.append(path)
            return path, []

        def fake_play(path, on_audio_ready=None, should_stop=None):
            played.append(path)
            if on_audio_ready:
                on_audio_ready()
            engine.stop()                                               # user hits Esc during the first sentence

        text = "One. " + "Two is a long enough sentence to be its own piece here. " * 8
        with mock.patch.object(engine, "_synthesize_edge_tts_with_timings", fake_synth), \
                mock.patch.object(engine, "_play_audio_windows", fake_play):
            engine.speak(text, blocking=True)
        self.assertEqual(len(played), 1)
        self.assertFalse(any(os.path.exists(f) for f in files))
