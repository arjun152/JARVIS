"""WhatsApp Web: open it, open a chat by name, type a message, send it when told.
Works through the JARVIS Chrome window (sign in once by scanning the QR code)."""
import re

from browser import whatsapp
from skills.base import Param, Tool, ToolResult, register_phrase, register_skill


_cfg: dict = {}


@register_skill
def setup(ctx):
    _cfg["cfg"] = ctx.cfg

    def on_browser(fn, *args):
        web = ctx.extras.get("web")
        if web is None:
            return ToolResult(False, "The browser is not available.")
        return ToolResult(True, web.run(fn, *args))

    return [
        Tool("whatsapp", "Open WhatsApp Web in the JARVIS Chrome window", "safe", [],
             lambda: on_browser(whatsapp.open_whatsapp), say_errors=True),
        Tool("whatsappchats", "List the chats visible in WhatsApp's left bar", "safe", [],
             lambda: on_browser(whatsapp.list_chats), log=False),
        Tool("whatsappchat", "Open a WhatsApp chat by contact or group name (searches if not in the left bar)", "safe",
             [Param("name", rest=True)], lambda name: on_browser(whatsapp.open_chat, name), say_errors=True),
        Tool("whatsappdraft", "Type a message into the open WhatsApp chat WITHOUT sending it", "safe",
             [Param("message", rest=True)], lambda message: on_browser(whatsapp.draft_message, message),
             say_errors=True),
        Tool("whatsappsend", "Send the message that whatsappdraft typed. Only when the user says to send.", "confirm",
             [], lambda: on_browser(whatsapp.send_draft), say_errors=True),
    ]


_WORDS = r"(?:the\s+)?whatsapp(?:\s+web)?"
_OPEN = r"(?:please\s+)?(?:open|launch|start)\s+(?:up\s+)?"
_JARVIS_CHROME = r"(?:the\s+)?(?:jarvis|new|separate|automation)\s+(?:chrome|browser|window)"
# Opening WhatsApp in order to MESSAGE someone needs the JARVIS Chrome window (it can read and click the page).
_FOR_MESSAGING = re.compile(
    rf"{_OPEN}{_WORDS}(?:\s+(?:in|on|with)\s+{_JARVIS_CHROME}"
    r"|,?\s+(?:for|to do)\s+(?:some\s+)?(?:messaging|texting|chatting|sending messages?)"
    r"|,?\s+(?:and\s+|then\s+|to\s+|so\s+(?:that\s+)?i\s+(?:can|could)\s+|in order to\s+|for\s+)+"
    r"(?:send|write|text|type|compose|message|msg|chat|reply)(?:\s+(?:a|an|the|some))?"
    r"(?:\s+(?:new\s+)?(?:whatsapp\s+)?(?:messages?|msgs?|texts?|chats?))?"
    r"(?:\s+(?:to\s+)?(?:someone|somebody|a friend|a contact|people|my friends))?)")
_JARVIS_FIRST = re.compile(rf"{_OPEN}{_JARVIS_CHROME}(?:\s+and)?(?:\s+open)?\s+{_WORDS}")
_PLAIN = re.compile(rf"{_OPEN}{_WORDS}")


@register_phrase(priority=40)
def phrases(low: str, said: str):
    """'open whatsapp' alone opens WhatsApp Web as a new tab in the user's own Chrome (where they are already
    signed in). 'open whatsapp to send a message' / 'open whatsapp in the jarvis chrome' opens it in the separate
    JARVIS Chrome window, the only one that can find a chat, type and send (whatsappchat / whatsappdraft / whatsappsend)."""
    text = low.strip(" .!?")
    if _FOR_MESSAGING.fullmatch(text) or _JARVIS_FIRST.fullmatch(text):
        return ("whatsapp", {})
    if _PLAIN.fullmatch(text):
        cfg = _cfg.get("cfg") or {}
        if cfg.get("automation", {}).get("open_sites_in_my_chrome", True):
            return ("openchrome", {"url": "web.whatsapp.com"})
        return ("whatsapp", {})
    return None
