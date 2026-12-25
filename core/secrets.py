"""Secure API-key storage using Windows Credential Manager (via the keyring library).
Keys are never written to config files or logs."""
import logging

log = logging.getLogger(__name__)
SERVICE = "JARVIS"


def _keyring():
    try:
        import keyring
        return keyring
    except ImportError as exc:
        raise RuntimeError("keyring is not installed. Run setup.bat first.") from exc


def set_key(provider: str, key: str) -> None:
    key = key.strip()
    if not key:
        raise ValueError("API key cannot be empty")
    base = provider.split("~")[0]                 # "groq~2" is the second Groq key
    if base == "groq" and not key.startswith("gsk_"):
        raise ValueError(f"That doesn't look like a Groq key (got {len(key)} characters). "
                         "Groq keys start with 'gsk_'.")
    if base == "gemini" and (len(key) < 20 or " " in key):
        raise ValueError("That doesn't look like a Gemini key. Copy it again from Google AI Studio "
                         "(aistudio.google.com, Get API key); it is one long string with no spaces.")
    _keyring().set_password(SERVICE, provider, key)
    _CACHE.clear()
    log.info("Stored API key for provider '%s'", provider)

_CACHE: dict = {}
_CACHE_SECONDS = 60.0


def get_key(provider: str) -> str | None:
    """Reads go through Windows Credential Manager, which is slow, so a result is remembered for a few seconds.
    Storing or deleting a key clears the memory, so changes show up at once."""
    import time
    try:
        keyring = _keyring()
        hit = _CACHE.get((id(keyring), provider))
        if hit is not None and time.monotonic() - hit[0] < _CACHE_SECONDS:
            return hit[1]
        value = keyring.get_password(SERVICE, provider)
        _CACHE[(id(keyring), provider)] = (time.monotonic(), value)
        return value
    except Exception as exc:  # backend problems must not crash the app
        log.error("Could not read key for '%s': %s", provider, type(exc).__name__)
        return None


def delete_key(provider: str) -> None:
    try:
        _keyring().delete_password(SERVICE, provider)
        _CACHE.clear()
        log.info("Deleted API key for provider '%s'", provider)
    except Exception as exc:
        log.warning("No key to delete for '%s' (%s)", provider, type(exc).__name__)


# ----- several keys per provider ("slots") -----
# Slot 1 keeps the original name ("groq"), so keys stored before slots existed still work.
# Slot 2 and up are stored as "groq~2", "groq~3" ... in the same Credential Manager.
MAX_SLOTS = 50
_ACTIVE: dict[str, int] = {}


def key_name(provider: str, slot: int = 1) -> str:
    return provider if int(slot) <= 1 else f"{provider}~{int(slot)}"


def use_slots(slots: dict | None) -> None:
    """Remember which slot is active for each provider (set from config.json at start-up and on every switch)."""
    _ACTIVE.clear()
    for provider, slot in (slots or {}).items():
        if isinstance(slot, int) and 1 <= slot <= MAX_SLOTS:
            _ACTIVE[provider] = slot


def active_slot(provider: str) -> int:
    return _ACTIVE.get(provider, 1)


def active_name(provider: str) -> str:
    return key_name(provider, active_slot(provider))


def get_active_key(provider: str) -> str | None:
    return get_key(active_name(provider))


def slots_with_keys(provider: str) -> list[int]:
    return [n for n in range(1, MAX_SLOTS + 1) if get_key(key_name(provider, n))]


def next_free_slot(provider: str) -> int | None:
    used = set(slots_with_keys(provider))
    return next((n for n in range(1, MAX_SLOTS + 1) if n not in used), None)
