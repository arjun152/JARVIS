"""Action history with undo. Every state-changing tool run is recorded (what, when, and how to
reverse it if that is possible). Typed text, clipboard contents and file contents are never stored."""
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)
MAX_KEEP = 200


@dataclass
class Entry:
    id: int
    ts: float
    tool: str
    summary: str
    group: int | None = None
    undo: dict | None = None
    undone: bool = False


class History:
    def __init__(self, path: Path | None = None, retention_days: int = 30):
        self._lock = threading.Lock()
        self.entries: list[Entry] = []
        self._next = 1
        self._group = 0
        self.path = path
        if path:
            self._load(retention_days)

    # ----- persistence -----
    def _load(self, days: int) -> None:
        try:
            cutoff = time.time() - days * 86400
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    e = Entry(**json.loads(line))
                except (ValueError, TypeError):
                    continue
                if e.ts >= cutoff:
                    self.entries.append(e)
        except OSError:
            return
        self.entries = self.entries[-MAX_KEEP:]
        if self.entries:
            self._next = self.entries[-1].id + 1
            self._group = max(e.group or 0 for e in self.entries)

    def _save(self) -> None:
        if not self.path:
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text("\n".join(json.dumps(e.__dict__) for e in self.entries[-MAX_KEEP:]), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Could not save action history: %s", exc)

    # ----- recording -----
    def new_group(self) -> int:
        """Call at the start of each user request so 'undo that' reverses the whole request."""
        with self._lock:
            self._group += 1
            return self._group

    def record(self, tool: str, summary: str, undo: dict | None = None) -> Entry:
        with self._lock:
            entry = Entry(self._next, time.time(), tool, summary[:300], self._group or None, undo)
            self._next += 1
            self.entries.append(entry)
            del self.entries[:-MAX_KEEP]
            self._save()
            return entry

    # ----- reading -----
    def recent(self, n: int = 3) -> list[Entry]:
        with self._lock:
            return self.entries[-n:]

    def describe_recent(self, n: int = 3) -> str:
        items = self.recent(n)
        if not items:
            return "I haven't done anything yet."
        parts = []
        for e in items:
            ago = max(0, int(time.time() - e.ts))
            when = "just now" if ago < 90 else f"{ago // 60} minutes ago" if ago < 5400 else f"{ago // 3600} hours ago"
            mark = " (undone)" if e.undone else ""
            parts.append(f"{e.summary}{mark}, {when}")
        return "; then ".join(parts)

    # ----- undo -----
    def last_group(self) -> list[Entry]:
        """The not-yet-undone actions of the most recent request, newest first."""
        with self._lock:
            live = [e for e in self.entries if not e.undone]
            if not live:
                return []
            last = live[-1]
            if last.group is None:
                return [last]
            return [e for e in reversed(live) if e.group == last.group]

    def mark_undone(self, entry: Entry) -> None:
        with self._lock:
            entry.undone = True
            self._save()


_default = History()


def default() -> History:
    return _default


def configure(path: Path | None, retention_days: int = 30) -> History:
    """Called once at start-up (main.py) to switch on saving to disk."""
    global _default
    _default = History(path, retention_days)
    return _default


# While an undo (or a routine replaying steps) runs, its own steps must not be recorded as new work.
_local = threading.local()


def is_suppressed() -> bool:
    return bool(getattr(_local, "off", False))


class suppressed:
    def __enter__(self):
        self._was = is_suppressed()
        _local.off = True

    def __exit__(self, *exc):
        _local.off = self._was
