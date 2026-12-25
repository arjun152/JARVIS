"""Opens the app window at once, before the slow parts of JARVIS load. Standard library only."""
import os
import secrets
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

WEB = Path(__file__).parent / "web"
TYPES = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript", "devices.js": "text/javascript",
         "style.css": "text/css", "icon.png": "image/png"}
server = proc = None
token = secrets.token_urlsafe(18)
ready = threading.Event()          # set once the real app has taken over this server


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        if (self.headers.get("Host") or "").split(":")[0] not in ("127.0.0.1", "localhost"):
            return self.send_error(403)
        if url.path.startswith("/api/"):
            return self.later()
        name = url.path.lstrip("/") or "index.html"
        if name not in TYPES or (name == "index.html" and parse_qs(url.query).get("k") != [token]):
            return self.send_error(404)
        body = (WEB / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES[name])
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.later()

    def later(self):
        """Hold the request until the app is ready, then have the page ask again."""
        if not ready.wait(90):
            return self.send_error(503)
        self.send_response(307)
        self.send_header("Location", self.path)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()


def _chrome():
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                found = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
                if os.path.isfile(found):
                    return found
            except OSError:
                pass
    except ImportError:
        pass
    return None


def open_now():
    global server, proc
    try:
        exe = _chrome()
        if not exe:
            return                              # the normal, slower start takes over
        from core import paths
        profile = paths.app_dir() / "app_window"
        profile.mkdir(parents=True, exist_ok=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/?k={token}"
        proc = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
                                 "--no-default-browser-check", "--start-maximized",
                                 "--disable-features=Translate,AutofillServerCommunication,CalculateNativeWinOcclusion",
                                 "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"])
    except Exception:
        proc = None
