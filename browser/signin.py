"""Sign in to Google (or any site) in the JARVIS Chrome profile.

Google refuses sign-in inside a browser that is being remote-controlled ("This browser or app may not
be secure"). So sign-in happens in a NORMAL Chrome window opened on the same profile folder, with no
automation attached. Close it when done: the login is saved in the profile, and the JARVIS Chrome is
signed in from then on."""
import subprocess

from automation import mychrome
from browser.web import BrowserError, profile_dir_name
from core import paths


def open_for_signin(profile: str = "default", url: str = "https://accounts.google.com") -> str:
    exe = mychrome.chrome_path()
    if exe is None:
        raise BrowserError("I couldn't find Google Chrome on this PC.")
    folder = paths.app_dir() / profile_dir_name(profile)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.Popen([exe, f"--user-data-dir={folder}", "--no-first-run", "--no-default-browser-check", url])
    except OSError as exc:
        raise BrowserError(f"Windows could not start Chrome: {exc}") from exc
    return ("A normal Chrome window opened on the JARVIS profile. Sign in there, then CLOSE that window. "
            "JARVIS stays signed in afterwards. (Close the JARVIS browser first if one is open.)")
