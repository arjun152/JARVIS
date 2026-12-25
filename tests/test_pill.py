import copy
import unittest
from unittest import mock

from core import config as config_mod
from ui import pill, webapp
from ui.pill import PillPolicy


def policy(**over):
    cfg = {"enabled": True, "show_on": "wake", "collapse_terminal": True, "idle_hold_seconds": 3.0}
    cfg.update(over)
    return PillPolicy(lambda: cfg), cfg


class PolicyTests(unittest.TestCase):
    def test_hidden_until_hey_jarvis(self):
        p, _ = policy()
        self.assertFalse(p.should_show("idle", False, 0))
        self.assertFalse(p.should_show("thinking", False, 1))         # a typed command: no pill

    def test_wake_word_shows_the_pill_and_keeps_the_window(self):
        p, _ = policy()
        self.assertFalse(p.voice_start("wake", 10.0))                  # False = leave the window alone
        self.assertTrue(p.should_show("listening", False, 10.1))

    def test_hotkey_minimises_but_does_not_show_the_pill_by_default(self):
        p, _ = policy()
        self.assertTrue(p.voice_start("manual", 10.0))
        self.assertFalse(p.should_show("listening", False, 10.1))

    def test_voice_mode_shows_the_pill_for_the_hotkey_too(self):
        p, _ = policy(show_on="voice")
        p.voice_start("manual", 10.0)
        self.assertTrue(p.should_show("listening", False, 10.1))

    def test_pill_goes_away_after_the_conversation(self):
        p, _ = policy()
        p.voice_start("wake", 10.0)
        self.assertTrue(p.should_show("speaking", False, 12.0))
        self.assertTrue(p.should_show("idle", False, 12.5))            # still folding away
        self.assertFalse(p.should_show("idle", False, 12.0 + 3.0 + pill.LINGER_SECONDS + 0.1))
        self.assertFalse(p.should_show("idle", False, 99.0))           # and it stays gone

    def test_an_open_conversation_keeps_the_pill(self):
        p, _ = policy()
        p.voice_start("wake", 10.0)
        self.assertTrue(p.should_show("idle", True, 60.0))             # session open: still listening for follow-ups

    def test_a_pill_that_was_never_needed_does_not_linger_forever(self):
        p, _ = policy()
        p.voice_start("wake", 10.0)
        self.assertFalse(p.should_show("idle", False, 10.0 + 3.0 + pill.LINGER_SECONDS + 0.1))

    def test_right_click_hides_it_until_next_time(self):
        p, _ = policy()
        p.voice_start("wake", 10.0)
        p.dismiss()
        self.assertFalse(p.should_show("listening", False, 10.5))
        p.voice_start("wake", 20.0)
        self.assertTrue(p.should_show("listening", False, 20.1))

    def test_always_mode_is_the_old_behaviour(self):
        p, _ = policy(show_on="always")
        self.assertTrue(p.should_show("idle", False, 0))

    def test_disabled_means_never(self):
        p, _ = policy(enabled=False)
        self.assertFalse(p.voice_start("wake", 1.0))
        self.assertFalse(p.should_show("listening", False, 1.1))

    def test_minimising_can_be_switched_off(self):
        p, _ = policy(collapse_terminal=False)
        self.assertFalse(p.voice_start("wake", 1.0))

    def test_unknown_mode_falls_back_to_wake(self):
        p, _ = policy(show_on="banana")
        self.assertEqual(p.mode(), "wake")

    def test_config_default_and_validation(self):
        cfg = copy.deepcopy(config_mod.DEFAULTS)
        self.assertEqual(cfg["capsule"]["show_on"], "wake")
        self.assertEqual(config_mod.validate(cfg), [])
        cfg["capsule"]["show_on"] = "sometimes"
        self.assertTrue(config_mod.validate(cfg))


class FakeCapsule:
    def __init__(self): self.visible, self.updates = False, 0
    def set_visible(self, on): self.visible = bool(on)
    def update(self, *a): self.updates += 1
    def stop(self): pass


class FakeVoice:
    def __init__(self, cfg): self.cfg = cfg


class FakeCtl:
    def __init__(self, cfg):
        self.voice, self.recording, self.busy, self.session_active = FakeVoice(cfg), False, False, False
        self.agent = mock.Mock()
        self.submitted = []

    def submit(self, text): self.submitted.append(text)


class AppWindowTests(unittest.TestCase):
    """The real WebApp code path, with the Windows window calls replaced by recorders."""

    def setUp(self):
        self.cfg = copy.deepcopy(config_mod.DEFAULTS)
        self.ctl = FakeCtl(self.cfg)
        self.app = webapp.WebApp(self.ctl)
        self.app.capsule = FakeCapsule()
        self.app.hwnd = 1234
        self.minimised = []
        patches = [mock.patch.object(webapp.dock, "available", lambda: True),
                   mock.patch.object(webapp.dock, "is_minimized", lambda h: False),
                   mock.patch.object(webapp.dock, "minimize", lambda h: self.minimised.append(h))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def frame(self, state):
        self.app.drive_capsule(state, 0.0, [])
        return self.app.capsule.visible

    def test_typing_does_not_minimise_and_shows_no_pill(self):
        self.assertFalse(self.frame("idle"))
        self.assertFalse(self.frame("thinking"))
        self.assertFalse(self.frame("speaking"))
        self.assertEqual(self.minimised, [])

    def test_hey_jarvis_shows_the_pill_without_minimising(self):
        self.app.handle_event("wake", True)
        self.assertEqual(self.minimised, [])
        self.assertTrue(self.frame("listening"))

    def test_right_ctrl_minimises_without_a_pill(self):
        self.app.handle_event("voice_start", "manual")
        self.assertEqual(self.minimised, [1234])
        self.assertFalse(self.frame("listening"))

    def test_typing_after_a_voice_command_still_does_not_minimise_again(self):
        self.app.handle_event("wake", True)
        self.minimised.clear()
        self.app.submit("what time is it")
        self.assertEqual(self.minimised, [])

    def test_already_minimised_window_is_left_alone(self):
        with mock.patch.object(webapp.dock, "is_minimized", lambda h: True):
            self.app.handle_event("wake", True)
        self.assertEqual(self.minimised, [])

    def test_collapse_can_be_turned_off(self):
        self.cfg["capsule"]["collapse_terminal"] = False
        self.app.handle_event("wake", True)
        self.assertEqual(self.minimised, [])

    def test_no_capsule_available_means_no_minimising(self):
        self.app.capsule = None                               # e.g. Pillow missing: nothing to see, so do not hide the window
        self.app.handle_event("wake", True)
        self.assertEqual(self.minimised, [])

    def test_feature_switch_reports_enabled_not_momentary_visibility(self):
        self.assertTrue(self.app.snapshot()["capsule"])
        self.app.set_capsule(False)
        self.assertFalse(self.app.snapshot()["capsule"])
        self.assertFalse(self.frame("listening"))


if __name__ == "__main__":
    unittest.main()
