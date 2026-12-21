import json
import sys
import tempfile
import unittest
from pathlib import Path

from automation import actions, apps, windows
from core import config, stop


def win(title, exe, hwnd=1):
    return windows.WindowInfo(hwnd, title, exe)


class ScoreTests(unittest.TestCase):
    def test_ranking(self):
        chrome = win("Python tutorial - Google Chrome", "chrome")
        notepad = win("Untitled - Notepad", "notepad")
        self.assertGreater(windows.score(chrome, "chrome"), windows.score(chrome, "google"))
        self.assertGreater(windows.score(notepad, "notepad"), 0)
        self.assertEqual(windows.score(notepad, "chrome"), 0)
        self.assertEqual(windows.score(notepad, ""), 0)

    def test_uwp_matches_by_title(self):
        calc = win("Calculator", "applicationframehost")
        self.assertGreater(windows.score(calc, "calculator"), 0)

    def test_multiword(self):
        self.assertGreater(windows.score(win("Notes - Visual Studio Code", "code"), "studio code"), 0)


class AppIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for name in ["Google Chrome", "Visual Studio Code", "Uninstall Foo", "VLC media player"]:
            (self.tmp / f"{name}.lnk").write_text("")
        sub = self.tmp / "Sub"
        sub.mkdir()
        (sub / "Microsoft Word.lnk").write_text("")
        menu = apps.scan_start_menu([self.tmp])
        self.index = apps.AppIndex({"My Editor": "C:\\x\\ed.exe"}, menu, registry_lookup=lambda n: None)

    def test_scan_skips_uninstallers_and_recurses(self):
        names = self.index.names()
        self.assertIn("microsoft word", names)
        self.assertNotIn("uninstall foo", names)

    def test_resolution_order(self):
        self.assertEqual(self.index.resolve("my editor").source, "alias")
        self.assertEqual(self.index.resolve("Notepad").source, "built-in")
        self.assertEqual(self.index.resolve("chrome").name, "google chrome")
        self.assertEqual(self.index.resolve("vlc").name, "vlc media player")
        self.assertEqual(self.index.resolve("visual studio cod").name, "visual studio code")
        self.assertEqual(self.index.resolve("microsft word").name, "microsoft word")   # typo tolerance
        self.assertIsNone(self.index.resolve("zzzz nothing"))
        self.assertIsNone(self.index.resolve(""))

    def test_registry_result_used(self):
        idx = apps.AppIndex({}, {}, registry_lookup=lambda n: "C:\\chrome.exe" if n == "chrome" else None)
        self.assertEqual(idx.resolve("chrome").source, "registry")


class BindTests(unittest.TestCase):
    def setUp(self):
        cfg = config.load(Path(tempfile.mkdtemp()) / "c.json")
        self.reg = actions.build_registry(cfg)

    def test_rest_param_joins_words(self):
        kwargs = actions.bind_cli(self.reg["type"], ["Hello", "from", "JARVIS"], {"into": "notepad"})
        self.assertEqual(kwargs, {"text": "Hello from JARVIS", "into": "notepad"})

    def test_types_and_defaults(self):
        self.assertEqual(actions.bind_cli(self.reg["move"], ["10", "20"]), {"x": 10, "y": 20})
        self.assertEqual(actions.bind_cli(self.reg["click"], []), {"button": "left"})
        self.assertEqual(actions.bind_cli(self.reg["scroll"], ["-3"]), {"amount": -3})

    def test_errors(self):
        for tool, args in [("move", ["a", "2"]), ("move", ["1"]), ("windows", ["extra"]), ("launch", [])]:
            with self.assertRaises(actions.ToolArgError):
                actions.bind_cli(self.reg[tool], args)

    def test_risks_valid_and_close_needs_confirmation(self):
        self.assertTrue(all(t.risk in actions.RISKS for t in self.reg.values()))
        self.assertEqual(self.reg["close"].risk, "confirm")


class ExecuteTests(unittest.TestCase):
    def tearDown(self):
        stop.clear()

    def test_emergency_stop_blocks_actions(self):
        tool = actions.Tool("x", "d", "safe", [], lambda: actions.ToolResult(True, "ran"))
        stop.request_stop()
        result = actions.execute(tool)
        self.assertFalse(result.ok)
        self.assertIn("emergency stop", result.message)

    def test_crash_becomes_result(self):
        def boom():
            raise RuntimeError("kaput")
        result = actions.execute(actions.Tool("x", "d", "safe", [], boom))
        self.assertFalse(result.ok)
        self.assertIn("kaput", result.message)

    @unittest.skipIf(sys.platform == "win32", "only meaningful on a machine that is not Windows")
    def test_windows_tools_fail_cleanly_off_windows(self):
        cfg = config.load(Path(tempfile.mkdtemp()) / "c.json")
        reg = actions.build_registry(cfg)
        result = actions.execute(reg["windows"])
        self.assertFalse(result.ok)


class ConfigTests(unittest.TestCase):
    def _load(self, data):
        path = Path(tempfile.mkdtemp()) / "c.json"
        path.write_text(json.dumps(data))
        return config.load(path)

    def test_aliases_survive_merge(self):
        cfg = self._load({"automation": {"app_aliases": {"my editor": "C:\\a.exe"}}})
        self.assertEqual(cfg["automation"]["app_aliases"], {"my editor": "C:\\a.exe"})

    def test_bad_alias_rejected(self):
        with self.assertRaises(ValueError):
            self._load({"automation": {"app_aliases": {"x": 5}}})

    def test_old_config_gets_defaults(self):
        self.assertEqual(self._load({})["automation"]["launch_timeout_seconds"], 10)


if __name__ == "__main__":
    unittest.main()


class ReuseRunningTests(unittest.TestCase):
    """Opening Chrome while it is already open must focus it, not start another one."""

    def setUp(self):
        from automation.windows import WindowInfo
        self.W = WindowInfo
        self.focused = []
        self.started = []
        self._saved = (apps.windows.list_windows, apps.windows.focus, getattr(apps.os, "startfile", None))
        self.wins = [self.W(1, "Notepad", "notepad"), self.W(2, "YouTube - Google Chrome", "chrome")]
        apps.windows.list_windows = lambda: self.wins
        apps.windows.focus = lambda h: self.focused.append(h) or True
        self._fg = apps.windows.foreground_hwnd
        apps.windows.foreground_hwnd = lambda: None
        apps.os.startfile = lambda t: self.started.append(t)

    def tearDown(self):
        apps.windows.list_windows, apps.windows.focus = self._saved[0], self._saved[1]
        apps.windows.foreground_hwnd = self._fg
        if self._saved[2] is None:
            del apps.os.startfile
        else:
            apps.os.startfile = self._saved[2]

    def test_registry_chrome_is_focused_not_restarted(self):
        ok, msg = apps.launch(apps.Resolution("chrome", "C:\\Chrome\\chrome.exe", "registry"), timeout=0.1)
        self.assertTrue(ok)
        self.assertEqual((self.focused, self.started), ([2], []))
        self.assertIn("already open", msg)

    def test_start_menu_shortcut_name_still_matches(self):
        apps.launch(apps.Resolution("google chrome", "C:\\x\\Google Chrome.lnk", "start menu"), timeout=0.1)
        self.assertEqual((self.focused, self.started), ([2], []))

    def test_not_running_starts_normally(self):
        self.wins = [self.W(1, "Notepad", "notepad")]
        apps.launch(apps.Resolution("chrome", "C:\\Chrome\\chrome.exe", "registry"), timeout=0.1)
        self.assertEqual(self.started, ["C:\\Chrome\\chrome.exe"])

    def test_non_browser_apps_still_open_new_copy(self):
        apps.launch(apps.Resolution("notepad", "notepad.exe", "built-in"), timeout=0.1)
        self.assertEqual(self.started, ["notepad.exe"])

    def test_empty_reuse_list_always_starts_new(self):
        apps.launch(apps.Resolution("chrome", "C:\\Chrome\\chrome.exe", "registry"), timeout=0.1, reuse=())
        self.assertEqual(self.started, ["C:\\Chrome\\chrome.exe"])
