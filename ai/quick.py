"""Common commands handled directly in Python, without using the language model."""
import re
from datetime import datetime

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


_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "1st": 1, "2nd": 2, "3rd": 3,
             "4th": 4, "5th": 5}
_OPERATORS = {"plus": "+", "+": "+", "minus": "-", "-": "-", "times": "*", "x": "*", "*": "*",
              "multiplied by": "*", "divided by": "/", "/": "/"}


def _sum(low: str):
    """"what is 20 plus 20" -> "40", worked out here so it is instant."""
    m = re.fullmatch(r"(?:what(?:'s| is)|calculate|how much is)\s+(-?\d+(?:\.\d+)?)\s*"
                     r"(plus|minus|times|multiplied by|divided by|x|\+|-|\*|/)\s*(-?\d+(?:\.\d+)?)", low)
    if not m:
        return None
    a, op, b = float(m[1]), _OPERATORS[m[2]], float(m[3])
    if op == "/" and b == 0:
        return "You can't divide by zero."
    value = a + b if op == "+" else a - b if op == "-" else a * b if op == "*" else a / b
    return f"{round(value, 6):.12g}."


def wants_writing(words: str) -> bool:
    """True for 'a long birthday message' or 'leave letter to my teacher': the AI should write it, not copy it."""
    return bool(re.match(r"(?:a|an|along|me|some|something|about)\b", words, re.I)
                or re.fullmatch(r"(?:\w+ ){0,3}(?:message|letter|email|mail|wish|wishes|poem|story|essay|application|paragraph|speech)"
                                r"(?: (?:to|for|about) .+)?[.!?]?", words, re.I))


def open_and_type(text: str):
    """"open notepad and write hello" -> ("notepad", "hello"); None if the model should compose the words."""
    m = re.fullmatch(r"(?:open|launch|start)\s+(?:the\s+)?(notepad)\s*,?\s+(?:and\s+|then\s+)+"
                     r"(?:write down|write|type)\s+(.+)", clean(text), re.I | re.S)
    return (m[1].lower(), m[2].strip()) if m and not wants_writing(m[2].strip()) else None


def _search(said: str):
    """("ytsearch", words) when YouTube is named; ("searchbar", words) for 'the search bar' on screen."""
    if re.search(r"\b(and|then)\s+(play|open|click)\b", said, re.I):
        return None                                   # several steps: handled elsewhere
    for kind, pattern in (
            ("ytsearch", r"search (?:on )?(?:you ?tube)(?: for)? (.+)"),
            ("ytsearch", r"(?:search(?: for)?|type) (.+?) (?:on|in) (?:the )?you ?tube(?: search(?: bar| box)?)?"),
            ("searchbar", r"(?:type|write|search(?: for)?) (.+?) (?:on|in|into) (?:the )?search(?: bar| box)?"),
            ("search", r"search (?:for )?(.+)")):
        m = re.fullmatch(pattern, said, re.I)
        if m:
            return (kind, m[1].strip())
    return None


def parse(text: str):
    """Return (kind, argument) or None when the model should handle it."""
    said = clean(text)
    low = said.lower()
    if low in ("start dictation", "start typing", "dictation mode"):
        return ("dictation", True)
    if low in ("stop dictation", "stop typing", "end dictation"):
        return ("dictation", False)
    if re.fullmatch(r"(?:what(?:'s| is) the time|what time is it|tell me the time)(?: now)?", low):
        return ("say", datetime.now().strftime("It's %I:%M %p.").replace(" 0", " "))
    if re.fullmatch(r"(?:take|capture|grab)(?: a| the)? (?:screenshot|screen shot)", low):
        return ("control", ("screenshot", {}))
    answer = _sum(low)
    if answer:
        return ("say", answer)
    m = re.fullmatch(r"(?:play|open|click(?: on)?)\s+(?:the\s+)?(first|second|third|fourth|fifth|[1-5](?:st|nd|rd|th))"
                     r"\s+(?:video|one|result|song)", low)
    if m and m[1] in _ORDINALS:
        return ("nth", _ORDINALS[m[1]])
    if re.fullmatch(r"(?:go (?:back )?to|open|show)\s+(?:the\s+)?(?:youtube(?:'s)?\s+)?home\s*(?:page|screen)?", low):
        return ("go", "youtube.com")
    m = re.fullmatch(r"(?:scroll|page)(?: the page)? (up|down)(?: a bit| a little| more| please)?", low)
    if m:
        return ("scroll", "page " + m[1])
    m = re.fullmatch(r"(?:switch to )?(malayalam|hindi|english|auto(?:matic)?) (?:mode|language)", low)
    if m:
        return ("language", {"malayalam": "ml", "hindi": "hi", "english": "en"}.get(m[1], ""))
    if re.fullmatch(r"close (?:enough|call|to .+)|.*\b(?:meaning|definition)|open[- ]source.*"
                    r"|play (?:along|.*\bwith (?:me|us)|a game.*)"
                    r"|draw (?:a |an |the )?(?:conclusion|comparison|distinction|parallel|line between|lesson)\b.*", low):
        return None                                   # everyday speech, not a command
    search = _search(said)
    if search:
        return search
    if _LOOK.match(low):
        return ("look", said)
    control = _control(low, said)
    if control:
        return control
    if low in ("pause", "resume", "pause the video", "pause the song", "resume the video", "resume the song"):
        return ("media", "k")
    if re.fullmatch(r"close (?:(?:the|this|my|current) )?(?:current )?(?:chrome )?tab", low):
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
        return None if wants_writing(rest) else ("type", rest)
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
