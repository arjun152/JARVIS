import math
import random
import unittest

from gesture import classify as C
from gesture.tracker import GestureTracker

# A simple flat hand, upright, palm to the camera. Units: palm size (wrist to middle-finger base) = 0.2.
BASES = {"index": (-0.06, 0.19), "middle": (-0.01, 0.20), "ring": (0.04, 0.19), "pinky": (0.085, 0.17)}
SPLAY = {"index": -0.15, "middle": 0.0, "ring": 0.10, "pinky": 0.25}
LENGTH = {"index": 1.0, "middle": 1.08, "ring": 1.0, "pinky": 0.8}
THUMB_BASE = (-0.085, 0.08)


def unit(u, v):
    n = math.hypot(u, v)
    return u / n, v / n


def make_hand(out=(), thumb="curl", pinch=False, rotate=0.0, jitter=0.0, seed=1, spread=True):
    """21 landmarks in image coordinates (y down). `out` lists the fingers that are straight."""
    rng = random.Random(seed)
    pts = {0: (0.0, 0.0), 1: (-0.05, 0.03), 2: THUMB_BASE}
    for name, (i0, i1, i2, i3) in C.FINGERS.items():
        bu, bv = BASES[name]
        du, dv = unit(SPLAY[name] * (1.6 if spread and name in ("index",) and "middle" in out else 1.0), 1.0)
        pts[i0] = (bu, bv)
        if name in out:
            ln = LENGTH[name]
            pts[i1] = (bu + 0.09 * ln * du, bv + 0.09 * ln * dv)
            pts[i2] = (bu + 0.145 * ln * du, bv + 0.145 * ln * dv)
            pts[i3] = (bu + 0.19 * ln * du, bv + 0.19 * ln * dv)
        else:                                               # curled: seen from the front it folds back toward the palm
            pts[i1] = (bu + 0.05 * du, bv + 0.05 * dv)
            pts[i2] = (bu + 0.045 * du, bv + 0.045 * dv)
            pts[i3] = (bu + 0.015 * du, bv + 0.015 * dv)
    if thumb in ("side", "up", "down"):
        tdir = {"side": (-0.89, 0.45), "up": (-0.1, 1.0), "down": (-0.1, -1.0)}[thumb]
        tu, tv = unit(*tdir)
        pts[3] = (THUMB_BASE[0] + 0.07 * tu, THUMB_BASE[1] + 0.07 * tv)
        pts[4] = (pts[3][0] + 0.06 * tu, pts[3][1] + 0.06 * tv)
    else:                                                   # curled across the palm
        pts[3] = (-0.045, 0.085)
        pts[4] = (-0.03, 0.12)
    if pinch:                                               # thumb tip meets the index tip
        pts[4] = (pts[8][0] + 0.012, pts[8][1] - 0.005)
        pts[3] = ((pts[4][0] + THUMB_BASE[0]) / 2 - 0.02, (pts[4][1] + THUMB_BASE[1]) / 2)
    ang = math.radians(rotate)
    out_pts = []
    for i in range(21):
        u, v = pts[i]
        u, v = u + rng.uniform(-jitter, jitter), v + rng.uniform(-jitter, jitter)
        ru, rv = u * math.cos(ang) - v * math.sin(ang), u * math.sin(ang) + v * math.cos(ang)
        out_pts.append((0.5 + ru, 0.85 - rv))               # image coordinates: y grows downward
    return out_pts


POSES = {
    "open_palm": dict(out=("index", "middle", "ring", "pinky"), thumb="side"),
    "fist": dict(out=(), thumb="curl"),
    "thumb_up": dict(out=(), thumb="up"),
    "thumb_down": dict(out=(), thumb="down"),
    "point": dict(out=("index",), thumb="curl"),
    "victory": dict(out=("index", "middle"), thumb="curl"),
    "ok": dict(out=("middle", "ring", "pinky"), thumb="curl", pinch=True),
    "call": dict(out=("pinky",), thumb="side"),
    "three": dict(out=("index", "middle", "ring"), thumb="curl"),
    "four": dict(out=("index", "middle", "ring", "pinky"), thumb="curl"),
    "rock": dict(out=("index", "pinky"), thumb="curl"),
    "l_shape": dict(out=("index",), thumb="side"),
}


class ClassifierTests(unittest.TestCase):
    def test_every_pose_is_recognised(self):
        for name, pose in POSES.items():
            self.assertEqual(C.classify(make_hand(**pose)), name, name)

    def test_small_rotations_and_jitter_do_not_change_the_answer(self):
        for name, pose in POSES.items():
            for rotate in (-20, -10, 10, 20):
                for seed in range(4):
                    got = C.classify(make_hand(rotate=rotate, jitter=0.004, seed=seed, **pose))
                    self.assertEqual(got, name, f"{name} rotated {rotate} seed {seed} -> {got}")

    def test_a_relaxed_hand_is_not_a_command(self):
        # three fingers half out and a loose thumb: should not trigger anything
        self.assertEqual(C.classify(make_hand(out=("index", "ring"), thumb="curl")), "none")

    def test_works_for_any_hand_size(self):
        big = [(0.5 + (x - 0.5) * 1.8, 0.85 + (y - 0.85) * 1.8) for x, y in make_hand(**POSES["victory"])]
        small = [(0.5 + (x - 0.5) * 0.5, 0.85 + (y - 0.85) * 0.5) for x, y in make_hand(**POSES["victory"])]
        self.assertEqual(C.classify(big), "victory"); self.assertEqual(C.classify(small), "victory")

    def test_pinch_hysteresis_constants(self):
        self.assertLess(C.PINCH_PRESS, C.PINCH_RELEASE)
        self.assertLess(C.hand_state(make_hand(**POSES["ok"]))["pinch"], C.PINCH_PRESS)


class TrackerTests(unittest.TestCase):
    def run_signs(self, signs, fps=15, hold=0.7):
        tr, events, t = GestureTracker(hold=hold), [], 0.0
        for g, secs in signs:
            for _ in range(int(secs * fps)):
                events += [(round(t, 2), e.name) for e in tr.feed(t, g, (0.5, 0.5))]
                t += 1 / fps
        return events

    def test_a_sign_must_be_held(self):
        self.assertEqual(self.run_signs([("fist", 0.4), (None, 1)]), [])
        names = [n for _, n in self.run_signs([("fist", 1.5), (None, 1)])]
        self.assertEqual(names, ["fist"])                                     # once, not repeatedly

    def test_one_frame_flicker_does_not_break_a_hold(self):
        signs = [("open_palm", 0.5), ("fist", 1 / 15), ("open_palm", 0.5)]
        self.assertEqual([n for _, n in self.run_signs(signs)], ["open_palm"])

    def test_volume_signs_repeat_while_held(self):
        names = [n for _, n in self.run_signs([("thumb_up", 3.0)])]
        self.assertGreaterEqual(len(names), 3)
        self.assertEqual(set(names), {"thumb_up"})

    def test_hand_passing_through_does_nothing(self):
        self.assertEqual(self.run_signs([("fist", 0.2), ("point", 0.2), ("victory", 0.2), ("ok", 0.2)]), [])

    def test_swipes_and_direction(self):
        for end, name in ((0.9, "swipe_right"), (0.1, "swipe_left")):
            tr, events = GestureTracker(), []
            start = 0.5 - (end - 0.5)
            for i in range(10):
                x = start + (end - start) * i / 9
                events += [e.name for e in tr.feed(i / 15, "none", (x, 0.5))]
            self.assertIn(name, events)

    def test_slow_drift_or_vertical_motion_is_not_a_swipe(self):
        tr, events = GestureTracker(), []
        for i in range(30):
            events += [e.name for e in tr.feed(i / 15, "none", (0.4 + i * 0.004, 0.5))]
        for i in range(10):
            events += [e.name for e in tr.feed(3 + i / 15, "none", (0.5, 0.2 + i * 0.07))]
        self.assertFalse([e for e in events if e.startswith("swipe")])


if __name__ == "__main__":
    unittest.main()


# ---------------- the camera engine, with a fake camera and a fake hand finder ----------------
try:
    import cv2
    import numpy as np
except Exception:                                           # pragma: no cover
    cv2 = None

from unittest import mock

from gesture import camera as cam
from gesture.actions import GestureActions
from gesture.engine import GestureEngine


class FakeCamera:
    def __init__(self, fail=False): self.fail, self.released = fail, False
    def read(self):
        return (False, None) if self.fail else (True, np.zeros((480, 640, 3), dtype=np.uint8))
    def release(self): self.released = True


class FakeDetector:
    def __init__(self): self.script = []
    def detect(self, frame, t_ms): return self.script.pop(0) if self.script else None


@unittest.skipIf(cv2 is None, "OpenCV not installed")
class EngineTests(unittest.TestCase):
    def make(self, cfg=None):
        self.events, self.t = [], [0.0]
        def clock():
            self.t[0] += 1 / 15
            return self.t[0]
        self.det, self.cam = FakeDetector(), FakeCamera()
        eng = GestureEngine(cfg or {"gestures": {"hold_seconds": 0.7}}, lambda n, i: self.events.append((n, i)),
                            camera_factory=lambda s: self.cam, detector_factory=lambda: self.det, clock=clock, sleep=lambda s: None)
        eng._camera, eng._detector = self.cam, self.det
        return eng

    def feed(self, eng, hands):
        # a 640x480 picture reports x as a share of the width, so squeeze the square test hands the same way
        self.det.script = [h and [(0.5 + (x - 0.5) * 0.75, y) for x, y in h] for h in hands]
        for _ in range(len(hands)):
            self.assertTrue(eng.step())

    def names(self):
        return [n for n, _ in self.events if not n.startswith("mouse_")]

    def test_a_held_sign_becomes_one_event(self):
        eng = self.make()
        self.feed(eng, [make_hand(**POSES["thumb_up"])] * 14 + [None] * 6)
        self.assertEqual(self.names(), ["thumb_up"])
        self.assertEqual(eng.status()["last"], "Thumbs up")

    def test_no_hand_no_events(self):
        eng = self.make()
        self.feed(eng, [None] * 40)
        self.assertEqual(self.events, [])
        self.assertFalse(eng.hand)

    def test_air_mouse_moves_clicks_and_lets_go(self):
        eng = self.make()
        eng.set_mouse_mode(True)
        point = make_hand(**POSES["point"])
        pinch = make_hand(out=("index",), thumb="curl", pinch=True)
        self.feed(eng, [point] * 3 + [pinch] * 3 + [point] * 3)
        kinds = [n for n, _ in self.events]
        self.assertEqual(kinds.count("mouse_down"), 1)
        self.assertEqual(kinds.count("mouse_up"), 1)
        self.assertGreater(kinds.count("mouse_move"), 5)
        moves = [i for n, i in self.events if n == "mouse_move"]
        self.assertTrue(all(0 <= m["x"] <= 1 and 0 <= m["y"] <= 1 for m in moves))

    def test_losing_the_hand_mid_click_releases_the_button(self):
        eng = self.make()
        eng.set_mouse_mode(True)
        self.feed(eng, [make_hand(out=("index",), thumb="curl", pinch=True)] * 3 + [None] * 2)
        self.assertEqual([n for n, _ in self.events].count("mouse_up"), 1)

    def test_in_mouse_mode_other_signs_are_ignored_but_call_me_exits(self):
        eng = self.make()
        eng.set_mouse_mode(True)
        self.feed(eng, [make_hand(**POSES["fist"])] * 14)
        self.assertEqual(self.names(), [])
        self.feed(eng, [make_hand(**POSES["call"])] * 24)        # the old sign must clear, then the new one is held
        self.assertEqual(self.names(), ["call"])

    def test_air_mouse_scrolls_with_two_fingers(self):
        eng = self.make()
        eng.set_mouse_mode(True)
        hand = make_hand(**POSES["victory"])
        self.feed(eng, [[(x, y - i * 0.02) for x, y in hand] for i in range(8)])
        notches = [i["notches"] for n, i in self.events if n == "mouse_scroll"]
        self.assertTrue(notches and all(n > 0 for n in notches))

    def test_air_mouse_right_clicks_once_and_pointing_never_does(self):
        eng = self.make()
        eng.set_mouse_mode(True)
        self.feed(eng, [make_hand(**POSES["point"])] * 5)
        self.assertNotIn("mouse_right", [n for n, _ in self.events])
        hand = make_hand(out=("index", "ring", "pinky"), thumb="curl")
        hand[4] = hand[12]
        self.feed(eng, [hand] * 5)
        self.assertEqual([n for n, _ in self.events].count("mouse_right"), 1)

    def test_middle_pinch_is_not_ok_even_with_the_index_close_by(self):
        hand = make_hand(out=("index", "middle", "ring", "pinky"), thumb="curl")
        tip = hand[12]
        hand[4], hand[8] = tip, (tip[0] - 0.04, tip[1])          # index tip within pinch range too
        self.assertEqual(C.classify(hand), "middle_pinch")
        eng = self.make()
        eng.set_mouse_mode(True)
        self.feed(eng, [hand] * 5)
        kinds = [n for n, _ in self.events]
        self.assertEqual(kinds.count("mouse_right"), 1)
        self.assertNotIn("mouse_down", kinds)

    def test_camera_that_stops_ends_cleanly(self):
        eng = self.make()
        self.cam.fail = True
        results = [eng.step() for _ in range(45)]
        self.assertFalse(results[-1])
        self.assertIn("stopped", eng.error)

    def test_preview_only_exists_after_it_is_asked_for(self):
        eng = self.make()
        self.feed(eng, [make_hand(**POSES["fist"])] * 2)
        self.assertIsNone(eng.frame_jpeg())                  # first ask switches the preview on
        self.feed(eng, [make_hand(**POSES["fist"])] * 2)
        jpeg = eng.frame_jpeg()
        self.assertTrue(jpeg and jpeg[:2] == b"\xff\xd8")

    def test_start_and_stop_in_a_thread(self):
        eng = GestureEngine({"gestures": {}}, lambda n, i: None, camera_factory=lambda s: FakeCamera(),
                            detector_factory=lambda: FakeDetector(), sleep=lambda s: __import__("time").sleep(0.005))
        eng.start(0)
        for _ in range(100):
            if eng.running:
                break
            __import__("time").sleep(0.02)
        self.assertTrue(eng.running)
        eng.stop()
        self.assertFalse(eng.running)


class NewControlTests(unittest.TestCase):
    def swipe(self, gesture, start, end):
        tr, events = GestureTracker(), []
        for i in range(10):
            events += [e.name for e in tr.feed(i / 15, gesture, (0.5, start + (end - start) * i / 9))]
        return events

    def test_vertical_swipes_need_an_open_hand(self):
        self.assertEqual(self.swipe("open_palm", 0.8, 0.2), ["swipe_up"])
        self.assertEqual(self.swipe("open_palm", 0.2, 0.8), ["swipe_down"])
        self.assertEqual(self.swipe("fist", 0.2, 0.8), [])

    def test_modes_change_what_swipes_and_thumbs_do(self):
        act = GestureActions(mock.Mock(), lambda: {"gestures": {}}, lambda: None, lambda a: None, lambda t: None)
        ran = []
        real = act._run
        act._run = lambda a: real(a) if a in ("presentation", "brightness") else ran.append(a)
        for name in ("swipe_right", "rock", "swipe_right", "thumb_up", "l_shape", "thumb_up"):
            act.handle(name)
        self.assertEqual(ran, ["next_track", "next_slide", "volume_up", "brightness_up"])


class SourceTests(unittest.TestCase):
    def test_sources(self):
        self.assertEqual(cam.parse_source("1"), 1)
        self.assertEqual(cam.parse_source(" 0 "), 0)
        self.assertEqual(cam.parse_source("http://192.168.1.5:8080/video"), "http://192.168.1.5:8080/video")
        with self.assertRaises(ValueError):
            cam.parse_source("file:///etc/passwd")
        with self.assertRaises(ValueError):
            cam.parse_source("rm -rf")


class ActionTests(unittest.TestCase):
    def make(self, cfg=None, pending=None):
        self.said, self.answers = [], []
        self.ctl = mock.Mock()
        return GestureActions(self.ctl, lambda: cfg or {"gestures": {}}, lambda: pending, self.answers.append, self.said.append)

    def test_thumbs_change_the_volume_by_a_step(self):
        from automation import system_controls
        act = self.make({"gestures": {"volume_step": 7}})
        with mock.patch.object(system_controls, "get_volume", return_value=40), mock.patch.object(system_controls, "set_volume", side_effect=lambda v: v) as sv:
            act.handle("thumb_up"); act.handle("thumb_down")
        self.assertEqual([c.args[0] for c in sv.call_args_list], [47, 33])

    def test_volume_never_leaves_0_to_100(self):
        from automation import system_controls
        act = self.make()
        with mock.patch.object(system_controls, "get_volume", return_value=98), mock.patch.object(system_controls, "set_volume", side_effect=lambda v: v) as sv:
            act.handle("thumb_up")
        self.assertEqual(sv.call_args.args[0], 100)

    def test_open_palm_stops_and_victory_takes_a_screenshot(self):
        act = self.make()
        act.handle("open_palm"); act.handle("victory")
        self.ctl.stop.assert_called_once()
        self.ctl.submit.assert_called_once_with("take a screenshot")

    def test_a_waiting_question_is_answered_by_ok_or_open_palm(self):
        act = self.make(pending=object())
        act.handle("ok"); act.handle("open_palm")
        self.assertEqual(self.answers, [True, False])
        self.ctl.stop.assert_not_called()

    def test_gestures_can_be_remapped_or_switched_off(self):
        act = self.make({"gestures": {"map": {"fist": "stop", "victory": ""}}})
        act.handle("fist"); act.handle("victory")
        self.ctl.stop.assert_called_once()
        self.ctl.submit.assert_not_called()

    def test_nothing_dangerous_is_mapped_by_default(self):
        from gesture.actions import DEFAULT_MAP
        self.assertFalse({"close", "delete", "shutdown", "send"} & set(DEFAULT_MAP.values()))
