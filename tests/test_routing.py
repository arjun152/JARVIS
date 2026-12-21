"""Which Chrome opens: the user's own (look at a page) or the JARVIS one (read, click, type)."""
import tempfile
import unittest
from pathlib import Path

from ai import quick
from automation import actions
from core import config
from skills import whatsapp_skill


class RoutingTests(unittest.TestCase):
    def setUp(self):
        cfg = config.load(Path(tempfile.mkdtemp()) / "c.json")
        actions.build_registry(cfg)                    # sets up the skills (and their config)

    def test_plain_open_uses_the_users_own_chrome(self):
        self.assertEqual(quick.parse("open whatsapp"), ("control", ("openchrome", {"url": "web.whatsapp.com"})))
        self.assertEqual(quick.parse("open youtube"), ("go", "youtube.com"))

    def test_whatsapp_for_messaging_uses_the_jarvis_chrome(self):
        for said in ("open whatsapp to send a message", "Could you open WhatsApp to send a message?",
                     "open whatsapp so I can send a message", "open whatsapp and send a message",
                     "open whatsapp and write a message", "open whatsapp web to text someone",
                     "open whatsapp in the jarvis chrome", "open the jarvis chrome and open whatsapp",
                     "open whatsapp for messaging"):
            self.assertEqual(quick.parse(said), ("control", ("whatsapp", {})), said)

    def test_open_youtube_and_play_uses_the_jarvis_chrome(self):
        self.assertEqual(quick.parse("open youtube and play believer by imagine dragons"),
                         ("play", "believer by imagine dragons"))
        self.assertEqual(quick.parse("Could you open YouTube and then play lofi hip hop?"), ("play", "lofi hip hop"))
        self.assertEqual(quick.parse("open youtube and search for cat videos and play the first video"),
                         ("play", "cat videos"))
        self.assertEqual(quick.parse("play despacito on youtube"), ("play", "despacito"))

    def test_other_requests_unchanged(self):
        self.assertEqual(quick.parse("open notepad"), ("control", ("launch", {"name": "notepad"})))
        self.assertNotEqual(quick.parse("open youtube and search for cats"), ("go", "youtube.com"))

    def test_messaging_phrase_ignores_the_config_flag(self):
        self.assertEqual(whatsapp_skill.phrases("open whatsapp to send a message", "x"), ("whatsapp", {}))


if __name__ == "__main__":
    unittest.main()
