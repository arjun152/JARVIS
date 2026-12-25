"""Relay connection and nearby discovery. Starts automatically with the JARVIS app."""
import hashlib, http.client, json, os, secrets, socket, threading, time, urllib.error, urllib.request
from pathlib import Path
from remote import instant

CONFIG = Path(__file__).resolve().parent.parent / "relay.json"
cfg = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
if not cfg:
    cfg = {"url": "https://jarvis-remote-yxyv.onrender.com", "key": secrets.token_hex(32)}
    CONFIG.write_text(json.dumps(cfg))
key = bytes.fromhex(cfg["key"])
channel = hashlib.sha256(key).hexdigest()[:32]
path, local, seen, lock = f"/c/{channel}", threading.local(), {}, threading.Lock()
link = f"{cfg['url']}#{cfg['key']}"
box, started = None, False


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
    if h["p"].startswith(("/phone/send", "/phone/view")):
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


TOKENS = CONFIG.with_name("tokens.json")
tokens: dict = json.loads(TOKENS.read_text()) if TOKENS.exists() else {}     # phone id -> its key
once = {"token": "", "expires": 0}


def device_id() -> str:
    if "id" not in cfg:
        cfg["id"] = "win-" + secrets.token_hex(12)
        CONFIG.write_text(json.dumps(cfg))
    return cfg["id"]


def invite() -> dict:
    """The QR contents: a one-time token, good for five minutes."""
    if once["expires"] - time.time() < 60:
        once.update(token=secrets.token_hex(16), expires=int(time.time()) + 300)
    from remote.phone import local_ip
    return {"device_id": device_id(), "device_name": socket.gethostname(), "host": local_ip(), "port": 8765,
            "token": once["token"], "expires": once["expires"], "version": "1.0",
            "link": link}       # lets a phone on another network pair through the relay


def mac() -> str:
    import uuid
    return "%012x" % uuid.getnode()


def pair(data: dict) -> dict:
    pid = str(data.get("id", ""))[:40]
    if not pid:
        return {}
    mine = tokens.get(pid, "")
    if mine and pid in instant.phones and secrets.compare_digest(getattr(local, "given", "").encode(), mine.encode()):
        return {"device_id": device_id(), "name": socket.gethostname(), "link": link, "token": mine}    # already asked: no new popup
    tokens[pid] = secrets.token_hex(16)
    TOKENS.write_text(json.dumps(tokens))
    once.update(token="", expires=0)                  # used up
    instant.phones[pid] = {"name": str(data.get("name", "Phone"))[:40], "os": str(data.get("os", ""))[:30], "paired": time.time(), "laptop": None, "phone": None}
    instant.STORE.write_text(json.dumps(instant.phones))
    return {"device_id": device_id(), "name": socket.gethostname(), "link": link, "token": tokens[pid], "mac": mac()}


def allowed(given: str, path: str) -> bool:
    local.given = given      # pair() runs next on this thread
    if path == "/pair" and once["token"] and time.time() < once["expires"] and secrets.compare_digest(given.encode(), once["token"].encode()):
        return True
    return any(secrets.compare_digest(given.encode(), t.encode()) for t in tokens.values())


revoked: set = set()      # keys of removed devices


def revoke(pid: str) -> None:
    token = tokens.pop(pid, None)
    if token:
        revoked.add(token)
        TOKENS.write_text(json.dumps(tokens))


def unpair(given: str) -> dict:
    for pid, t in list(tokens.items()):
        if t == given:
            del tokens[pid]
            instant.phones.pop(pid, None)
    TOKENS.write_text(json.dumps(tokens))
    instant.STORE.write_text(json.dumps(instant.phones))
    return {"ok": True}


def qr_svg() -> str:
    import io, qrcode, qrcode.image.svg
    out = io.BytesIO()
    qrcode.make(json.dumps(invite()), image_factory=qrcode.image.svg.SvgPathImage, border=2).save(out)
    return out.getvalue().decode()


def discover():
    """Answer phones searching the same Wi-Fi, and note which paired phones are near."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("0.0.0.0", 8767))
    while True:
        try:
            data, addr = s.recvfrom(512)
            m = json.loads(data)
            if m.get("j") != "find":
                continue
            if m.get("id") in instant.phones:
                instant.phones[m["id"]]["near"] = time.time()
            s.sendto(json.dumps({"j": "here", "name": socket.gethostname(), "channel": channel}).encode(), addr)
        except (OSError, ValueError, AttributeError):
            time.sleep(0.2)


def start(code: str):
    global box, started
    if started:
        return
    started = True
    threading.Thread(target=discover, daemon=True).start()
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        return print("Run install_remote.bat once to enable remote access.")
    box = AESGCM(key)
    for _ in range(4):
        threading.Thread(target=worker, daemon=True).start()
