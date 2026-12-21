"""Persistent long-term memory for JARVIS stored under %APPDATA%\\Jarvis\\memory.db."""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional


def default_db_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    folder = base / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "memory.db"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MemoryStore:
    """Thread-safe SQLite memory store for preferences, facts, and notes."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL DEFAULT 'fact',
                    content TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at DESC)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    summary TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def remember(self, content: str, category: str = "fact") -> str:
        cleaned = " ".join((content or "").strip().split())
        cat = (category or "fact").strip().lower()[:32] or "fact"
        if not cleaned:
            return "Nothing to remember."
        now = _now_iso()
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT id FROM memories WHERE lower(content) = lower(?)",
                (cleaned,),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE memories SET category = ?, updated_at = ? WHERE id = ?",
                    (cat, now, existing["id"]),
                )
                conn.commit()
                return f"Updated memory #{existing['id']}: {cleaned}"

            cur = conn.execute(
                """
                INSERT INTO memories (category, content, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (cat, cleaned, now, now),
            )
            conn.commit()
            return f"Saved memory #{cur.lastrowid} [{cat}]: {cleaned}"

    def recall(self, query: str = "", limit: int = 12) -> List[dict]:
        lim = max(1, min(50, int(limit)))
        q = (query or "").strip()
        with self._lock, self._connect() as conn:
            if q:
                like = f"%{q}%"
                rows = conn.execute(
                    """
                    SELECT id, category, content, updated_at
                    FROM memories
                    WHERE content LIKE ? OR category LIKE ?
                    ORDER BY updated_at DESC, id DESC
                    LIMIT ?
                    """,
                    (like, like, lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, category, content, updated_at
                    FROM memories
                    ORDER BY updated_at DESC, id DESC
                    LIMIT ?
                    """,
                    (lim,),
                ).fetchall()
        return [dict(r) for r in rows]

    def forget(self, target: str) -> str:
        t = (target or "").strip()
        if not t:
            return "Specify a memory ID or keyword to forget."
        with self._lock, self._connect() as conn:
            if t.isdigit():
                cur = conn.execute("DELETE FROM memories WHERE id = ?", (int(t),))
            else:
                cur = conn.execute(
                    "DELETE FROM memories WHERE lower(content) LIKE lower(?)",
                    (f"%{t}%",),
                )
            conn.commit()
            if cur.rowcount > 0:
                return f"Forgot {cur.rowcount} matching memory item(s)."
            return "No matching memory found to forget."

    def format_for_prompt(self, limit: int = 12) -> str:
        items = self.recall(query="", limit=limit)
        if not items:
            return ""
        lines = ["What you remember about the user across sessions (use naturally without announcing it):"]
        for item in items:
            lines.append(f"- (#{item['id']}, {item['category']}) {item['content']}")
        return "\n".join(lines)

    def add_episode(self, summary: str) -> None:
        cleaned = " ".join((summary or "").strip().split())
        if not cleaned:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO episodes (summary, created_at) VALUES (?, ?)",
                (cleaned[:400], _now_iso()),
            )
            conn.commit()