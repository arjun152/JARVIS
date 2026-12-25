"""Lets a spoken command ask the running window to close itself."""
import time

_exit_at: float | None = None


def request_exit(delay: float = 3.0) -> None:       # the delay leaves time to say goodbye
    global _exit_at
    _exit_at = time.monotonic() + delay


def exit_due() -> bool:
    return _exit_at is not None and time.monotonic() >= _exit_at


def reset() -> None:
    global _exit_at
    _exit_at = None
