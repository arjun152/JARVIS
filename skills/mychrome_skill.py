"""Open a website in the Chrome that is already open on the user's screen (new tab, restored if
minimized). Also understands the spoken forms offline, so no AI is needed for them:
'open YouTube', 'open the minimized Chrome and open WhatsApp', 'open Chrome and add a new tab and open Gmail'."""
import re

from automation import mychrome
from skills.base import Param, Tool, ToolResult, register_phrase, register_skill

SITES = {"youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
         "whatsapp": "web.whatsapp.com", "whatsapp web": "web.whatsapp.com", "maps": "maps.google.com",
         "google maps": "maps.google.com", "drive": "drive.google.com", "google drive": "drive.google.com",
         "facebook": "facebook.com", "instagram": "instagram.com", "twitter": "x.com", "x": "x.com",
         "linkedin": "linkedin.com", "github": "github.com", "netflix": "netflix.com", "amazon": "amazon.in"}

_CHROME_FIRST = re.compile(
    r"(?:(?:could|can|would|will) you |please |hey jarvis,? )*(?:open|restore|bring up|show|use)(?: up)? "
    r"(?:the |my )?(?:already[ -]open |minimi[sz]e[d]? )*(?:google )?chrome(?: window| browser| tab)?"
    r"(?:,)?(?: and)?(?: then)?(?: (?:add|open|make|create) (?:a )?new tab)?(?:,)?(?: and)?(?: then)?"
    r" (?:open|go to|load|visit)(?: up)? (?:the )?(.+?)(?: (?:website|site|page))?(?: in (?:a |the )?new tab)?")


def site_for(name: str) -> str | None:
    """'youtube' -> 'youtube.com'; a spoken web address passes through; anything else is None."""
    name = re.sub(r"\s+dot\s+", ".", name.strip().lower())
    if name in SITES:
        return SITES[name]
    if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?", name):
        return name
    return None


@register_skill
def setup(ctx):
    return [Tool("openchrome", "Open a website in the user's own Chrome window (new tab). Use for 'open YouTube', "
                 "'open Gmail'. Cannot read or click the page.", "safe", [Param("url", rest=True)],
                 lambda url: ToolResult(True, mychrome.open_url(url)), say_errors=True)]


@register_phrase(priority=35)
def phrases(low: str, said: str):
    m = _CHROME_FIRST.fullmatch(low.strip(" .?!"))
    site = site_for(m.group(1)) if m else None
    return ("openchrome", {"url": site}) if site else None
