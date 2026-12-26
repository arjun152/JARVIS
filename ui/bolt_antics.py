"""Random expressions for Bolt while the pill is idle. Every move is eased and ends where it began."""
from __future__ import annotations

import math

BLINK = 0.09                    # eyes close and open around a change of eye shape, so it never jumps
_HOPS = ((0, 0), (.25, -8), (.5, 0), (.72, -5), (1, 0))

# name: (eyes borrowed from this mood, seconds, {channel: ((position 0..1, value), ...)})
ANTICS = {
    "look": ("idle", 2.6, {"ex": ((0, 0), (.2, -8), (.4, -8), (.65, 8), (.82, 8), (1, 0))}),
    "blinks": ("idle", 0.8, {"ey": ((0, 1), (.2, .1), (.4, 1), (.6, 1), (.75, .1), (1, 1))}),
    "wink": ("done", 1.4, {"turn": ((0, 0), (.3, -8), (.7, -8), (1, 0))}),
    "giggle": ("laugh", 1.8, {"turn": ((0, 0), (.15, -6), (.3, 6), (.45, -6), (.6, 6), (.75, -4), (1, 0))}),
    "love": ("love", 2.4, {"sx": ((0, 1), (.25, 1.07), (.5, 1), (.75, 1.07), (1, 1)),
                           "sy": ((0, 1), (.25, .94), (.5, 1), (.75, .94), (1, 1))}),
    "curious": ("huh", 2.4, {"turn": ((0, 0), (.3, -13), (.75, -13), (1, 0))}),
    "surprise": ("wake", 1.6, {"dy": ((0, 0), (.25, -10), (.5, 0), (1, 0)),
                               "sy": ((0, 1), (.12, .9), (.25, 1.1), (.55, .92), (.75, 1), (1, 1))}),
    "sneeze": ("sneeze", 2.2, {"sx": ((0, 1), (.4, 1), (.6, 1.14), (.8, 1), (1, 1)),
                               "sy": ((0, 1), (.4, 1.1), (.55, 1.14), (.65, .84), (.8, 1), (1, 1)),
                               "turn": ((0, 0), (.4, 0), (.55, -10), (.65, 9), (.8, 0), (1, 0))}),
    "doze": ("sleep", 2.8, {"sy": ((0, 1), (.4, 1.1), (.6, 1.1), (1, 1)),
                            "sx": ((0, 1), (.4, .93), (.6, .93), (1, 1)),
                            "turn": ((0, 0), (.6, 7), (1, 0))}),
    "dance": ("laugh", 2.4, {"turn": ((0, 0), (.15, -10), (.35, 10), (.55, -10), (.75, 10), (1, 0)),
                             "dy": ((0, 0), (.15, -6), (.25, 0), (.35, -6), (.45, 0), (.55, -6), (.65, 0),
                                    (.75, -6), (1, 0))}),
    "bounce": ("idle", 1.4, {"dy": _HOPS}),
    "nod": ("idle", 1.3, {"dy": ((0, 0), (.25, 6), (.45, 0), (.7, 6), (1, 0))}),
    "shake": ("idle", 1.4, {"dx": ((0, 0), (.2, -6), (.4, 6), (.6, -5), (.8, 4), (1, 0))}),
    "stretch": ("idle", 1.8, {"sx": ((0, 1), (.3, 1.14), (.65, .9), (1, 1)),
                              "sy": ((0, 1), (.3, .86), (.65, 1.12), (1, 1))}),
}


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def _keys(p: float, points) -> float:
    for (a, va), (b, vb) in zip(points, points[1:]):
        if p <= b:
            return va + (vb - va) * _ease((p - a) / (b - a))
    return points[-1][1]


def _q(value: float, step: float) -> float:          # fine steps: smooth, and poses can still be reused
    return round(round(value / step) * step, 3)


def antic_frame(name: str, t: float) -> tuple:
    """(eye mood, pose) at t seconds into the expression. The pose layout matches capsule.pose_for."""
    face, seconds, moves = ANTICS[name]
    p = max(0.0, min(1.0, t / seconds))
    v = {c: _keys(p, moves[c]) if c in moves else rest
         for c, rest in (("sx", 1), ("sy", 1), ("turn", 0), ("dx", 0), ("dy", 0), ("ex", 0), ("ey", 1))}
    mood, sym = face, ()
    if face != "idle":
        edge = min(t, seconds - t)                   # time to the nearer end
        if edge < BLINK:
            mood, v["ey"] = "idle", 1 - 0.9 * _ease(edge / BLINK)
        else:
            if edge < 2 * BLINK:
                v["ey"] = 0.1 + 0.9 * _ease((edge - BLINK) / BLINK)
            grow = _ease((edge - BLINK) / 0.3)       # the little sign pops in and out
            if face == "sneeze":
                grow = _keys(p, ((0, 0), (.58, 0), (.68, 1), (1, 0)))
            if face == "done":                       # a wink has no tick beside it
                grow = 0.0
            sym = (_q(grow, 0.05) if grow >= 0.2 else 0.0,)
    return mood, (_q(v["sx"], 0.005), _q(v["sy"], 0.005), _q(v["turn"], 0.5), _q(v["dx"], 0.25),
                  _q(v["dy"], 0.25), _q(v["ex"], 0.5), _q(v["ey"], 0.05), sym)
