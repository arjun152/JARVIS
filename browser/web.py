"""Pure helpers for the browser: URL cleaning and search addresses (no browser needed)."""
import re
from urllib.parse import quote_plus

BLOCKED_SCHEMES = ("javascript", "file", "data", "chrome", "chrome-extension", "view-source", "vbscript", "blob")


class BrowserError(RuntimeError):
    pass


def normalize_url(text: str) -> str:
    """Turn 'youtube.com' or 'https://x.org/a' into a safe http(s) address, or raise."""
    raw = (text or "").strip().strip('"')
    if not raw:
        raise BrowserError("No web address was given.")
    scheme = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):", raw)
    if scheme and scheme.group(1).lower() in BLOCKED_SCHEMES:
        raise BrowserError(f"JARVIS does not open '{scheme.group(1).lower()}:' addresses.")
    if scheme and scheme.group(1).lower() not in ("http", "https") and not re.match(r"^[^/]*:\d+", raw):
        raise BrowserError(f"Only http and https addresses are supported (got '{scheme.group(1).lower()}:').")
    if not scheme or not raw.lower().startswith(("http://", "https://")):
        if re.search(r"\s", raw) or "." not in raw.split("/")[0] and "localhost" not in raw.lower():
            raise BrowserError(f"'{raw}' does not look like a web address. Use 'websearch' to search for it.")
        raw = "https://" + raw
    if re.search(r"\s", raw):
        raise BrowserError("Web addresses cannot contain spaces.")
    return raw


def search_url(query: str) -> str:
    query = (query or "").strip()
    if not query:
        raise BrowserError("Nothing to search for.")
    return "https://www.google.com/search?q=" + quote_plus(query)


def youtube_url(query: str) -> str:
    query = (query or "").strip()
    if not query:
        raise BrowserError("Nothing to search for.")
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def profile_dir_name(name: str) -> str:
    """Folder name for a named JARVIS browser profile ('default' keeps the existing one)."""
    name = (name or "default").strip().lower()
    if name == "default":
        return "chrome-profile"
    clean = re.sub(r"[^a-z0-9_-]+", "-", name).strip("-")
    if not clean:
        raise BrowserError("Profile names can use letters, numbers, - and _.")
    return f"chrome-profile-{clean}"


def short(text: str, limit: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit - 1] + "…"
