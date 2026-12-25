import unittest

from ai import indic, quick, slim
from ai.agent import is_youtube
from browser.session import reading_order
from skills.routines_skill import BUILTIN_MODES
from ui.controller import parse_answer
from voice.tts import voices_for
from voice.stt import _wrong_language
from ui.controller import _is_stop


class VoiceFixTests(unittest.TestCase):
    def test_videos_count_left_to_right(self):
        items = [{"n": 4, "top": 400, "left": 0}, {"n": 2, "top": 105, "left": 300},
                 {"n": 1, "top": 100, "left": 0}, {"n": 3, "top": 100, "left": 600}]
        self.assertEqual([i["n"] for i in reading_order(items)], [1, 2, 3, 4])

    def test_search_phrases(self):
        self.assertEqual(quick.parse("type lofi in the search bar"), ("searchbar", "lofi"))
        self.assertEqual(quick.parse("search for lofi on YouTube"), ("ytsearch", "lofi"))
        self.assertEqual(quick.parse("type hello"), ("type", "hello"))

    def test_messages_are_written_not_copied(self):
        self.assertIsNone(quick.open_and_type("Open notepad and type along birthday message"))
        self.assertIsNone(quick.parse("type a long birthday message"))
        self.assertEqual(quick.open_and_type("open notepad and type happy birthday"), ("notepad", "happy birthday"))

    def test_youtube_address(self):
        self.assertTrue(is_youtube("youtube.com"))
        self.assertFalse(is_youtube("music.youtube.com"))

    def test_hindi_and_malayalam(self):
        self.assertTrue(parse_answer("हाँ"))
        self.assertFalse(parse_answer("വേണ്ട"))
        self.assertTrue(voices_for("തുറന്നു", "x")[0].startswith("ml-IN"))
        self.assertTrue(voices_for("खोल दिया", "x")[0].startswith("hi-IN"))

    def test_offline_scroll_and_stop(self):
        self.assertEqual(quick.parse("scroll down"), ("scroll", "page down"))
        self.assertTrue(_is_stop("Hey Jarvis, stop."))
        self.assertFalse(_is_stop("stop dictation"))

    def test_other_languages_are_retried(self):
        self.assertTrue(_wrong_language({"language": "tamil"}, "x"))
        self.assertFalse(_wrong_language({"language": "malayalam"}, "തുറക്കൂ"))

    def test_modes_exist(self):
        self.assertIn("gaming mode", BUILTIN_MODES)



class SavingTests(unittest.TestCase):
    def test_indian_commands_work_offline(self):
        self.assertEqual(indic.to_english("നോട്ട്പാഡ് തുറക്കൂ."), "open notepad")
        self.assertEqual(indic.to_english("नीचे स्क्रॉल करो"), "scroll down")
        self.assertEqual(indic.to_english("play believer"), "play believer")

    def test_only_needed_tools_are_sent(self):
        tools = [{"function": {"name": n}} for n in ("launch", "mouse", "whatsappsend")]
        names = lambda said: [t["function"]["name"] for t in slim.relevant_tools(tools, [{"role": "user", "content": said}])]
        self.assertEqual(names("open my editor"), ["launch"])
        self.assertEqual(names("send a message"), ["launch", "whatsappsend"])



class ProviderTests(unittest.TestCase):
    def test_names_are_normalised(self):
        from core import providers
        self.assertEqual(providers.normalize("Open Router"), "openrouter")
        self.assertEqual(providers.normalize("grok"), "groq")
        self.assertIsNone(providers.normalize("bad name!"))

    def test_add_and_switch_names(self):
        from core import providers
        cfg = {"ai": {}}
        self.assertEqual(providers.add(cfg, "Mistral", "https://api.mistral.ai/v1/chat/completions", "mistral-small"), "mistral")
        self.assertIn("mistral", providers.known(cfg))
        self.assertEqual(providers.entry(cfg, "mistral")["model"], "mistral-small")
        self.assertIn("groq", providers.known(cfg))

    def test_rejects_bad_addresses(self):
        from core import providers
        for url in ("api.example.com", "http://remote.example.com/v1", ""):
            with self.assertRaises(ValueError):
                providers.add({"ai": {}}, "x1", url, "model")
        providers.add({"ai": {}}, "local1", "http://localhost:11434/v1/chat/completions", "qwen3:4b")

    def test_english_only_defaults(self):
        from core import config
        self.assertFalse(config.DEFAULTS["voice"]["multilingual"])
        self.assertEqual(config.DEFAULTS["voice"]["speech_language"], "en")
        self.assertLessEqual(config.DEFAULTS["voice"]["end_of_speech_silence_seconds"], 0.6)


if __name__ == "__main__":
    unittest.main()
