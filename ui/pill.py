"""When the floating pill shows, and when the JARVIS window steps out of the way.

Shared by the app window and the terminal, so both behave the same. Plain logic, no windows: easy to test.

  * The pill shows only while JARVIS is dealing with something you SAID, starting at "Hey Jarvis"
    (capsule.show_on = "wake", the default). It disappears a moment after the conversation ends.
      "voice"  = also for the Right Ctrl key and the mic button
      "always" = the old behaviour: a small pill is always on screen
  * The JARVIS window minimises for the Right Ctrl key or the mic button, not for "Hey Jarvis".
    Typing never minimises it."""
from __future__ import annotations

from typing import Callable

MODES = ("wake", "voice", "always")
LINGER_SECONDS = 0.9          # after the big pill has folded away, so it never vanishes mid-animation


class PillPolicy:
    def __init__(self, settings: Callable[[], dict]):
        self._settings = settings
        self._shown = False               # a voice conversation that deserves the pill is under way
        self._last_active = -1e9

    # ------------------------------------------------------------------ settings
    @property
    def cfg(self) -> dict:
        return self._settings() or {}

    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled", True))

    def mode(self) -> str:
        mode = str(self.cfg.get("show_on", "wake")).lower()
        return mode if mode in MODES else "wake"

    def _hold(self) -> float:
        return float(self.cfg.get("idle_hold_seconds", 3.0))

    # ------------------------------------------------------------------ events
    def voice_start(self, kind: str, now: float) -> bool:
        """The person began a voice command. kind: "wake" (Hey Jarvis) or "manual" (Right Ctrl / mic button).
        Returns True if the JARVIS window should minimise now."""
        if not self.enabled():
            return False
        if self.mode() == "voice" or (self.mode() == "wake" and kind == "wake"):
            self._shown, self._last_active = True, now
        # "Hey Jarvis" only opens the pill: the JARVIS window stays exactly as it was
        return kind != "wake" and bool(self.cfg.get("collapse_terminal", True))

    def dismiss(self) -> None:
        """Right-click on the pill: hide it until the next voice command."""
        self._shown = False

    # ------------------------------------------------------------------ every frame
    def should_show(self, state: str, session_active: bool, now: float) -> bool:
        if not self.enabled():
            return False
        if self.mode() == "always":
            return True
        if not self._shown:
            return False
        if state != "idle" or session_active:
            self._last_active = now
        elif now - self._last_active > self._hold() + LINGER_SECONDS:
            self._shown = False
        return self._shown
