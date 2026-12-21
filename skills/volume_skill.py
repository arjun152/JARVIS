"""Speaker volume, mute and screen brightness. Works offline; every change can be undone."""
import re

from automation import system_controls
from skills.base import Param, Tool, ToolResult, register_phrase, register_skill


@register_skill
def setup(ctx):
    def t_setvolume(level: int) -> ToolResult:
        before = system_controls.get_volume()
        now = system_controls.set_volume(level)
        return ToolResult(True, f"Volume is now {now}%.",
                          {"tool": "setvolume", "args": {"level": before}, "label": f"volume back to {before}%"})

    def t_changevolume(amount: int) -> ToolResult:
        return t_setvolume(system_controls.get_volume() + amount)

    def t_mute(state: str = "on") -> ToolResult:
        on = state.lower() not in ("off", "false", "unmute")
        system_controls.set_mute(on)
        back = "off" if on else "on"
        return ToolResult(True, "Sound muted." if on else "Sound unmuted.",
                          {"tool": "mute", "args": {"state": back}, "label": "sound " + ("unmuted" if on else "muted")})

    def t_setbrightness(level: int) -> ToolResult:
        before = system_controls.get_brightness()
        now = system_controls.set_brightness(level)
        return ToolResult(True, f"Brightness is now {now}%.",
                          {"tool": "setbrightness", "args": {"level": before}, "label": f"brightness back to {before}%"})

    def t_changebrightness(amount: int) -> ToolResult:
        return t_setbrightness(system_controls.get_brightness() + amount)

    return [
        Tool("setvolume", "Set speaker volume to a percentage 0-100", "safe", [Param("level", int)], t_setvolume),
        Tool("changevolume", "Raise (+) or lower (-) volume by percentage points", "safe", [Param("amount", int)], t_changevolume),
        Tool("mute", "Mute or unmute sound: state is on or off", "safe", [Param("state", required=False, default="on")], t_mute),
        Tool("setbrightness", "Set screen brightness to a percentage 0-100", "safe", [Param("level", int)], t_setbrightness),
        Tool("changebrightness", "Raise (+) or lower (-) brightness by percentage points", "safe", [Param("amount", int)], t_changebrightness),
    ]


@register_phrase
def phrases(low: str, said: str):
    if low in ("mute", "unmute", "mute the volume", "mute the sound", "unmute the sound"):
        return ("mute", {"state": "off" if low.startswith("un") else "on"})
    words = " ".join(re.sub(r"\b(the|my|screen|system)\b", " ", low).split())
    thing = r"(volume|brightness)"
    m = re.fullmatch(rf"(?:(?:set|change|turn|put|increase|raise|decrease|lower|reduce) )?{thing} (?:up |down )?(?:to |at )?(\d{{1,3}}) ?(?:%|percent)?", words)
    if m:
        return ("set" + m.group(1), {"level": int(m.group(2))})
    m = re.fullmatch(rf"(?:max|maximum|full) {thing}", words)
    if m:
        return ("set" + m.group(1), {"level": 100})
    m = (re.fullmatch(rf"(?P<verb>increase|raise|decrease|lower|reduce) {thing}(?: by (\d{{1,3}}) ?(?:%|percent)?)?", words)
         or re.fullmatch(rf"(?:turn )?{thing} (?P<verb>up|down)(?: by (\d{{1,3}}) ?(?:%|percent)?)?", words)
         or re.fullmatch(rf"turn (?P<verb>up|down) {thing}(?: by (\d{{1,3}}) ?(?:%|percent)?)?", words))
    if m:
        name = next(g for g in m.groups() if g in ("volume", "brightness"))
        amount = next((int(g) for g in m.groups() if g and g.isdigit()), 10)
        sign = -1 if m.group("verb") in ("decrease", "lower", "reduce", "down") else 1
        return ("change" + name, {"amount": sign * amount})
    return None
