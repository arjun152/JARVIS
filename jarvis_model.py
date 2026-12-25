"""JARVIS working model: pair a phone, open Notepad, move and click the mouse.
Run on Windows:  py -3.11 jarvis_model.py     (no extra packages needed)
Use only on a Wi-Fi network you trust: traffic is not encrypted yet."""
import ctypes, json, secrets, socket, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8766
TOKENS = Path(__file__).with_name("paired_phones.json")
CODE = f"{secrets.randbelow(10**6):06d}"
tries = 0

PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>JARVIS</title>
<style>body{font:16px system-ui;background:#000;color:#fff;margin:0;padding:20px;text-align:center}
input,button{font:inherit;padding:14px;margin:6px;border-radius:30px;border:1px solid #444;background:#161616;color:#fff}
#pad{height:45vh;border:1px solid #555;border-radius:24px;touch-action:none;display:grid;place-items:center;opacity:.8}</style>
<h2>JARVIS</h2><p id="msg">Enter the code shown on your laptop.</p>
<div id="pair"><input id="code" inputmode="numeric" maxlength="6"><button id="go">Pair</button></div>
<div id="main" hidden><button id="note">Open Notepad</button><div id="pad">Drag to move. Tap to click.</div>
<button id="left">Left click</button><button id="right">Right click</button></div>
<script>
const $=i=>document.getElementById(i);let token=localStorage.getItem('jt'),last,moved,dx=0,dy=0,busy=false;
const show=p=>{$('pair').hidden=p;$('main').hidden=!p;$('msg').textContent=p?'Paired':'Enter the code shown on your laptop.'};
async function send(body){try{const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Token':token||''},body:JSON.stringify(body)});
const d=await r.json();if(r.status==401){token=null;show(false)}$('msg').textContent=d.msg;return d}catch(e){$('msg').textContent='Laptop not reachable'}}
show(!!token);
$('go').onclick=async()=>{const d=await send({do:'pair',code:$('code').value});if(d&&d.token){token=d.token;localStorage.setItem('jt',token);show(true)}};
$('note').onclick=()=>send({do:'notepad'});$('left').onclick=()=>send({do:'left'});$('right').onclick=()=>send({do:'right'});
async function flush(){if(busy)return;busy=true;while(dx||dy){const x=dx,y=dy;dx=dy=0;await send({do:'move',x,y})}busy=false}
$('pad').onpointerdown=e=>{last=[e.clientX,e.clientY];moved=0;$('pad').setPointerCapture(e.pointerId)};
$('pad').onpointermove=e=>{if(!last)return;const x=e.clientX-last[0],y=e.clientY-last[1];last=[e.clientX,e.clientY];moved+=Math.abs(x)+Math.abs(y);dx+=x*1.6;dy+=y*1.6;flush()};
$('pad').onpointerup=()=>{if(moved<8)send({do:'left'});last=null};$('pad').onpointercancel=()=>last=null;
</script>"""

def load():
    try:
        return json.loads(TOKENS.read_text())
    except (OSError, ValueError):
        return []

def mouse(flags, x=0, y=0):
    ctypes.windll.user32.mouse_event(flags, x, y, 0, 0)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200, PAGE, "text/html")

    def do_POST(self):
        global tries
        try:
            if self.path != "/api" or self.headers.get("Content-Type") != "application/json":
                raise ValueError
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size < 1000:
                raise ValueError
            req = json.loads(self.rfile.read(size))
            action = req["do"]
            if action == "pair":
                if tries >= 5:
                    return self.reply(429, {"msg": "Too many tries. Restart the laptop program."})
                if req.get("code") != CODE:
                    tries += 1
                    return self.reply(403, {"msg": "Wrong code"})
                token = secrets.token_hex(24)
                TOKENS.write_text(json.dumps(load() + [token]))
                return self.reply(200, {"msg": "Paired", "token": token})
            if self.headers.get("X-Token") not in load():
                return self.reply(401, {"msg": "Please pair again"})
            if action == "notepad":
                subprocess.Popen(["notepad.exe"])
            elif action == "move":
                clamp = lambda v: max(-500, min(500, int(v)))
                mouse(0x0001, clamp(req["x"]), clamp(req["y"]))
            elif action == "left":
                mouse(0x0002); mouse(0x0004)
            elif action == "right":
                mouse(0x0008); mouse(0x0010)
            else:
                raise ValueError
            self.reply(200, {"msg": "Done"})
        except (ValueError, KeyError, TypeError):
            self.reply(400, {"msg": "Bad request"})

def lan_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"

if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"On your phone open:  http://{lan_ip()}:{PORT}\nPairing code:  {CODE}\nPress Ctrl+C to stop.")
    server.serve_forever()
