import time
import unittest
from types import SimpleNamespace

from browser import whatsapp as wa
from browser.web import BrowserError


class PickContactTests(unittest.TestCase):
    NAMES = ["Ahmed Khan", "Ahmed Ali", "Mom", "Work Group", "Sara"]

    def test_exact_beats_partial(self):
        self.assertEqual(wa.pick_contact(["Sam", "Samantha"], "sam"), ["Sam"])

    def test_case_and_spacing_ignored(self):
        self.assertEqual(wa.pick_contact(self.NAMES, "  mOm "), ["Mom"])

    def test_ambiguous_returns_all_best(self):
        self.assertEqual(wa.pick_contact(self.NAMES, "ahmed"), ["Ahmed Khan", "Ahmed Ali"])

    def test_words_in_any_order(self):
        self.assertEqual(wa.pick_contact(self.NAMES, "khan ahmed"), ["Ahmed Khan"])

    def test_missing_and_empty(self):
        self.assertEqual(wa.pick_contact(self.NAMES, "zoe"), [])
        self.assertEqual(wa.pick_contact(self.NAMES, ""), [])


class FakeWhatsApp:
    """Just enough of WhatsApp Web's behaviour: a chat list, search, a header and a message box."""

    def __init__(self, visible, searchable):
        self.visible, self.searchable = list(visible), list(searchable)
        self.shown = list(visible)
        self.header = ""
        self.box = ""
        self.selected = False
        self.sent = []
        self.searched = None
        self.focus_box = False
        self.keyboard = SimpleNamespace(press=self._press, insert_text=self._insert, type=self._type)

    def _press(self, key, **kw):
        if key == "Control+A":
            self.selected = True
        elif key == "Backspace":
            if self.focus_box and self.selected:
                self.box = ""
            self.selected = False
        elif key == "Shift+Enter":
            self.box += "\n"
        elif key == "Enter" and self.focus_box and self.box:
            self.sent.append((self.header, self.box))
            self.box = ""
        elif key == "Escape":
            self.shown = list(self.visible)

    def _insert(self, text):
        self.box += text

    def _type(self, text, delay=0):
        self.searched = text
        self.shown = [n for n in self.searchable if text.lower() in n.lower()]

    def locator(self, selector):
        fake = self

        class Loc:
            first = None

            def click(self, timeout=0):
                fake.focus_box = selector == wa.COMPOSE_BOX

            def press(self, key, **kw):
                fake.focus_box = True
                fake._press(key)

            def count(self):
                return 1
        Loc.first = Loc()
        return Loc()


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeWhatsApp(visible=["Mom", "Sara"], searchable=["Mom", "Sara", "Ahmed Khan", "Ahmed Ali", "Zed"])
        self.s = SimpleNamespace(_guard=lambda fn: fn(), _wa_draft=None)
        f = self.fake
        self._saved = {k: getattr(wa, k) for k in ("_wa_page", "_titles", "_header_title", "_click_title",
                                                   "_compose_text", "_search")}
        wa._wa_page = lambda s: f
        wa._titles = lambda page: list(f.shown)
        wa._header_title = lambda page: f.header

        def click_title(page, title):
            if title in f.shown:
                f.header = title
                f.shown = list(f.visible)
                return True
            return False
        wa._click_title = click_title
        wa._compose_text = lambda page: f.box
        wa._search = lambda page, name: (f._type(name), list(f.shown))[1]

    def tearDown(self):
        for k, v in self._saved.items():
            setattr(wa, k, v)

    def test_chat_in_left_bar_does_not_search(self):
        msg = wa.open_chat(self.s, "mom")
        self.assertIn("'Mom'", msg)
        self.assertIsNone(self.fake.searched)

    def test_falls_back_to_search_when_not_in_left_bar(self):
        msg = wa.open_chat(self.s, "zed")
        self.assertIn("search", msg)
        self.assertEqual(self.fake.searched, "zed")
        self.assertEqual(self.fake.header, "Zed")

    def test_ambiguous_name_asks_instead_of_guessing(self):
        with self.assertRaises(BrowserError) as ctx:
            wa.open_chat(self.s, "ahmed")
        self.assertIn("Ahmed Khan", str(ctx.exception))
        self.assertEqual(self.fake.header, "")

    def test_unknown_name_fails_clearly(self):
        with self.assertRaises(BrowserError) as ctx:
            wa.open_chat(self.s, "nobody")
        self.assertIn("could not find", str(ctx.exception))

    def test_draft_types_but_never_sends(self):
        wa.open_chat(self.s, "mom")
        msg = wa.draft_message(self.s, "Running late\nsee you soon")
        self.assertIn("did NOT send", msg)
        self.assertEqual(self.fake.sent, [])
        self.assertEqual(self.fake.box, "Running late\nsee you soon")

    def test_new_draft_replaces_old_one(self):
        wa.open_chat(self.s, "mom")
        wa.draft_message(self.s, "first")
        wa.draft_message(self.s, "second")
        self.assertEqual(self.fake.box, "second")

    def test_draft_needs_an_open_chat(self):
        with self.assertRaises(BrowserError):
            wa.draft_message(self.s, "hi")

    def test_send_goes_to_the_drafted_chat(self):
        wa.open_chat(self.s, "mom")
        wa.draft_message(self.s, "hello")
        self.assertIn("Sent to 'Mom'", wa.send_draft(self.s))
        self.assertEqual(self.fake.sent, [("Mom", "hello")])
        with self.assertRaises(BrowserError):                 # nothing left to send a second time
            wa.send_draft(self.s)

    def test_send_without_draft_refused(self):
        with self.assertRaises(BrowserError):
            wa.send_draft(self.s)
        self.assertEqual(self.fake.sent, [])

    def test_send_refused_if_chat_changed(self):
        wa.open_chat(self.s, "mom")
        wa.draft_message(self.s, "hello")
        self.fake.header = "Sara"
        with self.assertRaises(BrowserError):
            wa.send_draft(self.s)
        self.assertEqual(self.fake.sent, [])

    def test_send_refused_if_box_text_changed(self):
        wa.open_chat(self.s, "mom")
        wa.draft_message(self.s, "hello")
        self.fake.box = "something else"
        with self.assertRaises(BrowserError):
            wa.send_draft(self.s)
        self.assertEqual(self.fake.sent, [])

    def test_old_draft_expires(self):
        wa.open_chat(self.s, "mom")
        wa.draft_message(self.s, "hello")
        self.s._wa_draft["time"] -= wa.DRAFT_LIFETIME_SECONDS + 1
        with self.assertRaises(BrowserError):
            wa.send_draft(self.s)
        self.assertEqual(self.fake.sent, [])

    def test_opening_another_chat_discards_the_draft(self):
        wa.open_chat(self.s, "mom")
        wa.draft_message(self.s, "hello")
        wa.open_chat(self.s, "sara")
        with self.assertRaises(BrowserError):
            wa.send_draft(self.s)

    def test_empty_and_huge_messages_refused(self):
        wa.open_chat(self.s, "mom")
        with self.assertRaises(BrowserError):
            wa.draft_message(self.s, "   ")
        with self.assertRaises(BrowserError):
            wa.draft_message(self.s, "x" * (wa.MAX_MESSAGE + 1))


class SkillTests(unittest.TestCase):
    def test_tools_registered_and_phrase(self):
        import tempfile
        from pathlib import Path
        from automation import actions
        from core import config
        from skills import match_phrase
        reg = actions.build_registry(config.load(Path(tempfile.mkdtemp()) / "c.json"))
        for name in ("whatsapp", "whatsappchat", "whatsappdraft", "whatsappsend", "whatsappchats"):
            self.assertIn(name, reg)
        self.assertEqual(reg["whatsappsend"].risk, "confirm")
        mine = ("openchrome", {"url": "web.whatsapp.com"})       # default: the user's own Chrome
        self.assertEqual(match_phrase("open whatsapp", "open whatsapp"), mine)
        self.assertEqual(match_phrase("open whatsapp web", "open whatsapp web"), mine)
        self.assertNotEqual(match_phrase("open whatsapp and message sam", "x"), mine)


if __name__ == "__main__":
    unittest.main()
