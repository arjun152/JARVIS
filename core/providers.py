"""Any AI service that speaks the OpenAI chat format can be added by name, e.g. openrouter or mistral.

Built-in services (groq, gemini) keep their own settings. Anything you add is stored in config.json
under ai.custom_providers as {"name": {"url": ..., "model": ...}}; its key goes into Windows
Credential Manager under the same name (run.bat --set-key NAME, or the AI CORE panel)."""
import re
from urllib.parse import urlparse

BUILTIN = ("groq", "gemini")
PRESETS = {"openrouter": ("https://openrouter.ai/api/v1/chat/completions", "openrouter/free")}
_NAME = re.compile(r"[a-z][a-z0-9]{1,31}")          # no spaces or dashes: one word, so voice and typing match
_ALIASES = {"grok": "groq", "grock": "groq", "groc": "groq", "jemini": "gemini", "geminy": "gemini",
            "gemini's": "gemini"}


def normalize(name: str) -> str | None:
    """'Open Router' -> 'openrouter', 'grok' -> 'groq'. None if the text can't be a provider name."""
    text = (name or "").strip().lower().replace(" ", "")
    text = _ALIASES.get(text, text)
    return text if _NAME.fullmatch(text) else None


def custom(cfg: dict) -> dict:
    return dict((cfg.get("ai") or {}).get("custom_providers") or {})


def known(cfg: dict) -> list:
    """Every name JARVIS can switch to: the built-in ones plus whatever you added."""
    return list(BUILTIN) + [n for n in custom(cfg) if n not in BUILTIN]


def entry(cfg: dict, name: str) -> dict | None:
    return None if name in BUILTIN else custom(cfg).get(name)


def add(cfg: dict, name: str, url: str, model: str) -> str:
    n = normalize(name)
    if n is None:
        raise ValueError("Provider names use letters and numbers only, e.g. openrouter.")
    if n in BUILTIN:
        raise ValueError(f"{n.title()} is already built in. Just store its key.")
    url, model = (url or "").strip(), (model or "").strip()
    parts = urlparse(url)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if not parts.netloc or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise ValueError("The address must start with https:// and be the chat address from the provider's docs.")
    if not model or " " in model:
        raise ValueError("The model name must be one word, e.g. llama-3.3-70b-versatile.")
    cfg.setdefault("ai", {}).setdefault("custom_providers", {})[n] = {"url": url, "model": model}
    return n
