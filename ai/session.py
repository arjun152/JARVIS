"""Keeps the last few turns on this PC, so a restart does not lose the thread."""
import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger(__name__)
KEEP = 8
MAX_AGE = 24 * 3600


def load(path: Path) -> list[dict]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if time.time() - data["saved"] > MAX_AGE:
            return []
        return [{"role": m["role"], "content": str(m["content"])} for m in data["turns"]
                if m["role"] in ("user", "assistant")][-KEEP:]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def save(path: Path, history: list[dict]) -> None:
    """Only plain talk is stored: no tool results (pages, files, clipboard)."""
    turns = [{"role": m["role"], "content": str(m["content"])[:600]} for m in history
             if m["role"] in ("user", "assistant") and m.get("content")][-KEEP:]
    try:
        temp = Path(path).with_suffix(".tmp")
        temp.write_text(json.dumps({"saved": time.time(), "turns": turns}, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, path)
    except OSError as exc:
        log.warning("Could not save the conversation: %s", exc)
