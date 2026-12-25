"""Connects JARVIS on this laptop to your relay. Start JARVIS with phone.bat first."""
import hashlib, http.client, json, os, secrets, socket, threading, time, urllib.error, urllib.request
from pathlib import Path
import qrcode
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from remote.phone import passcode

CONFIG = Path(__file__).with_name("relay.json")
if CONFIG.exists():
    cfg = json.loads(CONFIG.read_text())
else:
    url = input("Relay address (https://....onrender.com): ").strip().rstrip("/")
    assert url.startswith("https://"), "The address must start with https://"
    cfg = {"url": url, "key": secrets.token_hex(32)}
    CONFIG.write_text(json.dumps(cfg))
key = bytes.fromhex(cfg["key"])
channel = hashlib.sha256(key).hexdigest()[:32]
box, seen, lock = AESGCM(key), {}, threading.Lock()
path, local = f"/c/{channel}", threading.local()


def relay(method, tail, body=None):
    """One connection per thread, kept open so each command skips the setup delay."""
    conn = getattr(local, "conn", None)
    if conn is None:
        host = cfg["url"].split("//", 1)[1]
        kind = http.client.HTTPSConnection if cfg["url"].startswith("https") else http.client.HTTPConnection
        conn = local.conn = kind(host, timeout=40)
    try:
        conn.request(method, path + tail, body)
        r = conn.getresponse()
        return r.status, r.headers.get("X-Id"), r.read()
    except Exception:
        conn.close()
        local.conn = None
        raise


print(f"\nRelay setting CHANNEL:\n  {channel}\nScan this with the JARVIS phone app (keep it private):\n")
qr = qrcode.QRCode(border=2)
qr.add_data(json.dumps({"name": socket.gethostname(), "link": f"{cfg['url']}#{cfg['key']}", "code": passcode()}))
qr.make_image().show()      # opens the QR code as a picture


def handle(rid, data):
    plain = box.decrypt(data[:12], data[12:], b"q" + rid.encode())
    head, body = plain.split(b"\n", 1)
    h = json.loads(head)
    with lock:
        now = time.time()
        for old in [k for k, t in seen.items() if now - t > 300]:
            del seen[old]
        if rid in seen or abs(now - h["t"]) > 120:       # no replayed or stale commands
            return
        seen[rid] = now
    if h["p"].startswith("/phone/send"):
        return
    req = urllib.request.Request("http://127.0.0.1:8765" + h["p"], body if h["m"] == "POST" else None,
                                 h["h"], method=h["m"])
    try:
        r = urllib.request.urlopen(req, timeout=20)
    except urllib.error.HTTPError as e:
        r = e
    except OSError:
        r = None
    status, ctype, out = (r.status, r.headers.get("Content-Type", ""), r.read()) if r else (502, "", b"")
    nonce = os.urandom(12)
    reply = json.dumps({"s": status, "c": ctype}).encode() + b"\n" + out
    relay("POST", f"/reply/{rid}", nonce + box.encrypt(nonce, reply, b"r" + rid.encode()))


def worker():
    while True:
        try:
            status, rid, data = relay("GET", "/next")
            if status == 200:
                handle(rid, data)
            elif status != 204:
                raise OSError(status)
        except Exception as exc:
            print("Waiting for relay:", type(exc).__name__)
            time.sleep(5)


for _ in range(3):
    threading.Thread(target=worker, daemon=True).start()
worker()
