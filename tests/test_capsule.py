import unittest

from core import config as config_mod
from ui import capsule
from ui.capsule import IDLE_W, CapsuleModel, caption_for, ellipsize
from voice.interrupt import VoiceGate
import copy


class CapsuleModelTests(unittest.TestCase):
    def test_grows_when_active_and_shrinks_after_hold(self):
        m = CapsuleModel(hold_seconds=3.0)
        t = 100.0
        m.update("thinking", 0.0, [], "Reading the screen", t)
        for i in range(60):
            f = m.step(t + i / 30)
        self.assertGreater(f["width"], 190)
        m.update("idle", 0.0, [], "", t + 2)
        self.assertTrue(m.expanded(t + 2.5))            # still big within the hold time
        self.assertFalse(m.expanded(t + 6))
        for i in range(90):
            f = m.step(t + 6 + i / 30)
        self.assertLess(f["width"], IDLE_W + 5)

    def test_moods_follow_what_is_happening(self):
        m = CapsuleModel(hold_seconds=3.0)
        m.update("idle", 0.0, [], "", 0.0)
        m.update("listening", 0.5, [], "Listening", 10.0)
        self.assertEqual(m.look(10.5), ("wake", "Yes?"))
        self.assertEqual(m.look(12.0)[0], "listen")
        m.update("speaking", 0.0, [], "You're welcome.", 13.0)
        self.assertEqual(m.look(13.0)[0], "love")
        m.update("idle", 0.0, [], "", 14.0)
        self.assertEqual(m.look(14.5), ("done", "Done"))
        self.assertEqual(m.look(14.0 + capsule.SLEEP_AFTER + 1)[0], "sleep")

    def test_resting_pill_hardly_changes(self):
        m = CapsuleModel()
        m.update("idle", 0.0, [], "", 0.0)
        m._next_antic = float("inf")                                      # random expressions aside
        frames = [m.step(i * 0.15) for i in range(200)]                   # 30 seconds
        changes = sum(a != b for a, b in zip(frames, frames[1:]))
        self.assertLess(changes, 25)                                      # only the odd blink

    def test_every_mood_draws(self):
        for mood in ("idle", "wake", "listen", "think", "speak", "done", "laugh", "oops", "sleep", "huh",
                     "love", "sneeze"):
            for i in range(12):
                pose = capsule.pose_for(mood, i * 0.2, i * 0.2)
                frame = {"width": 150, "mood": mood, "pose": pose, "caption": "Hi", "reveal": 1.0}
                self.assertEqual(capsule.render(frame).size, (capsule.CANVAS_W, capsule.CANVAS_H))

    def test_captions(self):
        self.assertEqual(caption_for("listening"), "Listening")
        self.assertEqual(caption_for("thinking", step="Reading the screen"), "Reading the screen")
        self.assertEqual(caption_for("speaking", reply_tail="Done."), "Done.")
        self.assertEqual(len(ellipsize("x" * 200, 30)), 30)


class CapsuleLookTests(unittest.TestCase):
    def frame(self, state="listening", caption="Listening"):
        m = CapsuleModel()
        m.update(state, 0.6, [0.7] * 32, caption, 1.0)
        for i in range(90):
            f = m.step(1.0 + i / 60)
        return f

    def test_renders_right_size_and_transparent_corners(self):
        img = capsule.render(self.frame())
        self.assertEqual(img.size, (capsule.CANVAS_W, capsule.CANVAS_H))
        self.assertEqual(img.getpixel((0, 0))[3], 0)                           # nothing painted outside the pill

    def test_edges_are_antialiased(self):
        """A smooth edge has many in-between alpha values; a jagged one has only fully on or fully off."""
        img = capsule.render(self.frame())
        row = [img.getpixel((x, capsule.CANVAS_H // 2))[3] for x in range(img.width)]
        self.assertGreater(len({a for a in row if 0 < a < 255}), 3)

    def test_scaled_for_high_dpi(self):
        self.assertEqual(capsule.render(self.frame(), 1.5).size, (round(capsule.CANVAS_W * 1.5), round(capsule.CANVAS_H * 1.5)))

    def test_idle_plays_every_expression_and_work_stops_it(self):
        m = CapsuleModel()
        m.update("idle", 0.0, [], "", 0.0)
        seen = set()
        for i in range(int(capsule.SLEEP_AFTER * 30)):
            f = m.step(i / 30)
            capsule.render(f)
            seen.add(m.antic)
        self.assertEqual(seen - {None}, set(capsule.ANTICS))
        for name, (_, seconds, _moves) in capsule.ANTICS.items():
            self.assertEqual(capsule.antic_frame(name, seconds)[1][:6], (1, 1, 0, 0, 0, 0))
        m.antic = "dance"
        m.update("listening", 0.0, [], "", 200.0)
        m.step(200.0)
        self.assertIsNone(m.antic)

    def test_no_overshoot_flicker(self):
        m = CapsuleModel()
        m.update("thinking", 0.0, [], "Reading the screen", 0.0)
        widest = 0.0
        for i in range(240):
            f = m.step(i / 60)
            widest = max(widest, f["width"])
        self.assertLess(widest, m.goal_width(4.0) * 1.08)                       # settles without a big bounce


class VoiceGateTests(unittest.TestCase):
    def run_gate(self, gate, readings, speaking=True, active=True):
        fired = []
        for i, rms in enumerate(readings):
            if gate.feed(rms, i * 0.04, active, speaking):
                fired.append(i)
        return fired

    def test_fires_once_on_sustained_speech(self):
        g = VoiceGate()
        quiet = [0.004] * 50
        speech = [0.12] * 30                      # 1.2 s of talking
        self.assertEqual(len(self.run_gate(g, quiet + speech)), 1)

    def test_short_noise_does_not_fire(self):
        g = VoiceGate()
        self.assertEqual(self.run_gate(g, [0.004] * 30 + [0.2] * 3 + [0.004] * 30), [])

    def test_steady_echo_does_not_fire_but_louder_speech_does(self):
        g = VoiceGate()
        echo = [0.03] * 200                       # JARVIS's own voice leaking into the mic
        self.assertEqual(self.run_gate(g, echo), [])
        self.assertEqual(len(self.run_gate(g, [0.03] * 20 + [0.25] * 30)), 1)

    def test_inactive_never_fires(self):
        self.assertEqual(self.run_gate(VoiceGate(), [0.5] * 100, active=False), [])

    def test_sensitivity_changes_the_bar(self):
        low, high = VoiceGate(0.5), VoiceGate(2.0)
        self.assertGreater(low.trigger_level(True), high.trigger_level(True))


class CapsuleConfigTests(unittest.TestCase):
    def test_defaults_valid(self):
        self.assertEqual(config_mod.validate(copy.deepcopy(config_mod.DEFAULTS)), [])
        bad = copy.deepcopy(config_mod.DEFAULTS); bad["capsule"]["interrupt_sensitivity"] = 99
        self.assertTrue(config_mod.validate(bad))


if __name__ == "__main__":
    unittest.main()
