"""Instant laptop controls for the phone, and the queue of commands for the phone."""
import ctypes, json, os, re, subprocess, time, webbrowser
from collections import deque
from pathlib import Path

_queue: deque = deque(maxlen=40)
STORE = Path(__file__).resolve().parent.parent / "phones.json"
phones: dict = json.loads(STORE.read_text()) if STORE.exists() else {}


def run(data: dict) -> dict:
    try:
        import pyautogui as ui
        ui.FAILSAFE, ui.PAUSE = False, 0
        key = lambda k: lambda: ui.press(k)
        lock = lambda: ctypes.windll.user32.LockWorkStation()
        actions = {
            "Chrome": lambda: os.startfile("chrome"), "Notepad": lambda: subprocess.Popen(["notepad"]),
            "Calculator": lambda: subprocess.Popen(["calc"]), "YouTube": lambda: webbrowser.open("https://youtube.com"),
            "Screenshot": lambda: ui.hotkey("win", "printscreen"), "Lock": lock, "Lock laptop": lock,
            "Sleep": lambda: subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]),
            "Shut down": lambda: subprocess.Popen(["shutdown", "/s", "/t", "30"]),
            "Left click": ui.click, "Right click": lambda: ui.click(button="right"),
            "Previous": key("prevtrack"), "Play": key("playpause"), "Pause": key("playpause"),
            "Next": key("nexttrack"), "Vol −": key("volumedown"), "Vol +": key("volumeup"),
            "Start show": key("f5"), "Black screen": key("b"), "End show": key("esc"),
            "◀ Slide": key("left"), "Slide ▶": key("right"),
        }
        a = data.get("a")
        if a in ("Play", "Pause"):
            tube = [w for w in getattr(ui, "getWindowsWithTitle", lambda t: [])("YouTube")]
            if tube:
                try:
                    tube[0].activate()
                    time.sleep(0.15)
                    ui.press("k")
                    return {"ok": True}
                except Exception:
                    pass
        if a == "move":
            ui.moveRel(int(data["x"]), int(data["y"]))
        elif a in actions:
            actions[a]()
        else:
            return {"error": "Unknown action"}
        return {"ok": True}
    except Exception as exc:
        return {"error": str(exc)[:80]}


APP_LINK = STORE.with_name("app_link.txt")


def approved(pid: str) -> bool:
    """True once both sides accepted. None means waiting, False means rejected."""
    p = phones.get(pid, {})
    return p.get("laptop", True) is True and p.get("phone", True) is True


def decide(pid: str, side: str, yes: bool) -> None:
    if pid in phones:
        phones[pid][side] = bool(yes)
        STORE.write_text(json.dumps(phones))


def app_link(new=None) -> str:
    """The Android download address shown beside the pairing code."""
    if new is not None and str(new).startswith(("https://", "http://")):
        APP_LINK.write_text(str(new)[:300])
    return APP_LINK.read_text() if APP_LINK.exists() else "https://jarvisconnect.vercel.app/"


def kind(p: dict) -> str:
    """phone, tablet, laptop or browser, from what the device told us about itself."""
    if p.get("kind"):
        return p["kind"]
    text = f'{p.get("os", "")} {p.get("name", "")}'.lower()
    if any(w in text for w in ("ipad", "tablet", " tab ")):
        return "tablet"
    if any(w in text for w in ("windows", "macos", "mac os", "macbook", "linux", "laptop", "desktop")):
        return "laptop"
    return "browser" if p.get("name") == "Browser" else "phone"


def manage(data: dict) -> None:
    """Disconnect (stays paired), reconnect, or remove a device."""
    pid = data.get("connect") or data.get("disconnect")
    if pid in phones:
        phones[pid]["off"] = "disconnect" in data
    gone = data.get("remove")
    if gone in phones:
        from remote import agent
        agent.revoke(gone)
        if gone.startswith("web-"):     # a browser keeps polling: block it until "Add a phone" is opened
            phones[gone] = {"name": "Browser", "laptop": False}
        else:
            phones.pop(gone)
        for entry in [e for e in _queue if e[1] == gone]:
            _queue.remove(entry)
    if pid or gone:
        STORE.write_text(json.dumps(phones))


def unblock() -> None:
    """Let removed browsers ask to pair again."""
    blocked = [i for i, p in list(phones.items()) if i.startswith("web-") and p.get("laptop") is False]
    for i in blocked:
        phones.pop(i, None)
    if blocked:
        STORE.write_text(json.dumps(phones))


def profile(pid: str, data: dict) -> None:
    """The name and picture chosen on the phone, shown in the laptop's device list."""
    if pid not in phones:
        return
    name, pic = str(data.get("name", "")).strip()[:40], str(data.get("photo", ""))
    if name:
        phones[pid]["owner"] = name
    if re.fullmatch(r"face:[0-9]|data:image/jpeg;base64,[A-Za-z0-9+/=]{1,17900}", pic):
        phones[pid]["pic"] = pic
    STORE.write_text(json.dumps(phones))


def listing() -> list:
    now = time.time()
    return [{"id": i, "name": p["name"] if not p.get("owner") else f'{p["owner"]}’s {"computer" if kind(p) == "laptop" else kind(p)}', "battery": p.get("battery"), "online": not p.get("off") and now - p.get("seen", 0) < 15, "off": p.get("off", False), "kind": kind(p),
             "near": now - p.get("near", 0) < 15, "chosen": p.get("chosen", False), "pic": p.get("pic", ""),
             "seen": p.get("seen"), "loc": p.get("loc"), "waiting": p.get("laptop", True) is None, "accepted": approved(i)} for i, p in list(phones.items()) if False not in (p.get("laptop", True), p.get("phone", True))]


def prefs(data: dict) -> None:
    """Remember the chosen phone and each phone's picture."""
    pick, pid, pic = data.get("select"), data.get("picFor"), str(data.get("pic", ""))
    if pick in phones:
        for i, p in phones.items():
            p["chosen"] = i == pick
    if pid in phones and pic.startswith("data:image/jpeg;base64,") and len(pic) < 18000:
        phones[pid]["pic"] = pic
    if pick in phones or pid in phones:
        STORE.write_text(json.dumps(phones))


def queue(data: dict) -> dict:
    if data.get("a") and data.get("to") in phones and approved(data["to"]) and not phones[data["to"]].get("off"):
        _queue.append((time.time(), data["to"], {"a": str(data["a"]), "text": str(data.get("text", ""))[:1000]}))
    return {"phones": listing()}


def poll(data: dict) -> dict:
    pid = str(data.get("id", ""))[:40]
    if not pid:
        return {"commands": []}
    new = pid not in phones
    phones.setdefault(pid, {}).update(name=str(data.get("name", "Phone"))[:40], battery=data.get("battery"), seen=time.time())
    if new:
        STORE.write_text(json.dumps(phones))
    save = time.time() - phones[pid].get("saved", 0) > 60          # keeps "last seen" after a restart
    try:                                        # the app sends {"lat", "lon", "accuracy", "time"}
        loc = data["location"]
        lat, lon = float(loc["lat"]), float(loc["lon"])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            at = min(float(loc.get("time") or time.time()), time.time())
            if at >= phones[pid].get("loc", {}).get("time", 0):    # only the last one is kept
                phones[pid]["loc"] = {"lat": lat, "lon": lon, "accuracy": round(float(loc.get("accuracy") or 0)), "time": at}
                save = True
    except (KeyError, TypeError, ValueError):
        pass
    if save:
        phones[pid]["saved"] = time.time()
        STORE.write_text(json.dumps(phones))
    if phones[pid].get("off"):
        return {"commands": []}
    mine = [e for e in _queue if e[1] == pid]
    for e in mine:
        _queue.remove(e)
    return {"commands": [c for t, _, c in mine if time.time() - t < 60]}
