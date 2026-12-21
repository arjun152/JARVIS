import unittest
from types import SimpleNamespace

from automation import mychrome
from automation.windows import WindowInfo
from browser.web import BrowserError


class OpenInMyChromeTests(unittest.TestCase):
    def setUp(self):
        self.popen, self.focused = [], []
        self.wins = [WindowInfo(5, "Inbox - Google Chrome", "chrome")]
        self._saved = (mychrome.subprocess.Popen, mychrome.windows.list_windows, mychrome.windows.focus,
                       mychrome.chrome_path)
        mychrome.subprocess.Popen = lambda cmd: self.popen.append(cmd)
        mychrome.windows.list_windows = lambda: self.wins
        mychrome.windows.focus = lambda h: self.focused.append(h) or True
        mychrome.chrome_path = lambda: "C:\\Chrome\\chrome.exe"

    def tearDown(self):
        (mychrome.subprocess.Popen, mychrome.windows.list_windows, mychrome.windows.focus,
         mychrome.chrome_path) = self._saved

    def test_hands_url_to_running_chrome_and_brings_it_forward(self):
        msg = mychrome.open_url("youtube.com", wait=2)
        self.assertEqual(self.popen, [["C:\\Chrome\\chrome.exe", "https://youtube.com"]])
        self.assertEqual(self.focused, [5])
        self.assertIn("new tab of your open Chrome", msg)

    def test_unsafe_addresses_refused(self):
        for bad in ("javascript:alert(1)", "file:///c:/x", "two words"):
            with self.assertRaises(BrowserError):
                mychrome.open_url(bad, wait=1)
        self.assertEqual(self.popen, [])

    def test_no_chrome_installed(self):
        mychrome.chrome_path = lambda: None
        with self.assertRaises(BrowserError):
            mychrome.open_url("youtube.com", wait=1)

    def test_no_window_appears_is_reported(self):
        self.wins = []
        with self.assertRaises(BrowserError):
            mychrome.open_url("youtube.com", wait=0.9)


    def test_window_that_will_not_come_forward_is_not_a_failure(self):
        """The page was already handed to Chrome; reporting failure made JARVIS open a second Chrome."""
        mychrome.windows.focus = lambda hwnd: False
        msg = mychrome.open_url("youtube.com", wait=0.9)
        self.assertIn("new tab of your Chrome", msg)


class RoutingTests(unittest.TestCase):
    def test_tool_registered_and_open_youtube_phrase_still_maps_to_go(self):
        import tempfile
        from pathlib import Path
        from ai import quick
        from automation import actions
        from core import config
        cfg = config.load(Path(tempfile.mkdtemp()) / "c.json")
        self.assertTrue(cfg["automation"]["open_sites_in_my_chrome"])
        self.assertIn("openchrome", actions.build_registry(cfg))
        self.assertEqual(quick.parse("open youtube"), ("go", "youtube.com"))


class SpokenPhraseTests(unittest.TestCase):
    def test_long_sentences_work_without_the_ai(self):
        from skills import match_phrase
        yt, wa = ("openchrome", {"url": "youtube.com"}), ("openchrome", {"url": "web.whatsapp.com"})
        cases = {
            "could you open the minimized chrome and open youtube in a new tab": yt,
            "could you open the minimized chrome and open whatsapp": wa,
            "open the minimize chrome and open whatsapp": wa,
            "could you open the minimized chrome and add a new tab and open whatsapp": wa,
            "open chrome and go to github.com": ("openchrome", {"url": "github.com"}),
            "please open my chrome, then open gmail": ("openchrome", {"url": "mail.google.com"}),
        }
        for said, expected in cases.items():
            self.assertEqual(match_phrase(said, said), expected, said)

    def test_unknown_sites_and_other_requests_are_left_to_the_ai(self):
        from skills import match_phrase
        for said in ("open chrome and open the flibbertigibbet", "open chrome and search for cats",
                     "open chrome", "open youtube and play music"):
            hit = match_phrase(said, said)
            self.assertFalse(hit and hit[0] == "openchrome", said)


if __name__ == "__main__":
    unittest.main()
