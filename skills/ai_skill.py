"""Switch the AI provider and key by voice: 'switch to Gemini', 'change to Groq 2', 'use Groq one',
'switch to the next key', 'which AI are you using'. Works offline, so you can still switch when
the current provider is down or rate-limited."""
import re

from ai import switcher
from core import config as config_mod
import gesture
from voice import speaker
from skills.base import Param, Tool, ToolResult, register_phrase, register_skill


@register_skill
def setup(ctx):
    def switch(provider, slot=None):
        ok, message = switcher.switch(provider, slot)
        return ToolResult(ok, message)

    return [
        Tool("aiswitch", "Switch the main AI provider (groq or gemini) and optionally which stored key (1, 2, 3...)",
             "safe", [Param("provider"), Param("slot", int, required=False)], switch, say_errors=True),
        Tool("ainextkey", "Switch to the next stored API key of the current AI provider", "safe", [],
             lambda: ToolResult(*switcher.next_key()), say_errors=True),
        Tool("voicelearn", "Open the voice setup so JARVIS can learn the owner's voice", "safe", [],
             lambda: _learn(), say_errors=True),
        Tool("voicelockon", "Only obey the owner's voice from now on", "safe", [], lambda: _lock(True), say_errors=True),
        Tool("voicelockoff", "Listen to every voice again (turn the voice lock off)", "safe", [], lambda: _lock(False), say_errors=True),
        Tool("gestureon", "Turn on the camera so hand gestures control the computer", "safe", [],
             lambda: _camera("on"), say_errors=True),
        Tool("gestureoff", "Turn the gesture camera off", "safe", [], lambda: _camera("off"), say_errors=True),
        Tool("aistatus", "Say which AI provider, key and model are in use", "safe", [],
             lambda: ToolResult(True, switcher.status()), log=False),
    ]


def _learn():
    speaker.UI_REQUEST["panel"] = "voice"
    return ToolResult(True, "Opening voice setup.")


def _lock(on: bool):
    cfg = switcher._state["cfg"]
    if cfg is None:
        return ToolResult(False, "I'm not ready yet.")
    if on and not speaker.get_gate(cfg).enrolled():
        return ToolResult(False, "I don't know your voice yet. Say learn my voice first.")
    cfg.setdefault("speaker", {})["enabled"] = on
    config_mod.save(cfg)
    return ToolResult(True, "Okay, I'll only listen to you." if on else "Okay, I'll listen to everyone.")


def _camera(state: str):
    gesture.REQUESTS["camera"] = state
    return ToolResult(True, "Turning on hand control." if state == "on" else "Camera off.")


_CAM_ON = re.compile(r"(?:could you |can you |please )*(?:turn on|start|enable|activate|switch on)(?: the)? (?:gesture|gestures|hand|hand gesture|hand gestures|hand control|gesture control|hand tracking|camera control)(?: control| mode)?(?: please)?")
_CAM_OFF = re.compile(r"(?:could you |can you |please )*(?:turn off|stop|disable|deactivate|switch off)(?: the)? (?:gesture|gestures|hand|hand gesture|hand gestures|hand control|gesture control|hand tracking|camera control|camera)(?: control| mode)?(?: please)?")
_LEARN = re.compile(r"(?:could you |can you |please )*(?:learn|train|teach me|set up|setup|record|remember)(?: you)?(?: to recognize| to recognise)? (?:my voice|voice id|voice lock|my voiceprint)(?: please)?")
_LOCK_ON = re.compile(r"(?:could you |can you |please )*(?:(?:only )?(?:listen|respond|answer|obey) (?:only )?to (?:me|my voice)(?: only)?|lock (?:to|onto) my voice|turn on (?:the )?voice (?:lock|id)|enable (?:the )?voice (?:lock|id))(?: please)?")
_LOCK_OFF = re.compile(r"(?:could you |can you |please )*(?:listen to everyone|listen to everybody|(?:turn|switch) off (?:the )?voice (?:lock|id)|disable (?:the )?voice (?:lock|id)|unlock (?:my )?voice)(?: please)?")

_NAME = r"(groq|grok|grock|groc|gemini|jemini|geminy)"
_NUM = r"(\d|one|two|three|four|five|six|seven|eight|nine|won|to|too|for|first|second|third|fourth|fifth)"
_LEAD = r"(?:(?:hey )?(?:jarvis )?(?:(?:could|can|would|will) you )?(?:please )?)"
_SWITCH = re.compile(
    rf"{_LEAD}(?:switch|change|go|swap|move|use|set(?: it)?)(?: back)?(?: over)?(?: to)?(?: the| my)?"
    rf"(?: ai| brain| model| provider)? ?{_NAME}(?: (?:api|key|account|number|slot))*(?: {_NUM})?(?: (?:api|key))?(?: please)?")
_NEXT = re.compile(rf"{_LEAD}(?:switch|change|go|move)(?: over)? to (?:the )?next (?:{_NAME} )?(?:api )?(?:key|one|account)(?: please)?")
_STATUS = re.compile(r"(?:which|what) (?:ai|provider|model|brain|key|api)(?: key)?(?: are you| is|'s)?(?: using| active| in use| on)?"
                     r"|(?:what|which) are you (?:using|running on)")


@register_phrase(priority=12)
def phrases(low: str, said: str):
    text = re.sub(r"[.,!?']", "", low.strip())
    if _CAM_ON.fullmatch(text):
        return ("gestureon", {})
    if _CAM_OFF.fullmatch(text):
        return ("gestureoff", {})
    if _LEARN.fullmatch(text):
        return ("voicelearn", {})
    if _LOCK_ON.fullmatch(text):
        return ("voicelockon", {})
    if _LOCK_OFF.fullmatch(text):
        return ("voicelockoff", {})
    m = _NEXT.fullmatch(text)
    if m:
        return ("ainextkey", {})
    m = _SWITCH.fullmatch(text)
    if m:
        provider = switcher.provider_from_word(m.group(1))
        slot = switcher.slot_from_word(m.group(2))
        args = {"provider": provider}
        if slot:
            args["slot"] = slot
        return ("aiswitch", args)
    if _STATUS.fullmatch(text):
        return ("aistatus", {})
    return None
