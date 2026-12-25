"""Answers that need no AI call, using the name the user asked to be called."""
import re
from datetime import datetime

from ai import naming, quick
from core import config as config_mod
from ui import account


def reply(text: str, cfg: dict):
    """A ready answer, or None if the model should handle it."""
    low = quick.clean(text).lower().replace("\u2019", "'").strip(" ,")
    name = account.call_name()
    you = f", {name}" if name else ""
    if name and re.fullmatch(r"(?:what(?:'s| is) my name|who am i|do you (?:know|remember) my name|say my name"
                             r"|what (?:do|should) you call me)", low):
        return f"You're {name}."
    if name and low in ("hi", "hello", "hey", "hello there", "good morning", "good afternoon", "good evening"):
        return (low.capitalize() if low.startswith("good") else "Hi") + you + "."
    if low in ("thanks", "thank you jarvis", "thanks jarvis"):
        return f"You're welcome{you}."
    if low in ("who are you", "what's your name", "what is your name"):
        return f"I'm {naming.name(cfg)}, your personal assistant."
    rename = re.fullmatch(r"(?:call yourself|rename yourself(?: to)?|change your name to|your (?:new )?name is(?: now)?) (.+)",
                          quick.clean(text), re.I)
    if rename:
        new = naming.clean_name(rename[1])
        if not new:
            return "Please pick a short name using letters only."
        cfg.setdefault("general", {})["assistant_name"] = new
        config_mod.save(cfg)
        return f"Done. I'm {new} now{you}."
    if low in ("what's the date", "what is the date", "what's today's date", "what day is it"):
        return datetime.now().strftime("It's %A, %d %B.")
    return None
