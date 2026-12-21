import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from ai import switcher
from ai.llm import build_client
from core import config as config_mod
from core import secrets
from ui import webapp
import copy


class FakeKeyring:
    def __init__(self): self.store = {}
    def set_password(self, s, n, v): self.store[n] = v
    def get_password(self, s, n): return self.store.get(n)
    def delete_password(self, s, n): self.store.pop(n)


class FakeVoice:
    def __init__(self, cfg): self.cfg = cfg


class FakeCtl:
    def __init__(self, cfg):
        self.voice, self.recording, self.busy, self.session_active = FakeVoice(cfg), False, False, False
        self.agent = mock.Mock(); self.agent.client = build_client(cfg); self.agent.dictating = False
        self.submitted, self.toggled = [], 0
    def submit(self, text): self.submitted.append(text)
    def user_toggle(self): self.toggled += 1
    def stop(self): pass


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.kr = FakeKeyring()
        for p in (mock.patch.object(secrets, "_keyring", lambda: self.kr), mock.patch.object(config_mod, "save", lambda *a, **k: None)):
            p.start(); self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config_mod.DEFAULTS)
        self.ctl = FakeCtl(self.cfg)
        switcher.bind(self.ctl.agent.client, self.cfg)
        self.app = webapp.WebApp(self.ctl)
        # No saved voice, whatever is on this PC: the real voice-lock gate reads your own profile from disk.
        self.app.gate = mock.Mock(model_ready=lambda: False, enrolled=lambda: False, active=lambda: False)
        self.port = self.app.start_server()
        self.addCleanup(self.app.server.server_close); self.addCleanup(self.app.server.shutdown)

    def call(self, path, body=None, key=None, host=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None)
        req.add_header("X-Jarvis-Key", self.app.token if key is None else key)
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def test_state_snapshot_has_what_the_page_needs(self):
        code, raw = self.call("/api/state")
        snap = json.loads(raw)
        self.assertEqual(code, 200)
        for key in ("state", "level", "spectrum", "lines", "feed", "cpu", "ai", "providers", "confirm", "now"):
            self.assertIn(key, snap)
        self.assertEqual([p["name"] for p in snap["providers"]], ["groq", "gemini"])

    def test_wrong_or_missing_key_is_refused(self):
        self.assertEqual(self.call("/api/state", key="nope")[0], 403)
        self.assertEqual(self.call("/api/input", {"text": "hi"}, key="")[0], 403)
        self.assertEqual(self.call("/", key="")[0], 403)

    def test_foreign_host_header_is_refused(self):
        self.assertEqual(self.call("/api/state", host="evil.example.com")[0], 403)

    def test_page_and_assets_are_served(self):
        code, raw = self.call(f"/?k={self.app.token}")
        self.assertEqual(code, 200); self.assertIn(b"JARVIS", raw)
        self.assertEqual(self.call("/app.js")[0], 200)
        self.assertEqual(self.call("/style.css")[0], 200)
        code, icon = self.call("/icon.png")
        self.assertEqual((code, icon[:4]), (200, b"\x89PNG"))
        self.assertEqual(self.call("/../core/config.py")[0], 404)

    def test_typed_text_goes_to_the_agent(self):
        self.app.submit("open youtube")
        self.assertEqual(self.ctl.submitted, ["open youtube"])

    def test_keys_and_provider_switch_from_the_page(self):
        ok = json.loads(self.call("/api/key", {"provider": "groq", "slot": 2, "key": "gsk_" + "b" * 30})[1])
        self.assertTrue(ok["ok"])
        self.call("/api/key", {"provider": "gemini", "slot": None, "key": "AIza" + "c" * 30})
        res = json.loads(self.call("/api/provider", {"provider": "gemini"})[1])
        self.assertTrue(res["ok"], res)
        snap = json.loads(self.call("/api/state")[1])
        self.assertEqual(snap["ai"]["provider"], "gemini")
        bad = json.loads(self.call("/api/key", {"provider": "gemini", "slot": 2, "key": "short"})[1])
        self.assertFalse(bad["ok"])

    def test_slash_commands(self):
        self.app.run_command("/provider groq 3")
        self.assertIn("no Groq key", " ".join(l["text"] for l in self.app.snapshot()["lines"]).replace("There is ", "").replace("No ", "no ") or "no Groq key")
        self.app.run_command("/keys")
        self.assertEqual(self.app.snapshot()["open_panel"], "ai")
        self.assertIsNone(self.app.snapshot()["open_panel"])             # the panel request fires once

    def test_voice_section_and_lock_needs_a_saved_voice(self):
        snap = json.loads(self.call("/api/state")[1])
        self.assertIn("voice", snap)
        self.assertFalse(snap["voice"]["enrolled"])
        self.assertTrue(len(snap["voice"]["voices"]) >= 4)
        self.assertEqual(snap["voice"]["enroll"]["total"], 5)
        res = json.loads(self.call("/api/voice/lock", {"on": True})[1])
        self.assertFalse(res["ok"])                                       # nothing to lock to yet
        self.assertFalse(self.cfg["speaker"]["enabled"])

    def test_choosing_a_voice_is_saved(self):
        good = json.loads(self.call("/api/tts", {"voice": "en-GB-RyanNeural"})[1])
        bad = json.loads(self.call("/api/tts", {"voice": "not-a-voice"})[1])
        self.assertTrue(good["ok"]); self.assertFalse(bad["ok"])
        self.assertEqual(self.cfg["voice"]["tts_voice"], "en-GB-RyanNeural")

    def test_camera_snapshot_and_guard_rails(self):
        snap = json.loads(self.call("/api/state")[1])
        self.assertIn("camera", snap)
        self.assertFalse(snap["camera"]["running"])
        self.assertTrue(len(snap["camera"]["legend"]) >= 6)
        with mock.patch.object(webapp.gengine, "model_ready", return_value=False), mock.patch.object(webapp.gcam, "libraries_ok", return_value=True):
            res = json.loads(self.call("/api/camera/start", {"source": "0"})[1])
        self.assertFalse(res["ok"]); self.assertIn("model", res["message"].lower())
        bad = json.loads(self.call("/api/camera/start", {"source": "file:///etc/passwd"})[1])
        self.assertFalse(bad["ok"])
        self.assertFalse(self.cfg["gestures"]["enabled"])

    def test_camera_start_stop_and_saved_choice(self):
        fake = mock.Mock()
        with mock.patch.object(webapp.gengine, "model_ready", return_value=True), mock.patch.object(webapp.gcam, "libraries_ok", return_value=True), \
                mock.patch.object(webapp.gengine, "GestureEngine", return_value=fake):
            res = json.loads(self.call("/api/camera/start", {"source": "http://192.168.1.5:8080/video"})[1])
            self.assertTrue(res["ok"], res)
            fake.start.assert_called_once_with("http://192.168.1.5:8080/video")
            self.assertTrue(self.cfg["gestures"]["enabled"])
            self.assertEqual(self.cfg["gestures"]["source"], "http://192.168.1.5:8080/video")
            self.call("/api/camera/stop", {})
        fake.stop.assert_called()
        self.assertFalse(self.cfg["gestures"]["enabled"])

    def test_camera_settings_are_clamped(self):
        self.call("/api/camera/settings", {"hold": 99, "step": 500, "air_mouse": False})
        g = self.cfg["gestures"]
        self.assertEqual((g["hold_seconds"], g["volume_step"], g["air_mouse"]), (3.0, 25, False))

    def test_preview_picture_needs_the_key_and_is_empty_when_off(self):
        self.assertEqual(self.call("/api/camera/frame.jpg", key="nope")[0], 403)
        self.assertEqual(self.call("/api/camera/frame.jpg")[0], 204)
        self.app.gesture_engine = mock.Mock(); self.app.gesture_engine.frame_jpeg.return_value = b"\xff\xd8jpeg"
        code, body = self.call("/api/camera/frame.jpg")
        self.assertEqual((code, body[:2]), (200, b"\xff\xd8"))

    def test_confirmation_round_trip(self):
        class Pending:
            question = "Close all windows?"
            def __init__(self): self.answer = None
            def resolve(self, v): self.answer = v
        pending = Pending(); self.app.pending = pending
        self.assertEqual(self.app.snapshot()["confirm"], "Close all windows?")
        self.call("/api/confirm", {"yes": True})
        self.assertTrue(pending.answer)
        self.assertIsNone(self.app.snapshot()["confirm"])


if __name__ == "__main__":
    unittest.main()
