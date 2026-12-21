import threading
import unittest

from ai import quick
from ai.llm import GroqClient
from automation import draw
from browser.threaded import ThreadedBrowser


class FixTests(unittest.TestCase):
    def test_browser_calls_share_one_thread(self):
        class Fake:
            def who(self):
                return threading.get_ident()
        web, seen = ThreadedBrowser(Fake()), []
        for _ in range(3):
            t = threading.Thread(target=lambda: seen.append(web.who()))
            t.start()
            t.join()
        self.assertEqual(len(set(seen)), 1)

    def test_quick_commands(self):
        self.assertEqual(quick.parse("Hey Jarvis, play Believer."), ("play", "Believer"))
        self.assertEqual(quick.parse("open YouTube"), ("go", "youtube.com"))
        self.assertEqual(quick.parse("type Hello there."), ("type", "Hello there"))
        self.assertEqual(quick.parse("can you draw a house"), ("draw", "a house"))
        self.assertIsNone(quick.parse("open it"))
        self.assertIsNone(quick.parse("open notepad and type hi"))

    def test_shapes_fit_the_canvas(self):
        for name in draw.SHAPES:
            for stroke in draw.builtin("a " + name):
                self.assertTrue(all(0 <= x <= 100 and 0 <= y <= 100 for x, y in stroke), name)

    def test_model_drawing_is_validated(self):
        self.assertEqual(len(draw.parse_strokes("L 0,0 200,5\nbad line")), 1)
        with self.assertRaises(draw.DrawError):
            draw.parse_strokes("no")

    def test_close_commands(self):
        self.assertEqual(quick.parse("close it"), ("close", ("", False)))
        self.assertEqual(quick.parse("Close Notepad."), ("close", ("notepad", False)))
        self.assertEqual(quick.parse("save it first and then close it"), ("close", ("", True)))
        self.assertEqual(quick.parse("close notepad and save it"), ("close", ("notepad", True)))
        self.assertIsNone(quick.parse("close notepad and open paint"))

    def test_plain_no_needs_a_save_question(self):
        from types import SimpleNamespace as C
        from automation.closer import find_discard
        buttons = [C(Name=n, ControlTypeName="ButtonControl") for n in ("Yes", "No", "Cancel")]
        self.assertIsNone(find_discard(buttons))
        asked = buttons + [C(Name="Save changes?", ControlTypeName="TextControl")]
        self.assertEqual(find_discard(asked).Name, "No")

    def test_curves_and_ellipses(self):
        self.assertEqual(len(draw.parse_strokes("C 10,10 50,90 90,10\nE 50 50 20 20")), 2)

    def test_trim_keeps_request_and_tool_pairs(self):
        msgs = [{"role": "system"}, {"role": "user"}] + [{"role": "assistant"}, {"role": "tool"}] * 5
        out = GroqClient._trim_messages(msgs, 5)
        self.assertEqual([m["role"] for m in out[:3]], ["system", "user", "assistant"])


if __name__ == "__main__":
    unittest.main()
