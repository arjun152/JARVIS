"""The assistant's name, which the user can change. The wake phrase follows it: "Hey <name>"."""
import re

DEFAULT = "JARVIS"
_VALID = re.compile(r"[^\W\d_](?:[^\W\d_]|[ '-]){0,19}")


def name(cfg: dict) -> str:
    value = str((cfg.get("general") or {}).get("assistant_name") or "").strip()
    return value if _VALID.fullmatch(value) else DEFAULT


def wake_phrase(cfg: dict) -> str:
    current = name(cfg)
    return "Hey " + ("Jarvis" if current == DEFAULT else current)


def clean_name(text: str):
    """A usable new name, or None."""
    value = " ".join(str(text or "").split()).strip(" .!?")
    if not _VALID.fullmatch(value):
        return None
    return DEFAULT if value.upper() == DEFAULT else value[0].upper() + value[1:]


def strip_address(text: str, cfg: dict) -> str:
    """"Friday, open notepad" -> "open notepad"."""
    current = name(cfg)
    if current == DEFAULT:
        return text
    rest = re.sub(rf"^\s*(?:(?:hey|ok|okay)[\s,]+)?{re.escape(current)}(?![\w'])[\s,.!?:]*", "", text, flags=re.I)
    return rest or text
