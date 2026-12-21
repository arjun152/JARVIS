"""Common commands handled directly in Python, without using the language model."""
import re

_FILLER = re.compile(r"^(?:(?:hey|ok|okay)[\s,]+)?(?:jarvis[\s,]+)?(?:(?:can|could|would) you\s+)?(?:please\s+)?", re.I)
_SITES = {"youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
          "github": "github.com", "whatsapp web": "web.whatsapp.com"}


def clean(text: str) -> str:
    text = _FILLER.sub("", text.strip(), count=1)
    return re.sub(r"(?:\s+please)?[.!?]*$", "", text, flags=re.I).strip()


_LOOK = re.compile(
    r"(?:what(?:'s| is)(?: currently| now)? (?:on|in) (?:my |the )?(?:screen|display)"
    r"|what am i (?:looking at|seeing)"
    r"|(?:look at|describe|read|check|see|scan) (?:my |the |this )?(?:screen|display)"
    r"|(?:read|explain|fix|solve|what does|what(?:'s| is)|help me with) (?:this|the|that|my) "
    r"(?:error|message|popup|pop-up|warning|problem|exception|bug)\b)", re.I)


def _window(name) -> str:
    """'' means the window the user was last in."""
    name = re.sub(r"^(?:the|my) ", "", (name or "").strip())
    return "" if name in ("", "it", "this", "that", "window", "this window", "app", "this app") else name


def _control(low: str, said: str = ""):
    """Offline commands from the skills (volume, timers, battery, lock, routines, undo, apps...)
    -> ("control", (tool, arguments)). Each skill registers its own phrases in skills/."""
    import skills
    skills.discover()
    hit = skills.match_phrase(low, said or low)
    return ("control", hit) if hit else None


def parse(text: str):
    """Return (kind, argument) or None when the model should handle it."""
    said = clean(text)
    low = said.lower()
    if low in ("start dictation", "start typing", "dictation mode"):
        return ("dictation", True)
    if low in ("stop dictation", "stop typing", "end dictation"):
        return ("dictation", False)
    if _LOOK.match(low):
        return ("look", said)
    control = _control(low, said)
    if control:
        return control
    if low in ("pause", "resume", "pause the video", "pause the song", "resume the video", "resume the song"):
        return ("media", "k")
    if low in ("close tab", "close the tab", "close this tab"):
        return ("closetab", "")
    if low in ("close the browser", "close browser"):
        return ("browserclose", "")
    match = (re.fullmatch(r"save(?: it| this| the file)?(?: first)?,?(?: and)?(?: then)? close(?: (.+))?", low)
             or re.fullmatch(r"close(?: (.+?))? (?:and|but) save(?: it)?(?: first)?", low))
    if match:
        return ("close", (_window(match.group(1)), True))
    match = re.fullmatch(r"close(?: (.+?))?(?: without saving)?", low)
    if match and not re.search(r"\b(and|then|save)\b", match.group(1) or ""):
        return ("close", (_window(match.group(1)), False))
    match = re.fullmatch(r"(?:open|launch|start)\s+(?:microsoft\s+|ms\s+)?paint(?:\s+(?:and|then))?\s+(?:and\s+)?"
                         r"(?:then\s+)?draw\s+(?:me\s+)?(.+)", said, re.I | re.S)
    if match:                                 # 'open paint and draw X' is one drawing task
        return ("draw", match.group(1).strip())
    match = (re.fullmatch(r"(?:open|go to|launch|start)\s+(?:up\s+)?youtube,?\s+(?:and\s+|then\s+)+play\s+(.+)", said, re.I | re.S)
             or re.fullmatch(r"(?:open|go to|launch|start)\s+(?:up\s+)?youtube,?\s+(?:and\s+|then\s+)+search(?:\s+for)?\s+(.+?)"
                             r"(?:,?\s+(?:and\s+|then\s+)+play\s+(?:it|that|the first (?:video|result|one)))", said, re.I | re.S))
    if match:                                 # 'open youtube and play X' needs the JARVIS Chrome (it clicks the video)
        query = re.sub(r"\s+on youtube$", "", match.group(1).strip(), flags=re.I)
        return ("play", "popular songs" if query.lower() in ("a song", "some music", "music", "song") else query)
    match = re.match(r"(type|write down|draw|play|open)\s+(.+)", said, re.I | re.S)
    if not match:
        return None
    verb, rest = match.group(1).lower(), match.group(2).strip()
    if verb in ("type", "write down"):
        return ("type", rest)
    if re.search(r"\b(and|then)\s+(open|type|play|draw|search|send|close|save)\b", rest, re.I):
        return None                       # several steps: let the model plan them
    if verb == "draw":
        return ("draw", rest)
    if verb == "play":
        query = re.sub(r"\s+on youtube$", "", rest, flags=re.I)
        if query.lower() in ("it", "that", "this", "the video", "the song"):
            return ("media", "k")
        return ("play", "popular songs" if query.lower() in ("a song", "some music", "music", "song") else query)
    target = rest.lower()
    if target in _SITES:
        return ("go", _SITES[target])
    if re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", target):
        return ("go", target)
    if len(target.split()) <= 3 and target.split()[0] not in ("the", "my", "a", "result", "it", "that", "this"):
        return ("launch", rest)
    return None
