"""Application discovery and launching."""
import difflib
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

from automation import windows

log = logging.getLogger(__name__)

BUILTIN = {
    "notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe",
    "paint": "mspaint.exe", "wordpad": "write.exe", "file explorer": "explorer.exe",
    "explorer": "explorer.exe", "command prompt": "cmd.exe", "cmd": "cmd.exe",
    "task manager": "taskmgr.exe", "settings": "ms-settings:", "control panel": "control.exe",
    "snipping tool": "snippingtool.exe",
}
_SKIP_WORDS = ("uninstall", "readme", "documentation", "license", "website", "release notes", "help")


@dataclass(frozen=True)
class Resolution:
    name: str
    target: str
    source: str     # "alias", "built-in", "registry", or "start menu"


def start_menu_dirs() -> list[Path]:
    dirs = []
    for env in ("ProgramData", "APPDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def scan_start_menu(dirs: list[Path] | None = None) -> dict[str, str]:
    """Map lowercase app name -> shortcut path, from Start Menu .lnk files."""
    found: dict[str, str] = {}
    for directory in (dirs if dirs is not None else start_menu_dirs()):
        if not directory.exists():
            continue
        for shortcut in directory.rglob("*.lnk"):
            name = shortcut.stem.lower()
            if any(word in name for word in _SKIP_WORDS):
                continue
            found.setdefault(name, str(shortcut))
    return found


def _registry_lookup(name: str) -> str | None:
    """Look in Windows' 'App Paths' registry (how chrome, firefox, winword etc. register)."""
    try:
        import winreg
    except ImportError:
        return None
    exe = name.replace(" ", "") + ".exe"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as key:
                path, _ = winreg.QueryValueEx(key, "")
                if path and Path(path).exists():
                    return path
        except OSError:
            continue
    return None


class AppIndex:
    def __init__(self, aliases: dict[str, str] | None = None, menu: dict[str, str] | None = None,
                 registry_lookup=_registry_lookup):
        self.aliases = {k.strip().lower(): v for k, v in (aliases or {}).items()}
        self.menu = menu if menu is not None else scan_start_menu()
        self._registry_lookup = registry_lookup

    def names(self) -> list[str]:
        return sorted(set(self.aliases) | set(BUILTIN) | set(self.menu))

    def resolve(self, query: str) -> Resolution | None:
        q = query.strip().lower()
        if not q:
            return None
        if q in self.aliases:
            return Resolution(q, self.aliases[q], "alias")
        if q in BUILTIN:
            return Resolution(q, BUILTIN[q], "built-in")
        path = self._registry_lookup(q)
        if path:
            return Resolution(q, path, "registry")
        if q in self.menu:
            return Resolution(q, self.menu[q], "start menu")
        starts = sorted(n for n in self.menu if n.startswith(q))
        if starts:
            return Resolution(starts[0], self.menu[starts[0]], "start menu")
        contains = sorted((n for n in self.menu if q in n), key=len)
        if contains:
            return Resolution(contains[0], self.menu[contains[0]], "start menu")
        close = difflib.get_close_matches(q, list(self.menu), n=1, cutoff=0.75)
        if close:
            return Resolution(close[0], self.menu[close[0]], "start menu")
        return None


# Program name (as Windows reports it) -> words that appear in the app's name. Used to spot "chrome" in
# a Start Menu entry called "google chrome" when we only know the shortcut, not the .exe behind it.
KNOWN_PROGRAMS = {"chrome": ("chrome",), "msedge": ("edge",), "firefox": ("firefox",),
                  "brave": ("brave",), "opera": ("opera",), "vivaldi": ("vivaldi",)}
DEFAULT_REUSE = ("chrome", "msedge", "firefox", "brave", "opera", "vivaldi")


def existing_window(resolution: Resolution, reuse=DEFAULT_REUSE):
    """The front-most window of an app that is already running (and is on the reuse list), or None."""
    name = resolution.name.lower()
    target_exe = Path(resolution.target).stem.lower() if resolution.target.lower().endswith(".exe") else ""
    for exe in reuse:
        words = KNOWN_PROGRAMS.get(exe, (exe,))
        if exe == target_exe or exe == name or any(w in name for w in words):
            for w in windows.list_windows():          # front-most first
                if w.exe == exe:
                    return w
    return None


def launch(resolution: Resolution, timeout: float = 10.0, reuse=DEFAULT_REUSE) -> tuple[bool, str]:
    """Start the program, then verify that a window actually appeared.
    Apps on the `reuse` list (browsers) are brought to the front if already open, not started again."""
    try:
        running = existing_window(resolution, tuple(reuse))
    except Exception as exc:                          # never let this shortcut block a normal launch
        log.debug("Could not check for a running copy: %s", exc)
        running = None
    if running is not None:
        if windows.focus(running.hwnd):
            return True, f"'{resolution.name}' was already open; brought it to the front ('{running.title}')"
        log.warning("Could not focus the open '%s' window; starting a new one", resolution.name)
    before = {w.hwnd for w in windows.list_windows()}
    try:
        os.startfile(resolution.target)  # type: ignore[attr-defined]  (Windows only)
    except OSError as exc:
        return False, f"Windows could not start '{resolution.name}' ({resolution.target}): {exc}"
    except AttributeError:
        return False, "Launching programs needs Windows."
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(0.15)
        new = [w for w in windows.list_windows() if w.hwnd not in before]
        if new:
            try:
                windows.focus(new[0].hwnd)             # Windows may open it behind the current window
            except Exception as exc:
                log.debug("Could not bring the new window forward: %s", exc)
            return True, f"Launched '{resolution.name}' (from {resolution.source}); window appeared: '{new[0].title}'"
    # No new window: maybe the app was already running and just came to the front.
    front = windows.foreground_hwnd()
    for w in windows.list_windows():
        if w.hwnd == front and windows.score(w, resolution.name) > 0:
            return True, f"'{resolution.name}' was already running; it is now in front ('{w.title}')"
    return False, (f"Started '{resolution.name}' but no window appeared within {timeout:.0f}s. "
                   "It may be a background app, or still starting.")
