import unittest
from unittest import mock

from ai import quick
from automation import draw
from ui.controller import Controller


class FakeVoice:
    def __init__(self):
        self.cancelled = self.transcribed = False
        self.level = 0.0

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def stop_and_transcribe(self):
        self.transcribed = True
        return "hi"


class Stage8Tests(unittest.TestCase):
    def test_open_paint_and_draw_is_one_drawing_task(self):
        said = "Open Microsoft Paint and draw a man throwing a boomerang highly professional"
        self.assertEqual(quick.parse(said), ("draw", "a man throwing a boomerang highly professional"))
        self.assertEqual(quick.parse("open paint then draw a cat"), ("draw", "a cat"))
        self.assertEqual(quick.parse("draw a house"), ("draw", "a house"))
        self.assertIsNone(quick.parse("open notepad and type hi"))

    def test_split_request(self):
        self.assertEqual(draw.split_request("a man throwing a boomerang highly professional"),
                         ("a man throwing a boomerang", True))
        self.assertEqual(draw.split_request("a cat in paint"), ("a cat", False))

    def test_detailed_drawings_may_be_bigger(self):
        reply = "\n".join(f"L {i},0 {i},50" for i in range(100))
        with self.assertRaises(draw.DrawError):
            draw.parse_strokes(reply)
        self.assertEqual(len(draw.parse_strokes(reply, detailed=True)), 100)

    def test_silent_followup_is_dropped_without_transcribing(self):
        voice = FakeVoice()
        ctl = Controller(voice=voice)
        ctl.voice_toggle(followup=True)        # mic opens
        self.assertTrue(ctl.recording)
        ctl.voice_toggle()                     # nobody spoke: closes
        self.assertTrue(voice.cancelled)
        self.assertFalse(voice.transcribed)
        self.assertFalse(ctl.busy)


if __name__ == "__main__":
    unittest.main()


class Stage9Tests(unittest.TestCase):
    def test_colour_commands_and_fills_go_last(self):
        reply = "K red\nL 10,10 50,10 50,50 10,10\nF 30,20\nK blue\nL 60,60 90,60\nF 70,61\nK nonsense"
        items = draw.parse_strokes(reply)
        kinds = ["k" if "k" in i else "f" if isinstance(i, dict) else "line" for i in items]
        self.assertEqual(kinds, ["k", "line", "k", "line", "f", "f"])
        self.assertEqual(items[-2]["c"], "red")
        self.assertEqual(items[-1]["c"], "indigo")          # blue maps to Paint's closest swatch

    def test_wants_color(self):
        self.assertTrue(draw.wants_color("a man throwing a boomerang highly professional"))
        self.assertTrue(draw.wants_color("a coloured cat"))
        self.assertFalse(draw.wants_color("a house"))

    def test_look_commands(self):
        for said in ("what's on my screen", "Hey Jarvis, look at my screen", "fix this error", "what does this error mean"):
            self.assertEqual(quick.parse(said)[0], "look", said)
        self.assertIsNone(quick.parse("open notepad and type hi"))

    def test_vision_sends_one_image_and_cleans_reply(self):
        from automation import vision

        class Client:
            def chat(self, messages, tools, **kw):
                self.kw, self.messages = kw, messages
                return {"content": "<think>hmm</think>**It is** a Notepad window."}
        client = Client()
        with mock.patch.object(vision, "screenshot_data_url", lambda: "data:image/png;base64,AAAA"):
            out = vision.ask(client, "what is this?", {"ai": {"vision_model": "qwen/qwen3.6-27b"}})
        self.assertEqual(out, "It is a Notepad window.")
        self.assertEqual(client.kw["model"], "qwen/qwen3.6-27b")
        self.assertEqual(client.messages[1]["content"][1]["type"], "image_url")

    def test_offline_speech_falls_back_to_cloud_in_auto(self):
        from voice import stt
        cfg = {"voice": {"stt_engine": "auto", "stt_model": "m"}, "general": {"language": "en"}}
        with mock.patch.object(stt, "offline_available", lambda: False), \
                mock.patch("voice.stt.secrets.get_key", return_value=None):   # pretend no key is saved on this PC
            with self.assertRaises(stt.SttError) as ctx:     # no key, proving it reached the cloud path
                stt.transcribe(b"x", cfg)
        self.assertIn("Groq", str(ctx.exception))
