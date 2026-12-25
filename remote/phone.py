"""Control JARVIS from a phone on the same network. Starts with the JARVIS app ("/phone off" stops it).
Traffic is plain HTTP: use it only on your own Wi-Fi, or through Tailscale."""
from __future__ import annotations

import subprocess
import os
import hmac
import json
import re
import secrets
import socket
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from automation import clipboard, system_controls
from remote import agent, instant, screen
from core import paths
from ui import account

PORT = 8765
MAX_TRIES, LOCK_SECONDS, MAX_BODY = 8, 300, 4096

PAGE = (Path(__file__).with_name("page.html")).read_text(encoding="utf-8")
ICON = Path(__file__).resolve().parent.parent / "assets" / "jarvis.png"
MAX_FILE = 500 * 1024 * 1024


def save_upload(stream, name: str, size: int, folder: Path) -> str:
    """Stream one file from the phone into folder, never overwriting and never opening it."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[-120:] or "file"
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name):
        name = "_" + name
    folder.mkdir(parents=True, exist_ok=True)
    target, n = folder / name, 1
    while target.exists():
        target, n = folder / f"{Path(name).stem} ({n}){Path(name).suffix}", n + 1
    part = target.with_name(target.name + ".part")
    try:
        with part.open("wb") as out:
            while size:
                chunk = stream.read(min(size, 65536))
                if not chunk:
                    raise OSError("upload interrupted")
                out.write(chunk)
                size -= len(chunk)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target.name


def level(data: dict) -> dict:
    kind = data.get("kind")
    if kind not in ("volume", "brightness"):
        return {"error": "Unknown control"}
    try:
        if "level" in data:
            return {"level": getattr(system_controls, "set_" + kind)(int(data["level"]))}
        return {"level": getattr(system_controls, "get_" + kind)()}
    except Exception as exc:
        return {"error": str(exc)}


def share_clipboard(data: dict) -> dict:
    """Set the laptop clipboard when text is given, otherwise return what is on it."""
    try:
        if "text" in data:
            clipboard.set_text(str(data["text"])[:1000])
            return {"ok": True}
        return {"text": (clipboard.get_text() or "")[:100_000]}
    except clipboard.ClipboardError as exc:
        return {"error": str(exc)}


def passcode() -> str:
    """An 8-digit code, created once. Delete phone_code.txt to get a new one."""
    file = paths.app_dir() / "phone_code.txt"
    if file.exists():
        code = file.read_text(encoding="utf-8").strip()
        if len(code) >= 8:
            return code
    code = f"{secrets.randbelow(10**8):08d}"
    file.write_text(code, encoding="utf-8")
    return code


VIEW = """<!doctype html><meta charset=utf-8><title>Phone screen</title><body style="margin:0;background:#000;color:#aaa;font:14px sans-serif;display:grid;place-items:center;height:100vh">
<p id=m>Tap the notification on your phone to start sharing.</p><img id=i hidden style="max-width:100vw;max-height:100vh">
<script>let u;(async function f(){try{const r=await fetch('/phone/view.jpg?'+Date.now());if(r.status==200){const n=URL.createObjectURL(await r.blob());i.src=n;if(u)URL.revokeObjectURL(u);u=n;i.hidden=false;m.hidden=true}else{i.hidden=true;m.hidden=false}}catch(e){}setTimeout(f,250)})()</script>"""


TOAST = """Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$n=New-Object System.Windows.Forms.NotifyIcon
$n.Icon=[System.Drawing.SystemIcons]::Information; $n.Visible=$true
$n.ShowBalloonTip(6000,$env:J_TITLE,$env:J_TEXT,'None'); Start-Sleep 7; $n.Dispose()"""


def toast(title: str, text: str) -> None:
    """A Windows notification. The phone's words travel as variables, never as script."""
    if os.name == "nt":
        subprocess.Popen(["powershell", "-NoProfile", "-Command", TOAST], creationflags=0x08000000,
                         env={**os.environ, "J_TITLE": title or "Phone", "J_TEXT": text or " "})


def local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))        # sends nothing, only picks the network card
            return s.getsockname()[0]
        except OSError:                             # no route, e.g. a network with no gateway
            try:
                addresses = socket.gethostbyname_ex(socket.gethostname())[2]
            except OSError:
                addresses = []
            return next((a for a in addresses if not a.startswith("127.")), "127.0.0.1")


class PhoneLink:
    def __init__(self, app, code: str | None = None):
        self.app = app
        self.code = code or passcode()
        self.shot = (0.0, b"")
        self.log: deque = deque(maxlen=100)
        self.failures: dict = {}
        self.server = None

    def note(self, kind, payload):
        """Called for every JARVIS event, so the phone can show what happened."""
        if kind == "reply_end":
            self.log.appendleft(f"JARVIS: {self.app.ctl.last_reply}")
        elif kind == "reply" and payload:
            self.log.appendleft(f"JARVIS: {payload}")
        elif kind == "error" and payload:
            self.log.appendleft(f"Error: {payload}")

    def pending(self):
        request = self.app.pending
        return None if request is None or request.wait(0) else request

    def handle(self, path: str, data: dict) -> dict:
        if path == "/command":
            text = str(data.get("text", "")).strip()[:500]
            if text.startswith("/"):                # settings and API keys stay on the laptop
                self.log.appendleft("Commands starting with / only work on the laptop.")
            elif text:
                self.log.appendleft(f"You: {text}")
                if self.pending() is not None:      # a new command must not count as yes
                    self.app.answer(False)
                self.app.submit(text)
        elif path == "/answer":
            request = self.pending()
            if request is not None and data.get("id") == id(request):
                self.app.answer(data.get("yes") is True)
        elif path == "/stop":
            self.app.ctl.stop()
        request = self.pending()
        return {"name": socket.gethostname(), "busy": self.app.ctl.busy, "log": list(self.log),
                "ask": {"id": id(request), "question": request.question} if request else None}

    def start(self, port: int = PORT, host: str = "0.0.0.0") -> int:
        link = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, code, body=b"", ctype="application/json", tag=""):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                if tag:
                    self.send_header("X-Frame", tag)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/phone/view"):      # this laptop's own window only
                    if self.client_address[0] != "127.0.0.1" or not self.headers.get("Host", "").startswith("127.0.0.1:"):
                        return self.send(403)
                    if self.path == "/phone/view":
                        return self.send(200, VIEW.encode(), "text/html; charset=utf-8")
                    when, picture = link.shot
                    return self.send(200, picture, "image/jpeg") if time.monotonic() - when < 5 else self.send(204)
                if self.path == "/":
                    self.send(200, PAGE.encode(), "text/html; charset=utf-8")
                elif self.path == "/hello":      # name and picture only, for the app's nearby radar
                    who = account.load() or {}
                    self.send(200, json.dumps({"app": "jarvis", "name": who.get("name") or socket.gethostname(),
                                               "photo": who.get("photo", "")}).encode())
                elif self.path == "/icon.png" and ICON.exists():
                    self.send(200, ICON.read_bytes(), "image/png")
                elif re.fullmatch(r"/faces/[0-9]\.webp", self.path):       # the 3D faces the Windows app uses
                    face = Path(__file__).resolve().parent.parent / "ui" / "web" / "faces" / self.path[-6:]
                    self.send(200, face.read_bytes(), "image/webp") if face.exists() else self.send(404)
                else:
                    self.send(404)

            def do_POST(self):
                if self.path not in ("/command", "/answer", "/stop", "/status", "/level", "/upload",
                                     "/cmd", "/phone/poll", "/phone/send", "/pair", "/unpair", "/friend", "/screen", "/touch", "/me", "/profile", "/clipboard", "/phone/frame", "/phone/note"):
                    return self.send(404)
                ip, now = self.client_address[0], time.monotonic()
                tries, since = link.failures.get(ip, (0, now))
                if now - since > LOCK_SECONDS:
                    tries, since = 0, now
                if tries >= MAX_TRIES:
                    return self.send(429)
                given = self.headers.get("X-Code", "")
                if not (hmac.compare_digest(given.encode(), link.code.encode()) or agent.allowed(given, self.path)):
                    if given not in agent.revoked:      # a removed device must not lock out the others
                        link.failures[ip] = (tries + 1, since)
                    return self.send(401)
                link.failures.pop(ip, None)
                pid = next((i for i, t in agent.tokens.items() if t == given), "")
                if not pid and re.fullmatch(r"web-[a-z0-9]{6,20}", self.headers.get("X-Device", "")):
                    pid = self.headers["X-Device"]                  # a browser using the link
                    if pid not in instant.phones:
                        ua = self.headers.get("User-Agent", "")
                        kind = "tablet" if "iPad" in ua else "phone" if "Mobi" in ua else "laptop" if ua else "browser"
                        instant.phones[pid] = {"name": "Browser", "kind": kind, "laptop": None, "phone": None}
                        instant.STORE.write_text(json.dumps(instant.phones))
                waiting = bool(pid) and not instant.approved(pid)
                if waiting and self.path not in ("/friend", "/status", "/unpair", "/pair", "/phone/poll"):
                    return self.send(403)
                off = bool(pid) and instant.phones.get(pid, {}).get("off", False)
                if off and self.path not in ("/friend", "/status", "/unpair", "/pair", "/phone/poll"):
                    return self.send(403)
                if self.path in ("/screen", "/touch", "/me", "/profile", "/clipboard") and not pid:
                    return self.send(403)           # only a device you accepted may see or control the screen
                if self.path == "/phone/frame":       # one picture of an accepted phone's screen
                    size = int(self.headers.get("Content-Length", 0))
                    if not pid or not 0 < size <= 1_500_000:
                        return self.send(403)
                    link.shot = (time.monotonic(), self.rfile.read(size))
                    return self.send(200, b"{}")
                if self.path == "/upload":
                    try:
                        size = int(self.headers.get("Content-Length", -1))
                        if not 0 <= size <= MAX_FILE:
                            return self.send(413)
                        self.connection.settimeout(30)
                        saved = save_upload(self.rfile, unquote(self.headers.get("X-Name", "file")),
                                            size, Path.home() / "Downloads" / "JARVIS")
                    except (OSError, ValueError):
                        return self.send(500)
                    link.log.appendleft(f"JARVIS: Saved {saved} to Downloads/JARVIS.")
                    return self.send(200, json.dumps({"saved": saved}).encode())
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    if not 0 <= size <= (16384 if self.path == "/clipboard" else MAX_BODY):
                        raise ValueError
                    data = json.loads(self.rfile.read(size) or b"{}")
                    if not isinstance(data, dict):
                        raise ValueError
                except ValueError:
                    return self.send(400)
                if self.path == "/phone/note":
                    if not pid:
                        return self.send(403)
                    toast(str(data.get("title", ""))[:80], str(data.get("text", ""))[:200])
                    return self.send(200, b"{}")
                if self.path == "/screen":
                    try:
                        picture, tag = screen.frame(data)
                    except Exception:               # locked PC, or no permission to capture
                        return self.send(503)
                    try:
                        return self.send(200 if picture else 204, picture or b"", "image/jpeg", tag)
                    except ConnectionError:         # the phone closed the view mid-picture
                        return None
                if self.path == "/touch":
                    if data.get("a") in ("click", "double", "right"):
                        link.log.appendleft(f"You: Screen {data['a']} click")
                    return self.send(200, json.dumps(screen.touch(data)).encode())
                if self.path == "/clipboard":
                    link.log.appendleft("You: Used the clipboard")
                    return self.send(200, json.dumps(share_clipboard(data)).encode())
                if self.path == "/me":           # lets an accepted phone copy the laptop's profile
                    a = account.load() or {}
                    return self.send(200, json.dumps({k: a.get(k, "") for k in ("name", "nickname", "email", "role", "photo")}).encode())
                if self.path == "/profile":
                    instant.profile(pid, data)
                    return self.send(200, b"{}")
                if self.path == "/friend":
                    if pid and isinstance(data.get("yes"), bool):
                        instant.decide(pid, "phone", data["yes"])
                    p = instant.phones.get(pid, {})
                    reply = {"name": socket.gethostname(), "phone": p.get("phone", True), "laptop": p.get("laptop", True)}
                elif self.path == "/status" and (waiting or off):
                    reply = {"name": socket.gethostname(), "busy": False, "log": [], "ask": None}
                elif self.path == "/level":
                    reply = level(data)
                elif self.path == "/cmd":
                    reply = instant.run(data)
                    if data.get("a") != "move":
                        link.log.appendleft(f"You: {str(data.get('a'))[:60]}")
                elif self.path == "/pair":
                    reply = agent.pair(data)
                elif self.path == "/unpair":
                    reply = agent.unpair(given)
                elif self.path == "/phone/poll":
                    if pid:
                        data["id"] = pid     # the key says which phone this is
                    reply = instant.poll(data)
                elif self.path == "/phone/send":
                    if ip != "127.0.0.1":            # only the laptop may command the phone
                        return self.send(403)
                    reply = instant.queue(data)
                else:
                    reply = link.handle(self.path, data)
                self.send(200, json.dumps(reply).encode())

        self.server = ThreadingHTTPServer((host, port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        if port == PORT:                 # relay and nearby discovery start with the app
            agent.start(self.code)
        return self.server.server_address[1]

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
