"""Open a web address in the user's everyday Chrome (the one already on their screen), as a new
tab in the window that is already open, restoring it if it is minimized. No new profile, no
extra Chrome. This only opens pages to look at; clicking and reading pages is the JARVIS
Chrome window's job (browser/session.py)."""
import logging
import os
import subprocess
import time
from pathlib import Path

from automation import apps, windows
from browser.web import BrowserError, normalize_url

log = logging.getLogger(__name__)


def chrome_path() -> str | None:
    found = apps._registry_lookup("chrome")
    if found:
        return found
    for env, rel in (("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
                     ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
                     ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe")):
        base = os.environ.get(env)
        if base and (Path(base) / rel).exists():
            return str(Path(base) / rel)
    return None


def open_url(url: str, wait: float = 4.0) -> str:
    address = normalize_url(url)                      # http/https only, no spaces
    exe = chrome_path()
    if exe is None:
        raise BrowserError("I couldn't find Google Chrome on this PC.")
    was_open = any(w.exe == "chrome" for w in windows.list_windows())
    try:
        subprocess.Popen([exe, address])              # Chrome hands this to the copy that is already running
    except OSError as exc:
        raise BrowserError(f"Windows could not start Chrome: {exc}") from exc
    deadline = time.monotonic() + wait
    seen_window = False
    attempts = 0
    while time.monotonic() < deadline:
        time.sleep(0.25)
        mine = [w for w in windows.list_windows() if w.exe == "chrome"]
        if mine:
            seen_window = True
            if windows.focus(mine[0].hwnd):           # also restores it if it was minimized
                state = "in a new tab of your open Chrome" if was_open else "in Chrome (it was not open, so I started it)"
                return f"Opened {address} {state}. (I can't read the page from here; use the JARVIS browser tools for that.)"
            attempts += 1
            if attempts >= 3:                          # Windows is refusing: waiting longer will not help
                break
    if seen_window:
        # Chrome has the page (it was handed over above); Windows just would not bring the window forward.
        # Report success: failing here made JARVIS open a SECOND Chrome and load the page there as well.
        return f"Opened {address} in a new tab of your Chrome. (Windows kept it behind other windows; check the taskbar.)"
    raise BrowserError(f"I asked Chrome to open {address} but no Chrome window appeared.")
