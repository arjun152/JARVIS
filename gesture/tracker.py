"""Turns a stream of per-frame gestures into deliberate actions: a sign must be HELD for a moment (so a hand passing
through the picture does nothing), volume signs repeat while held, and a quick side-to-side wave is a swipe."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass

REPEATING = {"thumb_up", "thumb_down"}


@dataclass
class Event:
    name: str
    kind: str = "gesture"            # "gesture" (held sign) or "swipe"


class GestureTracker:
    def __init__(self, hold: float = 0.7, repeat: float = 0.6, window: float = 0.35,
                 swipe_dx: float = 0.30, swipe_time: float = 0.6, swipe_cooldown: float = 1.2):
        self.hold, self.repeat, self.window = hold, repeat, window
        self.swipe_dx, self.swipe_time, self.swipe_cooldown = swipe_dx, swipe_time, swipe_cooldown
        self._frames: deque = deque()
        self._path: deque = deque()
        self.stable = "none"
        self._since = 0.0
        self._fired = False
        self._last_fire = 0.0
        self._swipe_until = 0.0

    def reset(self) -> None:
        self._frames.clear(); self._path.clear()
        self.stable, self._fired = "none", False

    def feed(self, t: float, gesture: str | None, wrist: tuple | None) -> list[Event]:
        out: list[Event] = []
        self._frames.append((t, gesture or "none"))
        while self._frames and t - self._frames[0][0] > self.window:
            self._frames.popleft()
        name, count = Counter(g for _, g in self._frames).most_common(1)[0]
        now_stable = name if count / len(self._frames) >= 0.6 else "none"      # ignore one-frame flickers
        if now_stable != self.stable:
            self.stable, self._since, self._fired = now_stable, t, False
        if self.stable != "none" and t >= self._swipe_until:
            if not self._fired and t - self._since >= self.hold:
                out.append(Event(self.stable)); self._fired, self._last_fire = True, t
            elif self._fired and self.stable in REPEATING and t - self._last_fire >= self.repeat:
                out.append(Event(self.stable)); self._last_fire = t
        # swipe: the wrist travels far and quickly across the picture, mostly sideways
        if wrist is None:
            self._path.clear()
        else:
            self._path.append((t, wrist[0], wrist[1], gesture in ("open_palm", "four")))
            while self._path and t - self._path[0][0] > self.swipe_time:
                self._path.popleft()
            if len(self._path) >= 4 and t >= self._swipe_until:
                dx, dy = self._path[-1][1] - self._path[0][1], self._path[-1][2] - self._path[0][2]
                steps = [b[1] - a[1] for a, b in zip(self._path, list(self._path)[1:])]
                same = sum(1 for s in steps if s * dx > 0) / len(steps)
                if abs(dx) >= self.swipe_dx and abs(dy) < 0.6 * abs(dx) and same >= 0.7:
                    out.append(Event("swipe_right" if dx > 0 else "swipe_left", "swipe"))
                    self._swipe_until = t + self.swipe_cooldown
                    self._path.clear(); self._fired = True
                elif abs(dy) >= self.swipe_dx * 0.9 and abs(dx) < 0.6 * abs(dy) and sum(q[3] for q in self._path) >= 0.6 * len(self._path):
                    # up and down only counts with an open hand, so raising or lowering your hand does nothing
                    out.append(Event("swipe_down" if dy > 0 else "swipe_up", "swipe"))
                    self._swipe_until = t + self.swipe_cooldown
                    self._path.clear(); self._fired = True
        return out
