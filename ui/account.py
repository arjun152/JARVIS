"""The local profile made on first launch. Stored only on this PC."""
import json
import os
import re
import time

from core import paths


def _file():
    return paths.app_dir() / "account.json"


def load():
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("name") else None
    except (OSError, ValueError):
        return None


def call_name() -> str:
    """What JARVIS calls the user: their chosen name, else their first name, else nothing."""
    a = load() or {}
    return str(a.get("nickname") or "").strip() or (str(a.get("name") or "").split() or [""])[0]


def handle(data: dict) -> dict:
    """Empty request: return the account. With a name: create or replace it."""
    if "name" not in data:
        return {"account": load()}
    def text(key, limit):
        return str(data.get(key) or "").strip()[:limit]
    name, email, photo = text("name", 60), text("email", 100), str(data.get("photo") or "")
    if not name:
        return {"error": "Enter your name."}
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return {"error": "Check the email address."}
    if data.get("accepted") is not True:
        return {"error": "Accept the terms and privacy policy to continue."}
    if len(photo) > 16000 or not re.fullmatch(r"(data:image/jpeg;base64,[A-Za-z0-9+/=]+|face:[0-9])?", photo):
        photo = ""
    account = {"name": name, "nickname": text("nickname", 30), "email": email, "role": text("role", 60),
               "photo": photo, "accepted_at": (load() or {}).get("accepted_at") or time.strftime("%Y-%m-%d %H:%M"), "policy_version": 1}
    try:
        temp = _file().with_suffix(".tmp")
        temp.write_text(json.dumps(account), encoding="utf-8")
        os.replace(temp, _file())
    except OSError:
        return {"error": "Could not save the account on this PC."}
    return {"account": account}
