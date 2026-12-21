"""Global stop flag. Every long-running automation step checks it, so a single
emergency-stop signal (hotkey in Stage 7) can halt whatever JARVIS is doing."""
import threading

stop_event = threading.Event()


class Stopped(Exception):
    """Raised inside an action when the emergency stop is triggered."""


def check() -> None:
    if stop_event.is_set():
        raise Stopped("stopped by emergency stop")


def request_stop() -> None:
    stop_event.set()


def clear() -> None:
    stop_event.clear()
