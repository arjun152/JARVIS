import tempfile
import unittest
from unittest import mock
from pathlib import Path

from automation import actions
from browser import session as bs
from browser import web
from core import config


class UrlTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(web.normalize_url("youtube.com"), "https://youtube.com")
        self.assertEqual(web.normalize_url(" https://a.org/x?y=1 "), "https://a.org/x?y=1")
        self.assertEqual(web.normalize_url("example.com:8080/p"), "https://example.com:8080/p")
        self.assertEqual(web.normalize_url("localhost:3000"), "https://localhost:3000")

    def test_rejects_dangerous_or_unclear(self):
        for bad in ["javascript:alert(1)", "JavaScript:alert(1)", "file:///C:/Windows/win.ini", "data:text/html,hi",
                    "chrome://settings", "ftp://x.org", "mailto:a@b.com", "python tutorial", "", "nodots",
                    "https://a.org/with space"]:
            with self.assertRaises(web.BrowserError, msg=bad):
                web.normalize_url(bad)

    def test_search_urls_are_encoded(self):
        self.assertEqual(web.search_url("python & c++"), "https://www.google.com/search?q=python+%26+c%2B%2B")
        self.assertIn("search_query=lo+fi", web.youtube_url("lo fi"))
        with self.assertRaises(web.BrowserError):
            web.search_url("  ")

    def test_profile_names(self):
        self.assertEqual(web.profile_dir_name("default"), "chrome-profile")
        self.assertEqual(web.profile_dir_name("Work Stuff!"), "chrome-profile-work-stuff")
        with self.assertRaises(web.BrowserError):
            web.profile_dir_name("!!!")


class FakeEl:
    def __init__(self, visible=True, attrs=None, on_click=None):
        self.visible, self.attrs, self.on_click, self.value = visible, attrs or {}, on_click, ""

    def is_visible(self): return self.visible
    def get_attribute(self, name): return self.attrs.get(name)
    def click(self, timeout=None):
        if self.on_click: self.on_click()
    def fill(self, text, timeout=None): self.value = "" if self.attrs.get("broken") else text
    def input_value(self): return self.value


class FakeLoc:
    def __init__(self, els): self.els = els
    def all(self): return list(self.els)


class FakeResponse:
    def __init__(self, status): self.status = status


class FakePage:
    def __init__(self, context):
        self.context, self.url, self._title, self.closed = context, "about:blank", "", False
        self.status, self.eval_results, self.found = 200, {}, {}
        self.keyboard = self

    def is_closed(self): return self.closed
    def title(self): return self._title
    def goto(self, url, **kw):
        if self.context.dead: raise RuntimeError("Target page, context or browser has been closed")
        self.url, self._title = url, "Page for " + url
        return FakeResponse(self.status)
    def evaluate(self, script):
        for key, value in self.eval_results.items():
            if key in script: return value
        return None
    def wait_for_selector(self, *a, **k): pass
    def wait_for_load_state(self, *a, **k): pass
    def press(self, key): self.pressed = key
    def inner_text(self, sel, timeout=None): return "Hello   world\n text"
    def go_back(self, **kw): return None
    def bring_to_front(self): pass
    def _loc(self, key): return FakeLoc(self.found.get(key, []))
    def get_by_role(self, role, name=None, exact=False): return self._loc((role, name, exact))
    def get_by_text(self, text, exact=False): return self._loc(("text", text, exact))
    def get_by_label(self, text): return self._loc(("label", text))
    def get_by_placeholder(self, text): return self._loc(("placeholder", text))
    def close(self): self.closed = True


class FakeContext:
    def __init__(self):
        self.pages, self.dead, self.closed = [], False, False
        self.new_page()

    def new_page(self):
        page = FakePage(self)
        self.pages.append(page)
        return page

    def close(self): self.closed = True


class SessionTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(bs, "VIDEO_CHECK_SECONDS", 0.3)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.context = FakeContext()
        self.manager_stopped = []
        manager = type("M", (), {"stop": lambda s: self.manager_stopped.append(True)})()
        self.session = bs.BrowserSession(Path(tempfile.mkdtemp()), launcher=lambda folder: (manager, self.context))
        self.page = self.context.pages[0]

    def test_go_opens_browser_and_reports_what_loaded(self):
        msg = self.session.go("example.com")
        self.assertIn("https://example.com", msg)
        self.assertTrue(self.session.running)

    def test_http_error_is_a_failure(self):
        self.page.status = 404
        with self.assertRaises(web.BrowserError):
            self.session.go("example.com/missing")

    def test_blocked_address_never_reaches_browser(self):
        with self.assertRaises(web.BrowserError):
            self.session.go("javascript:alert(1)")
        self.assertEqual(self.page.url, "about:blank")

    def test_search_lists_and_openresult(self):
        self.page.eval_results["h3"] = [{"title": "Python Tutorial", "href": "https://python.org/t"},
                                       {"title": "No link", "href": ""}]
        msg = self.session.websearch("python tutorial")
        self.assertIn("1. Python Tutorial", msg)
        self.assertEqual(len(self.session.results), 1)
        self.assertIn("Opened result 1", self.session.openresult(1))
        with self.assertRaises(web.BrowserError):
            self.session.openresult(5)

    def test_unreadable_results_reported_honestly(self):
        self.page.eval_results["h3"] = []
        with self.assertRaises(web.BrowserError) as ctx:
            self.session.websearch("x y")
        self.assertIn("could not read", str(ctx.exception))

    def test_openresult_requires_a_list(self):
        with self.assertRaises(web.BrowserError):
            self.session.openresult(1)

    def test_video_playing_vs_not_playing(self):
        self.page.eval_results["ytd-video-renderer"] = [{"title": "Lo-fi", "href": "https://www.youtube.com/watch?v=1"}]
        self.session.youtube("lofi")
        self.page.eval_results["querySelector('video')"] = {"paused": False, "time": 2.0}
        self.assertIn("Playing video 1", self.session.openresult(1))
        self.page.eval_results["querySelector('video')"] = {"paused": True, "time": 0}
        msg = self.session.openresult(1)
        self.assertIn("NOT playing", msg)

    def test_click_unique_ambiguous_missing(self):
        self.session.go("example.com")
        clicked = []
        self.page.found[("button", "Sign in", True)] = [FakeEl(on_click=lambda: clicked.append(1))]
        self.assertIn("Clicked 'Sign in'", self.session.webclick("Sign in"))
        self.assertEqual(clicked, [1])
        self.page.found[("link", "More", True)] = [FakeEl(), FakeEl()]
        with self.assertRaises(web.BrowserError):
            self.session.webclick("More")
        with self.assertRaises(web.BrowserError):
            self.session.webclick("Nothing here")

    def test_click_reports_unchanged_page(self):
        self.session.go("example.com")
        self.page.found[("button", "Ok", True)] = [FakeEl()]
        self.assertIn("did not visibly change", self.session.webclick("Ok"))

    def test_fill_checks_and_refuses_passwords(self):
        self.session.go("example.com")
        self.page.found[("label", "Email")] = [FakeEl()]
        self.assertIn("not submitted", self.session.webfill("Email", "me@x.com"))
        self.page.found[("label", "Password")] = [FakeEl(attrs={"type": "password"})]
        with self.assertRaises(web.BrowserError) as ctx:
            self.session.webfill("Password", "secret")
        self.assertIn("never types", str(ctx.exception))
        self.page.found[("label", "Card")] = [FakeEl(attrs={"autocomplete": "cc-number"})]
        with self.assertRaises(web.BrowserError):
            self.session.webfill("Card", "4111")
        self.page.found[("label", "Odd")] = [FakeEl(attrs={"broken": True})]
        with self.assertRaises(web.BrowserError):
            self.session.webfill("Odd", "abc")

    def test_closed_window_gives_clear_message_and_recovers(self):
        self.session.go("example.com")
        self.context.dead = True
        with self.assertRaises(web.BrowserError) as ctx:
            self.session.go("example.org")
        self.assertIn("closed", str(ctx.exception))
        self.assertEqual(self.manager_stopped, [True])   # Playwright fully stopped, so it can restart
        self.assertTrue(self.context.closed)
        self.assertFalse(self.session.running)    # state was reset, so the next command starts fresh
        self.context.dead = False
        self.assertIn("https://example.org", self.session.go("example.org"))
        self.assertTrue(self.session.running)

    def test_ordinary_errors_are_not_mistaken_for_a_closed_window(self):
        self.session.go("example.com")
        self.page.inner_text = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Element is not stable"))
        with self.assertRaises(web.BrowserError) as ctx:
            self.session.webinfo()
        self.assertNotIn("closed or crashed", str(ctx.exception))
        self.assertTrue(self.session.running)

    def test_profile_switch_requires_close(self):
        self.session.open("default")
        with self.assertRaises(web.BrowserError):
            self.session.open("work")
        self.assertIn("already open", self.session.open("default"))

    def test_tabs(self):
        self.session.go("example.com")
        self.session.newtab("example.org")
        self.assertIn("2 tab(s)", self.session.tabs())
        self.assertIn("Switched to tab 1", self.session.switchtab(1))
        with self.assertRaises(web.BrowserError):
            self.session.switchtab(9)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        cfg = config.load(Path(tempfile.mkdtemp()) / "c.json")
        self.reg = actions.build_registry(cfg)

    def test_registered_and_no_clash(self):
        for name in actions.BROWSER_TOOLS:
            self.assertIn(name, self.reg)
        self.assertEqual(self.reg["click"].params[0].name, "x")          # mouse click untouched
        self.assertEqual(self.reg["webclick"].risk, "confirm")
        self.assertEqual(self.reg["webpress"].risk, "confirm")

    def test_binding(self):
        self.assertEqual(actions.bind_cli(self.reg["youtube"], ["lo", "fi", "beats"]), {"query": "lo fi beats"})
        self.assertEqual(actions.bind_cli(self.reg["webfill"], ["Email", "a@b.com"]), {"field": "Email", "text": "a@b.com"})
        self.assertEqual(actions.bind_cli(self.reg["openresult"], ["2"]), {"number": 2})
        with self.assertRaises(actions.ToolArgError):
            actions.bind_cli(self.reg["openresult"], ["x"])

    def test_bad_address_becomes_failed_result(self):
        res = actions.execute(self.reg["go"], url="javascript:alert(1)")
        self.assertFalse(res.ok)
        self.assertNotIn("Unexpected", res.message)


if __name__ == "__main__":
    unittest.main()
