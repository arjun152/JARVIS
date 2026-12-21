"""Turns the 21 hand landmarks (MediaPipe numbering) into a named gesture.

Pure geometry, no camera or model needed. Everything is measured against the size of the palm, so it works at any
distance and with the hand rotated. Landmarks: 0 wrist; thumb 1-4; index 5-8; middle 9-12; ring 13-16; pinky 17-20
(each finger: base, middle joint, upper joint, tip)."""
from __future__ import annotations

import math

FINGERS = {"index": (5, 6, 7, 8), "middle": (9, 10, 11, 12), "ring": (13, 14, 15, 16), "pinky": (17, 18, 19, 20)}
GESTURES = ("open_palm", "fist", "thumb_up", "thumb_down", "point", "victory", "ok", "call", "three", "four", "rock", "l_shape", "middle_pinch")
PINCH_PRESS, PINCH_RELEASE = 0.28, 0.45          # as a fraction of palm size; two values stop flicker while clicking


def _xy(lm):
    return [(float(p[0]), float(p[1])) if isinstance(p, (tuple, list)) else (float(p.x), float(p.y)) for p in lm]


def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def hand_state(lm) -> dict:
    """The raw facts about the hand: which digits are out, how close thumb and index are, which way the thumb points."""
    p = _xy(lm)
    palm = max(_d(p[0], p[9]), 1e-6)                                   # wrist to the base of the middle finger
    ext = {}
    for name, (mcp, pip, dip, tip) in FINGERS.items():
        ext[name] = _d(p[tip], p[0]) > _d(p[pip], p[0]) + 0.18 * palm  # the tip is clearly farther out than the joint
    seg1, seg2 = (p[3][0] - p[2][0], p[3][1] - p[2][1]), (p[4][0] - p[3][0], p[4][1] - p[3][1])
    straight = (seg1[0] * seg2[0] + seg1[1] * seg2[1]) / ((math.hypot(*seg1) * math.hypot(*seg2)) or 1e-6)
    # out = a straight thumb whose tip is well away from the little-finger side of the palm (a curled thumb lies across it)
    ext["thumb"] = straight > 0.7 and _d(p[4], p[17]) > 0.8 * palm and _d(p[4], p[0]) > _d(p[3], p[0])
    vx, vy = p[4][0] - p[2][0], p[4][1] - p[2][1]
    norm = math.hypot(vx, vy) or 1e-6
    thumb_dir = "up" if vy / norm < -0.55 else "down" if vy / norm > 0.55 else "side"
    pinch = _d(p[4], p[8]) / palm
    spread = _d(p[8], p[12]) / palm
    return {"ext": ext, "thumb_dir": thumb_dir, "pinch": pinch, "spread": spread, "palm": palm, "index_tip": p[8], "wrist": p[0],
            "middle_pinch": _d(p[4], p[12]) / palm, "thumb_gap": _d(p[4], p[5]) / palm}


def classify(lm) -> str:
    """One of GESTURES, or 'none'."""
    s = hand_state(lm)
    e = s["ext"]
    four = [e["index"], e["middle"], e["ring"], e["pinky"]]
    if s["middle_pinch"] < PINCH_RELEASE and s["middle_pinch"] < s["pinch"] and e["ring"] and e["pinky"]:
        return "middle_pinch"                                         # thumb is on the middle finger, so not an OK sign
    if s["pinch"] < PINCH_PRESS and e["middle"] and e["ring"] and e["pinky"]:
        return "ok"                                                   # thumb and index touching, the rest up
    if e["thumb"] and not any(four):
        return "thumb_up" if s["thumb_dir"] == "up" else "thumb_down" if s["thumb_dir"] == "down" else "fist"
    if e["thumb"] and e["pinky"] and not (e["index"] or e["middle"] or e["ring"]):
        return "call"                                                 # thumb and little finger out
    if e["index"] and e["middle"] and not (e["ring"] or e["pinky"]) and s["spread"] > 0.35:
        return "victory"
    if e["index"] and e["pinky"] and not (e["middle"] or e["ring"] or e["thumb"]):
        return "rock"
    if e["index"] and e["thumb"] and not (e["middle"] or e["ring"] or e["pinky"]) and s["thumb_dir"] != "down" and s["thumb_gap"] > 0.6:
        return "l_shape"
    if e["index"] and e["middle"] and e["ring"] and not e["pinky"]:
        return "three"
    if all(four) and not e["thumb"]:
        return "four"
    if e["index"] and not (e["middle"] or e["ring"] or e["pinky"]):
        return "point"
    if all(four) and e["thumb"]:
        return "open_palm"
    if not any(four) and not e["thumb"]:
        return "fist"
    return "none"
