"""Switch the main AI provider and key, by voice or from the terminal. One place does the work so
"switch to groq 2" (spoken) and "/provider groq 2" (typed) behave exactly the same."""
import re

from core import config as config_mod
from core import secrets

PROVIDERS = ("groq", "gemini")
_state: dict = {"client": None, "cfg": None}

# Speech-to-text often hears the name differently; map the common mis-hearings.
_ALIASES = {"groq": "groq", "grok": "groq", "grock": "groq", "groc": "groq", "gemini": "gemini",
            "jemini": "gemini", "geminy": "gemini", "gemini's": "gemini"}
_NUMBERS = {"one": 1, "won": 1, "first": 1, "two": 2, "to": 2, "too": 2, "second": 2, "three": 3, "third": 3,
            "four": 4, "for": 4, "fourth": 4, "five": 5, "fifth": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}


def bind(client, cfg) -> None:
    _state["client"], _state["cfg"] = client, cfg


def provider_from_word(word: str) -> str | None:
    return _ALIASES.get((word or "").strip().lower())


def slot_from_word(word: str | None) -> int | None:
    word = (word or "").strip().lower()
    if not word:
        return None
    if word.isdigit():
        return int(word) if 1 <= int(word) <= secrets.MAX_SLOTS else None
    return _NUMBERS.get(word)


def label(provider: str, slot: int) -> str:
    return f"{provider.title()} {slot}" if slot > 1 or len(secrets.slots_with_keys(provider)) > 1 else provider.title()


def current() -> tuple[str, int]:
    cfg = _state["cfg"]
    provider = cfg["ai"].get("provider", "groq")
    return provider, secrets.active_slot(provider)


def status() -> str:
    cfg = _state["cfg"]
    if cfg is None:
        return "The AI is not ready yet."
    from ai.llm import provider_model
    provider, slot = current()
    return f"I'm using {label(provider, slot)}, model {provider_model(cfg, provider)}."


def switch(provider: str, slot: int | None = None) -> tuple[bool, str]:
    """Make `provider` (and key slot `slot`; None = the slot already chosen for it) the main AI."""
    from ai.llm import provider_model, switch_client
    cfg, client = _state["cfg"], _state["client"]
    if cfg is None or client is None:
        return False, "The AI is not ready yet."
    if provider not in PROVIDERS:
        return False, f"I only know {' and '.join(p.title() for p in PROVIDERS)}."
    slots = cfg["ai"]["key_slots"]
    chosen = slot if slot is not None else secrets.active_slot(provider)
    if not secrets.get_key(secrets.key_name(provider, chosen)):
        have = secrets.slots_with_keys(provider)
        if slot is None and have:
            chosen = have[0]                                  # the remembered slot is empty: use one that has a key
        elif have:
            return False, (f"There is no {provider.title()} key in slot {chosen}. "
                           f"Slots with keys: {', '.join(map(str, have))}.")
        else:
            return False, f"No {provider.title()} key is stored yet. Type /key {provider} to add one."
    old_provider, old_slot = cfg["ai"].get("provider", "groq"), slots.get(provider, 1)
    cfg["ai"]["provider"], slots[provider] = provider, chosen
    problems = config_mod.validate(cfg)
    if problems:
        cfg["ai"]["provider"], slots[provider] = old_provider, old_slot
        return False, "; ".join(problems)
    config_mod.save(cfg)
    switch_client(client, cfg)
    return True, f"Switched to {label(provider, chosen)} ({provider_model(cfg, provider)})."


def next_key() -> tuple[bool, str]:
    """Move to the next stored key of the current provider (wraps around)."""
    provider, slot = current()
    have = secrets.slots_with_keys(provider)
    if len(have) < 2:
        return False, f"You only have one {provider.title()} key stored."
    return switch(provider, next((n for n in have if n > slot), have[0]))


_TARGET = re.compile(r"(\w+)(?:[\s#:~-]+(\w+))?")


def parse_target(text: str):
    """'groq 2' -> ('groq', 2); 'groq' -> ('groq', None); 'groq new' -> ('groq', 'new'); bad -> None."""
    m = _TARGET.fullmatch((text or "").strip().lower())
    provider = provider_from_word(m.group(1)) if m else None
    if provider is None:
        return None
    word = m.group(2)
    if word in ("new", "add", "another"):
        return provider, "new"
    if word is None:
        return provider, None
    slot = slot_from_word(word)
    return (provider, slot) if slot else None
