import math
import time
import unittest
from unittest import mock

from automation import pointer


class FakeScreen:
    """Stands in for Windows, and records what the pointer did."""

    def __init__(self, take_over=False):
        self.moves, self.draws, self.hidden, self.calls, self.take_over = [], 0, 0, 0, take_over

    def window(self):
        return object()

    def draw(self, hwnd, x, y, image):
        self.draws += 1

    def move(self, hwnd, x, y):
        self.moves.append((x, y))

    def hide(self, hwnd):
        self.hidden += 1

    def pump(self):
        pass

    def cursor(self):
        self.calls += 1
        return (500, 500) if self.take_over and self.calls > 3 else (100, 100)

    def size(self):
        return 1920, 1080

    def scale(self):
        return 1.0


class PlainMathsTests(unittest.TestCase):
    def test_path_starts_and_ends_exactly(self):
        self.assertEqual(pointer.path((10, 20), (900, 700), 0), (10, 20))
        self.assertEqual(pointer.path((10, 20), (900, 700), 1), (900, 700))

    def test_longer_moves_take_longer_but_never_drag(self):
        self.assertLess(pointer.glide_time(50, 0.45), pointer.glide_time(1500, 0.45))
        self.assertLessEqual(pointer.glide_time(99999, 0.45), 0.9)

    def test_label_flips_near_the_edges(self):
        self.assertEqual(pointer.label_side(100, 100, 1.0, (1920, 1080)), (False, False))
        self.assertEqual(pointer.label_side(1900, 1060, 1.0, (1920, 1080)), (True, True))

    def test_web_element_to_screen(self):
        metrics = [0, 0, 1000, 800, 1000, 700, 1.5]
        box = {"x": 10, "y": 20, "width": 100, "height": 30}
        self.assertEqual(pointer.element_rect(box, metrics), (15, 180, 150, 45))


class PointerThreadTests(unittest.TestCase):
    def run_show(self, screen, **kw):
        p = pointer._Pointer(lambda: screen)
        with mock.patch.object(pointer, "_pointer", p), mock.patch.object(pointer, "available", lambda: True):
            result = pointer.show(900, 600, "Clicking", **kw)
            time.sleep(0.4)
        return p, result

    def test_glides_to_the_target(self):
        screen = FakeScreen()
        _p, ok = self.run_show(screen, click=True)
        self.assertTrue(ok)
        self.assertGreater(len(screen.moves), 8)                               # many small steps, not a jump
        end = (screen.moves[-1][0] + pointer.TIP, screen.moves[-1][1] + pointer.TIP)
        self.assertLess(math.dist(end, (900, 600)), 2)

    def test_moving_your_mouse_takes_over(self):
        _p, ok = self.run_show(FakeScreen(take_over=True))
        self.assertFalse(ok)

    def test_it_leaves_the_screen_when_done(self):
        screen = FakeScreen()
        with mock.patch.object(pointer, "LINGER", 0.1):
            self.run_show(screen)
        self.assertGreaterEqual(screen.hidden, 3)

    def test_does_nothing_when_turned_off(self):
        with mock.patch.dict(pointer._settings, {"enabled": False}):
            self.assertTrue(pointer.show(1, 1, "x", click=True))
            with pointer.working("Typing"):
                pass


if __name__ == "__main__":
    unittest.main()
