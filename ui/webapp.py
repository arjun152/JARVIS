"""The JARVIS app window.

A small local web server (127.0.0.1 only, protected by a random per-launch key) feeds the live state to a
HUD page that is shown in its own app-style window (Chrome in --app mode: no tabs, no address bar).
This module is the same brain the terminal uses (Controller, HudState, switcher...) with a different face."""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import secrets as pysecrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ai import naming, switcher
from ai.llm import PROVIDERS, provider_model, set_provider_model, switch_client
from automation import system_controls, target
from core import config as config_mod
from core import paths, secrets, shortcut
from ui import account, dock, hud
from ui.capsule import Capsule, caption_for
from ui.pill import PillPolicy
from core import lifecycle
import gesture
from gesture import camera as gcam
from gesture import engine as gengine
from gesture.actions import GestureActions, LEGEND
from voice import speaker, stt
from voice.tts import VOICES
from voice.interrupt import SpeechInterrupter

log = logging.getLogger(__name__)
WEB_DIR = Path(__file__).with_name("web")
FRAME_SECONDS = 1 / 25
WHO_CLASS = {"YOU": "you", "JARVIS": "jarvis", "SYS": "sys", "ERR": "err", "ASK": "ask"}


def _mask(key):
    return "" if not key else ("•" * 4 + key[-4:] if len(key) > 8 else "set")


def set_window_icon(hwnd) -> None:
    """Give the window the JARVIS icon before it appears, so the taskbar doesn't wait for the page."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        path = str(WEB_DIR.parent.parent / "assets" / "jarvis_inverted.ico")
        for which, size in ((0, 32), (1, 256)):                     # small and big icon
            icon = user32.LoadImageW(None, path, 1, size, size, 0x10)
            if icon:
                user32.SendMessageW(hwnd, 0x80, which, icon)
    except Exception:
        pass                                                        # an icon must never stop the app


MOBILE_NOTE = "Want it on your phone? Use our mobile app ⋯"

class WebApp:
    def __init__(self, controller, wake_listener=None):
        self.ctl, self.wake = controller, wake_listener
        self.st = hud.HudState()
        self.lock = threading.RLock()
        self.pending = None
        self.by_voice = False
        self.followup = True
        self.capsule = self.interrupter = None
        self.pill = PillPolicy(lambda: self._cfg().get("capsule", {}))
        self.step_text = self.last_reply = ""
        self.was_active = False
        self.hwnd = None
        self.open_panel = None                 # one-shot: tells the page to open a panel ("ai")
        self.stop_event = threading.Event()
        self.token = pysecrets.token_urlsafe(18)
        self.phone = None                     # the phone page server, when it is on
        self.server: ThreadingHTTPServer | None = None
        self.port = 0
        self.proc = None
        self.tasks_ok = self.tasks_fail = 0
        self._last_cfg_sync = 0.0
        self._snap_at, self._snap_bytes = 0.0, b""
        self._rctrl_down = self._rctrl_clean = False
        self.gesture_engine = None
        self.gesture_actions = None
        self.cam = {"downloading": False, "progress": 0.0, "error": "", "list": [], "probing": False}
        self.gate = None
        self.enroll = None
        self.dl = {"active": False, "progress": 0.0, "error": ""}
        if getattr(controller, "agent", None) is not None:
            controller.agent.before_action = self.step_aside

    # ------------------------------------------------------------------ helpers
    def _cfg(self):
        return self.ctl.voice.cfg

    def line(self, text, who="SYS", color=hud.TXT2):
        with self.lock:
            self.st.say(who, text, color)

    # ------------------------------------------------------------------ the frame loop (30 per second)
    def frame(self):
        target.remember()
        self.ctl.check_silence_timeout(silence_sec=float(self.st.end_silence or 1.8))
        with self.lock:
            for kind, payload in self.ctl.drain():
                self.handle_event(kind, payload)
            state, level = self.ctl.visual_state(), self.ctl.visual_level()
            spectrum = self.ctl.visual_spectrum()
            self.st.tick(state, level, spectrum)
            now = time.monotonic()
            if now - self._last_cfg_sync > 1.0:
                self._last_cfg_sync = now
                self.sync_config()
            self.drive_capsule(state, level, spectrum)
            request, gesture.REQUESTS["camera"] = gesture.REQUESTS.get("camera"), None
            if request == "on":
                ok, message = self.start_camera()
                if not ok:
                    self.line(message, "SYS", hud.ORANGE)
                    self.open_panel = "camera"
            elif request == "off" and self.gesture_engine is not None:
                self.stop_camera()

    def handle_event(self, kind, payload):
        self.st.apply_event(kind, payload)
        if self.phone is not None:
            self.phone.note(kind, payload)
        if kind in ("step", "note", "ok") and payload:
            self.step_text = str(payload)
        if kind == "ok":
            self.tasks_ok += 1
        elif kind in ("failed", "error"):
            self.tasks_fail += 1
        if kind == "reply" and payload:
            self.last_reply = str(payload)
        if kind in ("wake", "voice_start"):
            self.voice_started("wake" if kind == "wake" else "manual")
        if kind == "heard":
            self.by_voice = True
        elif kind == "confirm":
            self.pending = payload
        elif kind == "dictate":
            threading.Timer(0.3, self.resume_dictation).start()
        elif kind in ("reply", "reply_end"):
            self.maybe_followup()
        elif kind == "relisten":
            threading.Timer(0.35, self.ctl.followup_listen).start()

    def maybe_followup(self):
        if self.followup and (self.by_voice or self.ctl.session_active) and not getattr(self.ctl.agent, "dictating", False):
            threading.Timer(0.25, self.ctl.followup_listen).start()

    def resume_dictation(self):
        if not getattr(self.ctl.agent, "dictating", False):
            return
        if self.ctl.busy:
            threading.Timer(0.2, self.resume_dictation).start()
        elif not self.ctl.recording:
            self.ctl.voice_toggle()

    def sync_config(self):
        v = self._cfg().get("voice", {})
        st = self.st
        st.stt_engine = str(v.get("stt_engine", "?"))
        st.conversation = bool(v.get("conversation_mode", True))
        st.idle_timeout = v.get("session_idle_timeout_seconds", 0) or 0
        st.end_silence = v.get("end_of_speech_silence_seconds", 1.8)
        st.wake_on = bool(self.wake is not None and self.wake.running)
        try:
            provider, slot = switcher.current()
            st.ai_label = switcher.label(provider, slot)
            st.ai_model = provider_model(self._cfg(), provider)
        except Exception:
            pass

    def watch_levels(self):
        logging.getLogger("screen_brightness_control").setLevel(logging.ERROR)   # warns on every read on some screens
        rounds = 0
        while not self.stop_event.is_set():
            readings = [("volume", system_controls.get_volume)]
            if rounds % 10 == 0:                        # reading brightness is slow: every 30 seconds is enough
                readings.append(("brightness", system_controls.get_brightness))
            for name, read in readings:
                try:
                    setattr(self.st, name, read())
                except Exception:
                    setattr(self.st, name, None)
            rounds += 1
            self.stop_event.wait(3)

    # ------------------------------------------------------------------ capsule + interrupt (same as the terminal)
    def start_capsule(self):
        cfg = self._cfg()
        cap = cfg.get("capsule", {})
        if cap.get("enabled", True) and dock.available() and not Capsule.available():
            self.line("The capsule needs Pillow. Run: .venv\\Scripts\\pip install pillow  (then restart).", "SYS", hud.ORANGE)
        if cap.get("enabled", True) and Capsule.available():
            self._make_capsule()
        if cap.get("voice_interrupt", True) and self.ctl.voice is not None:
            self.interrupter = SpeechInterrupter(self.ctl, cfg)
            self.interrupter.start()

    def _make_capsule(self):
        # created hidden unless it is meant to be always on screen: it appears when you say "Hey Jarvis"
        self.capsule = Capsule(self._cfg(), on_click=self.capsule_click, on_hide=self.capsule_hide,
                               start_visible=self.pill.mode() == "always")
        self.capsule.start()

    def set_capsule(self, on):
        self._cfg().setdefault("capsule", {})["enabled"] = bool(on)
        if on and self.capsule is None and Capsule.available():
            self._make_capsule()
        if not on:
            self.pill.dismiss()                    # the frame loop hides it (the policy says no while disabled)

    def capsule_hide(self):
        """Right-click on the pill."""
        if self.pill.mode() == "always":
            self.set_capsule(False)
        else:
            self.pill.dismiss()                    # gone until the next voice command

    def capsule_click(self):
        dock.bring_back(self._window())

    def voice_started(self, kind):
        """The person began a voice command ("wake" = Hey Jarvis, "manual" = Right Ctrl or the mic button)."""
        if self.pill.voice_start(kind, time.monotonic()) and self.capsule is not None:
            hwnd = self._window()
            if hwnd and not dock.is_minimized(hwnd):
                dock.minimize(hwnd)                # typing never gets here, so typing never minimises

    def step_aside(self):
        """Minimise JARVIS before it opens or types into another app, so the app is not hidden behind it."""
        if not self._cfg().get("capsule", {}).get("collapse_terminal", True):
            return
        hwnd = self._window()
        if hwnd and not dock.is_minimized(hwnd):
            dock.minimize(hwnd)
            time.sleep(0.25)

    def _window(self):
        if not self.hwnd or not dock.available():
            self.hwnd = dock.find_app_window("JARVIS") if dock.available() else None
        return self.hwnd

    def drive_capsule(self, state, level, spectrum):
        tail = (self.st.partial or self.last_reply or "")[-90:] if state == "speaking" else ""
        if self.capsule is not None:
            self.capsule.update(state, level, spectrum, caption_for(state, self.step_text, tail))
            self.capsule.set_visible(self.pill.should_show(state, bool(self.ctl.session_active), time.monotonic()))
            getattr(self.capsule, "show_text", lambda *a: None)(state, self.st.partial or "", self.last_reply or "")
        active = state != "idle"
        if active and not self.was_active:
            self.step_text = ""
        self.was_active = active

    # ------------------------------------------------------------------ what the page shows
    def snapshot(self) -> dict:
        with self.lock:
            st, cfg = self.st, self._cfg()
            try:
                provider, slot = switcher.current()
                status = self.ctl.agent.client.get_key_status().get("status", "ready")
            except Exception:
                provider, slot, status = cfg["ai"].get("provider", "groq"), 1, "ready"
            providers = []
            from core import providers as _p
            for name in _p.known(cfg):
                providers.append({
                    "name": name, "model": provider_model(cfg, name), "active": name == provider,
                    "slots": [{"slot": n, "masked": _mask(secrets.get_key(secrets.key_name(name, n))),
                               "active": name == provider and n == slot} for n in secrets.slots_with_keys(name)]})
            panel, self.open_panel = self.open_panel, None
            if panel is None and speaker.UI_REQUEST.get("panel"):
                panel, speaker.UI_REQUEST["panel"] = speaker.UI_REQUEST["panel"], None
            gate = self._gate()
            en = self.enroll
            voice = {
                "libs": speaker.libraries_ok(), "model": gate.model_ready(), "enrolled": gate.enrolled(),
                "enabled": bool(cfg.get("speaker", {}).get("enabled")), "active": gate.active(),
                "threshold": cfg.get("speaker", {}).get("threshold", 0.45),
                "downloading": self.dl["active"], "progress": round(self.dl["progress"], 3), "error": self.dl["error"],
                "score": getattr(self.ctl.voice, "last_score", None),
                "enroll": {"active": bool(en and en.active), "step": en.step if en else 0, "total": len(speaker.PROMPTS),
                           "prompt": en.prompt if en else "", "level": round(en.level, 3) if en else 0,
                           "recording": bool(en and en.recording), "message": en.message if en else "",
                           "result": en.result if en else None},
                "tts_voice": cfg["voice"].get("tts_voice", ""), "voices": [{"name": k, "id": v} for k, v in VOICES.items()],
            }
            return {
                "state": st.state, "level": round(st.level_s, 3), "spectrum": [round(v, 3) for v in (st.spectrum or [])[:48]],
                "caption": caption_for(st.state, self.step_text, (st.partial or "")[-90:]),
                "assistant": naming.name(cfg), "now": time.strftime("%H:%M"), "date": time.strftime("%a %d %b").upper(),
                "ai": {"label": st.ai_label, "model": st.ai_model, "status": status, "provider": provider, "slot": slot},
                "stt": st.stt_engine, "wake": bool(st.wake_on), "conversation": bool(st.conversation), "session": bool(st.session),
                "recording": bool(self.ctl.recording), "busy": bool(self.ctl.busy),
                "lines": [{"t": l["t"], "who": l["who"], "cls": WHO_CLASS.get(l["who"], "sys"), "text": l["text"]}
                          for l in st.lines[-60:]],
                "partial": st.partial or "",
                "feed": [{"t": t, "label": label, "status": status_} for t, label, status_ in list(st.feed)[:14]],
                "cpu": round(st.cpu, 1), "ram": round(st.ram, 1), "volume": st.volume, "brightness": st.brightness,
                "down": round(st.down_rate), "up": round(st.up_rate),
                "cpu_hist": [round(v, 1) for v in list(st.cpu_hist)[-80:]],
                "mic_hist": [round(v, 3) for v in list(st.mic_hist)[-120:]],
                "stt_latency": st.stt_latency, "reply_latency": st.reply_latency,
                "shown": getattr(self, "shown", False),
                "tasks_ok": self.tasks_ok, "tasks_fail": self.tasks_fail,
                "confirm": getattr(self.pending, "question", None),
                "providers": providers, "capsule": bool(self.capsule is not None and cfg.get("capsule", {}).get("enabled", True)),
                "interrupt": bool(self.interrupter is not None and self.interrupter.enabled),
                "camera": self.camera_state(),
                "voice": voice, "perf": cfg.get("general", {}).get("performance", "auto"), "open_panel": panel,
            }

    # ------------------------------------------------------------------ hand gestures through a camera
    def _actions(self) -> GestureActions:
        if self.gesture_actions is None:
            self.gesture_actions = GestureActions(self.ctl, self._cfg, lambda: self.pending, self.answer,
                                                  lambda text: self.line("Gesture: " + text, "SYS", hud.TXT2),
                                                  engine=lambda: self.gesture_engine)
        return self.gesture_actions

    def camera_state(self) -> dict:
        eng = self.gesture_engine
        g = self._cfg().get("gestures", {})
        status = eng.status() if eng is not None else {"running": False, "connecting": False, "error": "", "hand": False,
                                                       "gesture": "none", "label": "-", "fps": 0, "last": "", "mouse": False, "source": ""}
        if eng is None and self.cam["error"]:
            status["error"] = self.cam["error"]
        status["mode"] = self.gesture_actions.mode_label() if self.gesture_actions is not None else ""
        return {"libs": gcam.libraries_ok(), "model": gengine.model_ready(), "downloading": self.cam["downloading"],
                "progress": round(self.cam["progress"], 3), "cameras": self.cam["list"], "probing": self.cam["probing"],
                "source": str(g.get("source", "0")), "hold": g.get("hold_seconds", 0.7), "step": g.get("volume_step", 5),
                "air_mouse": bool(g.get("air_mouse", True)), "legend": LEGEND, **status}

    def download_hand_model(self):
        if self.cam["downloading"]:
            return

        def work():
            self.cam.update(downloading=True, progress=0.0, error="")
            try:
                gengine.download_model(lambda f: self.cam.update(progress=f))
            except Exception as exc:
                self.cam["error"] = f"Download failed: {exc}"
            finally:
                self.cam["downloading"] = False

        threading.Thread(target=work, daemon=True).start()

    def probe_cameras(self):
        if self.cam["probing"]:
            return

        def work():
            self.cam["probing"] = True
            try:
                self.cam["list"] = gcam.list_cameras()
            finally:
                self.cam["probing"] = False

        threading.Thread(target=work, daemon=True).start()

    def start_camera(self, source_text=None) -> tuple[bool, str]:
        g = self._cfg().setdefault("gestures", {})
        try:
            source = gcam.parse_source(source_text if source_text not in (None, "") else g.get("source", "0"))
        except ValueError as exc:
            return False, str(exc)
        if not gcam.libraries_ok():
            return False, "Hand tracking needs one add-on: run  .venv\\Scripts\\pip install mediapipe  and restart."
        if not gengine.model_ready():
            return False, "Download the hand model first."
        if self.gesture_engine is not None:
            self.gesture_engine.stop()
        self.cam["error"] = ""
        self.gesture_engine = gengine.GestureEngine(self._cfg(), lambda n, i: self._actions().handle(n, i))
        self.gesture_engine.start(source)
        g["source"], g["enabled"] = str(source), True
        config_mod.save(self._cfg())
        self.line("Camera on: hand gestures are active. Nothing is recorded or sent anywhere.", "SYS", hud.GREEN)
        return True, "Starting the camera..."

    def stop_camera(self) -> None:
        if self.gesture_engine is not None:
            self.gesture_engine.stop()
            self.gesture_engine = None
        self.gesture_actions = None                              # presentation and brightness modes end with the camera
        self._cfg().setdefault("gestures", {})["enabled"] = False
        config_mod.save(self._cfg())
        self.line("Camera off.", "SYS", hud.GREEN)

    def camera_frame(self):
        return self.gesture_engine.frame_jpeg() if self.gesture_engine is not None else None

    def camera_hand(self) -> dict:
        eng = self.gesture_engine
        return eng.hand_data() if eng is not None else {"running": False, "points": []}

    def _gate(self):
        if self.gate is None:
            self.gate = speaker.get_gate(self._cfg())
        return self.gate

    def download_voice_model(self):
        if self.dl["active"]:
            return

        def work():
            self.dl.update(active=True, progress=0.0, error="")
            try:
                speaker.download_model(lambda f: self.dl.update(progress=f))
                self._gate().preload()
            except Exception as exc:
                self.dl["error"] = f"Download failed: {exc}"
            finally:
                self.dl["active"] = False

        threading.Thread(target=work, daemon=True).start()

    def start_enrollment(self):
        gate = self._gate()
        if not (speaker.libraries_ok() and gate.model_ready()):
            self.dl["error"] = "Download the voice model first."
            return
        self.enroll = speaker.Enrollment(gate, self._cfg())
        self.enroll.start()

    def _record_voice(self):
        self.enroll.record()
        if self.enroll.result:                  # keep the lock on after a restart
            config_mod.save(self._cfg())

    def set_lock(self, on: bool):
        gate = self._gate()
        if on and not gate.enrolled():
            self.line("I don't know your voice yet. Open the VOICE panel and set it up first.", "SYS", hud.ORANGE)
            return False
        self._cfg().setdefault("speaker", {})["enabled"] = bool(on)
        config_mod.save(self._cfg())
        self.line("Voice lock on: only your voice is obeyed." if on else "Voice lock off: JARVIS listens to everyone.", "SYS", hud.GREEN)
        return True

    def set_tts_voice(self, voice_id: str):
        if voice_id not in VOICES.values():
            return False
        self._cfg()["voice"]["tts_voice"] = voice_id
        config_mod.save(self._cfg())
        if getattr(self.ctl, "speaker", None) is not None:
            self.ctl.speaker.set_voice(voice_id)
        return True

    def test_voice(self):
        spk = getattr(self.ctl, "speaker", None)
        if spk is not None:
            threading.Thread(target=lambda: spk.say(f"Hi, I'm {naming.name(self._cfg()).title()}. How can I help?", wait=True), daemon=True).start()

    def snapshot_bytes(self) -> bytes:
        """The state as JSON, rebuilt at most 20 times a second however often the page asks."""
        now = time.monotonic()
        if now - self._snap_at > 0.05 or not self._snap_bytes:
            self._snap_bytes = json.dumps(self.snapshot()).encode()
            self._snap_at = now
        return self._snap_bytes

    # ------------------------------------------------------------------ typed commands (same set as the terminal)
    def submit(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        with self.lock:
            if self.pending is not None and not text.startswith("/"):
                self.pending.resolve(text.lower() in ("y", "yes"))
                self.pending = None
                return
        if text.startswith("/"):
            self.run_command(text)
        else:
            self.by_voice = False
            with self.lock:
                self.st.say("YOU", text, hud.WHITE)
            self.ctl.submit(text)

    def answer(self, yes: bool):
        with self.lock:
            if self.pending is not None:
                self.pending.resolve(bool(yes))
                self.pending = None

    def set_voice_option(self, key, value, message):
        cfg = self._cfg()
        old = cfg["voice"].get(key)
        cfg["voice"][key] = value
        problems = config_mod.validate(cfg)
        if problems:
            cfg["voice"][key] = old
            self.line("; ".join(problems), "ERR", hud.RED)
            return
        config_mod.save(cfg)
        self.sync_config()
        self.line(message, "SYS", hud.GREEN)

    def start_phone(self):
        """Serve the phone page on the local network (no internet needed)."""
        from remote.phone import PhoneLink, local_ip
        try:
            if self.phone is None:
                link = PhoneLink(self)
                link.start()
                self.phone = link
            self.line(MOBILE_NOTE, "SYS", hud.TXT2)
        except OSError as exc:
            self.line(f"Phone page could not start: {exc}", "ERR", hud.RED)

    def set_phone(self, on: bool):
        cfg = self._cfg()
        cfg.setdefault("general", {})["phone_remote"] = on
        config_mod.save(cfg)
        if on:
            self.start_phone()
            return
        if self.phone is not None:
            self.phone.stop()
            self.phone = None
        self.line("Phone control is off.", "SYS", hud.GREEN)

    def run_command(self, text: str):
        low = text.lower()
        cfg = self._cfg()
        if low in ("/phone", "/phone on", "/phone off"):
            self.set_phone(low != "/phone off")
            return
        if low == "/help":
            self.open_panel = "help"
            self.line("Command guide opened.")
        elif low == "/clear":
            with self.lock:
                self.st.lines.clear()
        elif low.startswith("/capsule"):
            arg = low[8:].strip()
            if arg in ("on", "off"):
                self.set_capsule(arg == "on")
                self.line(f"Capsule {arg}.", "SYS", hud.GREEN)
            else:
                self.line("Usage: /capsule on | off")
        elif low.startswith("/interrupt"):
            arg = low[10:].strip()
            if arg in ("on", "off") and self.interrupter is not None:
                self.interrupter.enabled = arg == "on"
                self.line(f"Talking over JARVIS to stop it is {arg}.", "SYS", hud.GREEN)
            else:
                self.line("Usage: /interrupt on | off  (needs a microphone)")
        elif low == "/voice" or low.startswith("/voice "):
            arg = low[6:].strip()
            gate = self._gate()
            if arg in ("on", "off"):
                self.set_lock(arg == "on")
            elif arg == "clear":
                gate.clear()
                config_mod.save(cfg)
                self.line("Your voiceprint was deleted and the lock is off.", "SYS", hud.GREEN)
            elif arg.startswith("threshold"):
                try:
                    cfg["speaker"]["threshold"] = float(arg.split()[1])
                    problems = config_mod.validate(cfg)
                    if problems:
                        raise ValueError(problems[0])
                    config_mod.save(cfg)
                    self.line(f"Voice match bar set to {cfg['speaker']['threshold']:.2f} (higher = stricter).", "SYS", hud.GREEN)
                except (IndexError, ValueError) as exc:
                    self.line(f"Usage: /voice threshold 0.45  ({exc})")
            else:
                self.open_panel = "voice"
                state = "on" if gate.active() else "off" if gate.enrolled() else "not set up"
                self.line(f"Voice lock: {state}. Opened the VOICE panel. (/voice on|off|clear|threshold X)")
        elif low == "/light" or low.startswith("/light "):
            general = cfg.setdefault("general", {})
            arg = low[6:].strip() or ("off" if general.get("performance") == "low" else "on")
            if arg in ("on", "off"):
                general["performance"] = "low" if arg == "on" else "auto"
                config_mod.save(cfg)
                self.line("Light mode is on: fewer animations, less CPU. Type /light off to undo." if arg == "on"
                          else "Light mode is off.", "SYS", hud.GREEN)
            else:
                self.line("Usage: /light on | off")
        elif low.startswith("/perf"):
            arg = low[5:].strip()
            if arg in ("auto", "low", "high"):
                cfg.setdefault("general", {})["performance"] = arg
                config_mod.save(cfg)
                self.line({"auto": "Performance: auto (adapts to your PC).", "low": "Performance: low (lightest on the CPU).",
                           "high": "Performance: high (smoothest, 60 fps)."}[arg], "SYS", hud.GREEN)
            else:
                self.line(f"Performance is {cfg.get('general', {}).get('performance', 'auto')}. Usage: /perf auto | low | high")
        elif low == "/camera" or low.startswith("/camera "):
            arg = low[7:].strip()
            if arg == "on":
                ok, message = self.start_camera()
                self.line(message, "SYS", hud.GREEN if ok else hud.ORANGE)
                if not ok:
                    self.open_panel = "camera"
            elif arg == "off":
                self.stop_camera()
            elif arg == "list":
                self.probe_cameras()
                self.open_panel = "camera"
            else:
                self.open_panel = "camera"
                self.line("Opened the HANDS panel. (/camera on | off | list)")
        elif low == "/name" or low.startswith("/name "):
            self.set_name(text[5:])
        elif low == "/shortcut":
            ok, message = shortcut.ensure()
            self.line(message, "SYS", hud.GREEN if ok else hud.RED)
        elif low == "/signin":
            from browser import signin
            try:
                self.line(signin.open_for_signin(), "SYS", hud.GREEN)
            except Exception as exc:
                self.line(str(exc), "ERR", hud.RED)
        elif low == "/keys" or low == "/key" or low.startswith("/key "):
            self.open_panel = "ai"
            self.line("AI CORE panel opened: add, switch or remove keys there.")
        elif low.startswith("/delkey"):
            target_ = switcher.parse_target(low[7:])
            if target_ is None or target_[1] == "new":
                self.line("Usage: /delkey groq 2")
            else:
                self.delete_key(*target_)
        elif low.startswith("/addprovider"):
            parts = text.split()
            if len(parts) != 4:
                self.line("Usage: /addprovider NAME ADDRESS MODEL", "SYS", hud.ORANGE)
                self.line("e.g. /addprovider openrouter https://openrouter.ai/api/v1/chat/completions openrouter/free")
            else:
                self.add_provider(parts[1], parts[2], parts[3])
        elif low == "/provider" or low.startswith("/provider "):
            arg = low[9:].strip()
            if not arg:
                provider, slot = switcher.current()
                self.line(f"Main AI: {switcher.label(provider, slot)} ({provider_model(cfg, provider)}).")
            else:
                parsed = switcher.parse_target(arg)
                if parsed is None or parsed[1] == "new":
                    self.line("Usage: /provider groq | gemini [SLOT]")
                else:
                    self.switch_provider(*parsed)
        elif low == "/model" or low.startswith("/model "):
            self.change_model(text[6:].strip())
        elif low.startswith("/stt"):
            choice = low[4:].strip()
            if choice not in ("offline", "cloud", "auto"):
                self.line("Usage: /stt offline | cloud | auto")
            elif choice == "offline" and not stt.offline_available():
                self.line("faster-whisper is not installed. Run install_offline_stt.bat first.", "ERR", hud.RED)
            else:
                self.set_voice_option("stt_engine", choice, f"Speech recognition: {choice}.")
                threading.Thread(target=lambda: stt.preload(cfg), daemon=True).start()
        elif low.startswith("/idle") or low.startswith("/pause"):
            key = "session_idle_timeout_seconds" if low.startswith("/idle") else "end_of_speech_silence_seconds"
            try:
                value = float(low.split(None, 1)[1])
                self.set_voice_option(key, value, f"{key.replace('_', ' ')} = {value:g}")
            except (IndexError, ValueError):
                self.line(f"Usage: {low.split()[0]} SECONDS")
        elif low == "/conversation":
            self.set_voice_option("conversation_mode", not self.st.conversation,
                                  f"Conversation mode {'off' if self.st.conversation else 'on'}.")
        elif low == "/followup":
            self.followup = not self.followup
            self.line(f"Follow-up listening {'on' if self.followup else 'off'}.")
        else:
            self.line("Unknown command. Type /help.", "SYS", hud.ORANGE)

    def set_name(self, text):
        cfg = self._cfg()
        if not text.strip():
            self.line(f"My name is {naming.name(cfg)}. To change it: /name Friday")
            return False
        new = naming.clean_name(text)
        if not new:
            self.line("Pick a short name using letters only.", "SYS", hud.ORANGE)
            return False
        cfg.setdefault("general", {})["assistant_name"] = new
        config_mod.save(cfg)
        self.line(f'I\'m {new} now. To wake me, say "{naming.wake_phrase(cfg)}".', "SYS", hud.GREEN)
        return True

    # ------------------------------------------------------------------ keys and providers (used by buttons and commands)
    def add_provider(self, name, url, model):
        from core import providers, config as config_mod
        cfg = self._cfg()
        try:
            added = providers.add(cfg, name, url, model)
        except ValueError as exc:
            self.line(str(exc), "SYS", hud.RED)
            return False
        config_mod.save(cfg)
        self.line(f"Added {added}. Now paste its key in the AI CORE panel, or type /key {added}.", "SYS", hud.GREEN)
        return True

    def switch_provider(self, provider, slot=None):
        ok, message = switcher.switch(provider, slot)
        self.line(message, "SYS", hud.GREEN if ok else hud.RED)
        self.sync_config()
        return ok, message

    def store_key(self, provider, slot, key, url="", model=""):
        from core import providers, config as config_mod
        name = providers.normalize(provider)
        if name is None:
            return False, "Provider names use letters and numbers only, e.g. openrouter."
        cfg = self._cfg()
        if name not in providers.known(cfg):              # a new service: it needs an address and a model first
            preset = providers.PRESETS.get(name, ("", ""))
            url, model = url or preset[0], model or preset[1]
            if not (url and model):
                return False, f"'{name}' is new. Also fill in its Address and Model, then store the key again."
            try:
                providers.add(cfg, name, url, model)
            except ValueError as exc:
                return False, str(exc)
            config_mod.save(cfg)
        provider = name
        if slot == "new" or not slot:
            slot = secrets.next_free_slot(provider) if slot == "new" else secrets.active_slot(provider)
        if slot is None:
            return False, f"All {secrets.MAX_SLOTS} slots are used."
        try:
            secrets.set_key(secrets.key_name(provider, int(slot)), key)
        except (ValueError, RuntimeError) as exc:
            return False, str(exc)
        switch_client(self.ctl.agent.client, cfg)       # the new key joins the rotation at once
        self.line(f"{switcher.label(provider, int(slot))} key stored.", "SYS", hud.GREEN)
        return True, f"Stored in slot {slot}."

    def delete_key(self, provider, slot=None):
        slot = slot or secrets.active_slot(provider)
        secrets.delete_key(secrets.key_name(provider, slot))
        self.ctl.agent.client._key = None
        self.line(f"{switcher.label(provider, slot)} key removed.", "SYS", hud.GREEN)

    def change_model(self, model):
        cfg = self._cfg()
        active = cfg["ai"].get("provider", "groq")
        if not model:
            self.line(f"{active.title()} model: {provider_model(cfg, active)}.")
            return
        if " " in model or len(model) > 80:
            self.line("A model name is one word, e.g. /model gemini-3.8-flash", "SYS", hud.ORANGE)
            return
        set_provider_model(cfg, active, model)
        config_mod.save(cfg)
        switch_client(self.ctl.agent.client, cfg)
        self.sync_config()
        self.line(f"{active.title()} now uses {model}.", "SYS", hud.GREEN)

    # ------------------------------------------------------------------ hotkey, server, window
    def start_hotkeys(self):
        try:
            import keyboard
        except ImportError:
            return

        def on_key(event):
            if event.name == "right ctrl":
                if event.event_type == "down":
                    if not self._rctrl_down:
                        self._rctrl_down, self._rctrl_clean = True, True
                elif self._rctrl_down:
                    self._rctrl_down = False
                    if self._rctrl_clean:
                        threading.Thread(target=self.ctl.user_toggle, daemon=True).start()
            elif event.event_type == "down":
                self._rctrl_clean = False

        keyboard.hook(on_key)

    def start_server(self, port: int = 0) -> int:
        app = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _ok_host(self):
                host = (self.headers.get("Host") or "").split(":")[0]
                return host in ("127.0.0.1", "localhost")

            def _send(self, code, body=b"", ctype="application/json", cache="no-store"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", cache)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _authorised(self, query=None):
                key = self.headers.get("X-Jarvis-Key") or (query or {}).get("k", [""])[0]
                return self._ok_host() and pysecrets.compare_digest(key, app.token)

            def _stream(self):
                """Live video as one long response, a new JPEG the moment the camera delivers it."""
                engine = app.gesture_engine
                if engine is None:
                    return self._send(204, b"", "image/jpeg")
                self.close_connection = True
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                seq = 0
                try:
                    while engine is app.gesture_engine and (engine.running or engine.connecting) and not app.stop_event.is_set():
                        seq, jpeg = engine.next_jpeg(seq)
                        if jpeg:
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpeg) + jpeg + b"\r\n")
                except OSError:
                    pass                                             # the page closed the view

            def do_GET(self):
                url = urlparse(self.path)
                query = parse_qs(url.query)
                if url.path == "/api/state":
                    if not self._authorised():
                        return self._send(403, b'{"error":"forbidden"}')
                    return self._send(200, app.snapshot_bytes())
                if url.path == "/api/camera/frame.jpg":
                    if not self._authorised(query):
                        return self._send(403, b"", "image/jpeg")
                    data = app.camera_frame()
                    return self._send(200 if data else 204, data or b"", "image/jpeg")
                if url.path == "/api/camera/hand":
                    if not self._authorised():
                        return self._send(403, b'{"error":"forbidden"}')
                    return self._send(200, json.dumps(app.camera_hand()).encode())
                if url.path == "/api/camera/stream":
                    if not self._authorised(query):
                        return self._send(403, b"", "image/jpeg")
                    return self._stream()
                if url.path in ("/", "/index.html"):
                    if not self._authorised(query):
                        return self._send(403, b"Forbidden", "text/plain")
                    name = "index.html"
                else:
                    name = url.path.lstrip("/")
                    if not self._ok_host() or name not in ("devices.js", "app.js", "style.css", "icon.png", *(f"faces/{i}.webp" for i in range(10))):
                        return self._send(404, b"Not found", "text/plain")
                file = WEB_DIR / name
                ctype = "image/webp" if name.endswith(".webp") else mimetypes.guess_type(name)[0] or "application/octet-stream"
                self._send(200, file.read_bytes(), ctype + "; charset=utf-8" if ctype.startswith("text") or "javascript" in ctype else ctype,
                           "max-age=3600" if name.startswith("faces/") else "no-store")

            def do_POST(self):
                if not self._authorised():
                    return self._send(403, b'{"error":"forbidden"}')
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    data = json.loads(self.rfile.read(min(length, 20000)) or b"{}")
                except (ValueError, json.JSONDecodeError):
                    return self._send(400, b'{"error":"bad request"}')
                result = app.api(urlparse(self.path).path, data)
                self._send(200 if result is not None else 404, json.dumps(result or {"error": "unknown"}).encode())

        from ui import early
        if early.proc is not None and port == 0:          # the window is already open on this server
            self.token, self.server = early.token, early.server
            self.server.RequestHandlerClass = Handler
            self.port = self.server.server_address[1]
            early.ready.set()
            return self.port
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, name="WebAppServer", daemon=True).start()
        return self.port

    def api(self, path: str, data: dict):
        """Buttons on the page. Returns a dict, or None for an unknown path."""
        if path == "/api/account":
            return account.handle(data)
        if path in ("/api/devices", "/api/phone_send"):
            from remote import agent, instant
            if path == "/api/phone_send":
                return instant.queue(data)
            instant.prefs(data)
            instant.manage(data)
            if data.get("qr"):
                instant.unblock()
            if "answer" in data:
                instant.decide(str(data["answer"]), "laptop", data.get("yes") is True)
            url, app_qr = instant.app_link(data.get("appUrl")), ""
            if data.get("qr") and url:
                try:
                    import io, qrcode, qrcode.image.svg
                    out = io.BytesIO()
                    qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, border=2).save(out)
                    app_qr = out.getvalue().decode()
                except ImportError:
                    pass
            code = self.phone.code if self.phone else ""
            try:
                qr = agent.qr_svg() if data.get("qr") else ""
            except ImportError:
                qr = ""
            from remote.phone import local_ip
            return {"phones": instant.listing(), "passkey": agent.invite()["token"] if data.get("qr") else "",
                    "address": local_ip(), "paired": max([p.get("paired", 0) for p in instant.phones.values()], default=0), "qr": qr, "appUrl": url, "appQr": app_qr}
        if path == "/api/input":
            threading.Thread(target=self.submit, args=(str(data.get("text", "")),), daemon=True).start()
            return {"ok": True}
        if path == "/api/mic":
            threading.Thread(target=self.ctl.user_toggle, daemon=True).start()
            return {"ok": True}
        if path == "/api/stop":
            self.ctl.stop()
            self.line("Stopped.", "SYS", hud.ORANGE)
            return {"ok": True}
        if path == "/api/confirm":
            self.answer(bool(data.get("yes")))
            return {"ok": True}
        if path == "/api/provider":
            ok, message = self.switch_provider(str(data.get("provider", "")), data.get("slot") or None)
            return {"ok": ok, "message": message}
        if path == "/api/key":
            ok, message = self.store_key(str(data.get("provider", "")), data.get("slot"), str(data.get("key", "")),
                                          str(data.get("url", "")), str(data.get("model", "")))
            return {"ok": ok, "message": message}
        if path == "/api/delkey":
            self.delete_key(str(data.get("provider", "")), data.get("slot"))
            return {"ok": True}
        if path == "/api/capsule":
            self.set_capsule(bool(data.get("on")))
            return {"ok": True}
        if path == "/api/interrupt":
            if self.interrupter is not None:
                self.interrupter.enabled = bool(data.get("on"))
            return {"ok": True}
        if path == "/api/clear":
            with self.lock:
                self.st.lines.clear()
            return {"ok": True}
        if path == "/api/camera/download":
            self.download_hand_model()
            return {"ok": True}
        if path == "/api/camera/list":
            self.probe_cameras()
            return {"ok": True}
        if path == "/api/camera/start":
            ok, message = self.start_camera(str(data.get("source", "")))
            return {"ok": ok, "message": message}
        if path == "/api/camera/stop":
            self.stop_camera()
            return {"ok": True}
        if path == "/api/camera/settings":
            g = self._cfg().setdefault("gestures", {})
            if "hold" in data:
                g["hold_seconds"] = max(0.3, min(3.0, float(data["hold"])))
            if "step" in data:
                g["volume_step"] = max(1, min(25, int(data["step"])))
            if "air_mouse" in data:
                g["air_mouse"] = bool(data["air_mouse"])
                if not g["air_mouse"] and self.gesture_engine is not None:
                    self.gesture_engine.set_mouse_mode(False)
            config_mod.save(self._cfg())
            return {"ok": True}
        if path == "/api/voice/download":
            self.download_voice_model()
            return {"ok": True}
        if path == "/api/voice/enroll_start":
            self.start_enrollment()
            return {"ok": True}
        if path == "/api/voice/record":
            if self.enroll is not None and self.enroll.active:
                threading.Thread(target=self._record_voice, daemon=True).start()
            return {"ok": True}
        if path == "/api/voice/cancel":
            if self.enroll is not None:
                self.enroll.cancel()
            return {"ok": True}
        if path == "/api/voice/lock":
            return {"ok": self.set_lock(bool(data.get("on")))}
        if path == "/api/voice/clear":
            self._gate().clear()
            config_mod.save(self._cfg())
            self.line("Your voiceprint was deleted and the lock is off.", "SYS", hud.GREEN)
            return {"ok": True}
        if path == "/api/name":
            return {"ok": self.set_name(str(data.get("name", ""))[:40])}
        if path == "/api/tts":
            return {"ok": self.set_tts_voice(str(data.get("voice", "")))}
        if path == "/api/tts_test":
            self.test_voice()
            return {"ok": True}
        if path == "/api/quit":
            self.stop_event.set()
            return {"ok": True}
        return None

    def open_window(self) -> None:
        from ui import early
        if early.proc is not None:
            self.proc = early.proc
            return
        url = f"http://127.0.0.1:{self.port}/?k={self.token}"
        exe = None
        try:
            from automation import mychrome
            exe = mychrome.chrome_path()
        except Exception:
            pass
        if exe:
            profile = paths.app_dir() / "app_window"
            profile.mkdir(parents=True, exist_ok=True)
            self.proc = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
                                          "--no-default-browser-check", "--start-maximized",                 # on screen at once, so the intro paints
                                          "--disable-features=Translate,AutofillServerCommunication,CalculateNativeWinOcclusion",
                                          "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding"])
            return
        import webbrowser
        webbrowser.open(url)

    def fit_window(self) -> None:
        """Keep the new window out of sight until the page has its name, then show it maximized."""
        if os.name != "nt":
            self.shown = True
            return
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        pid = self.proc.pid if self.proc is not None else None

        def title(hwnd) -> str:
            text = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, text, 256)
            return text.value

        def first_window():
            found = []

            def visit(hwnd, _):
                owner, cls = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                user32.GetClassNameW(hwnd, cls, 64)
                if owner.value == pid and cls.value == "Chrome_WidgetWin_1" and user32.IsWindowVisible(hwnd) and title(hwnd):
                    found.append(hwnd)
                return True

            user32.EnumWindows(callback(visit), 0)
            return found[0] if found else dock.find_app_window("JARVIS")

        hwnd, end = None, time.monotonic() + 15
        while hwnd is None and time.monotonic() < end:
            hwnd = first_window()
            time.sleep(0.01)
        if hwnd is None:
            self.shown = True
            return
        try:
            self.shown = True                                             # visible now: play the intro at once
            if title(hwnd) != "JARVIS":
                end = time.monotonic() + 8
                while title(hwnd) != "JARVIS" and time.monotonic() < end:
                    time.sleep(0.02)
            set_window_icon(hwnd)
        finally:                                                          # whatever happens, never leave it hidden
            class Placement(ctypes.Structure):
                _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                            ("minimum", wintypes.POINT), ("maximum", wintypes.POINT), ("normal", wintypes.RECT)]
            place = Placement()
            place.length, place.showCmd = ctypes.sizeof(place), 3         # maximized
            place.normal = wintypes.RECT(80, 60, 1280, 760)               # where "restore down" puts it
            user32.SetWindowPlacement(hwnd, ctypes.byref(place))
            user32.SetForegroundWindow(hwnd)
            user32.RedrawWindow(hwnd, None, None, 0x0001 | 0x0080 | 0x0100)   # paint now, not on first click
            self.hwnd = hwnd
            self.shown = True                                             # the page may start its intro

    def run(self) -> None:
        self.start_server()
        self.sync_config()
        self.open_window()                        # show the window first; the rest loads behind it
        threading.Thread(target=self.fit_window, daemon=True).start()
        self.st.say("SYS", f'Ready. Say "{naming.wake_phrase(self._cfg())}", tap Right Ctrl, or type.', hud.TXT2)
        active = self._cfg()["ai"].get("provider", "groq")
        secrets.use_slots(self._cfg()["ai"].get("key_slots"))
        if not secrets.get_active_key(active):
            self.st.say("ERR", f"No {active.title()} key stored. Open the AI CORE panel to add one.", hud.RED)
            self.open_panel = "ai"
        if self.wake is not None and not self.wake.running and not getattr(self.wake, "loading", False):
            self.st.say("SYS", "Wake word is off (openwakeword missing). Run setup.bat once.", hud.ORANGE)
        general = self._cfg().setdefault("general", {})
        if not general.get("speed_profile_applied"):               # existing installs: shorter pause before it answers
            voice_cfg = self._cfg()["voice"]
            if voice_cfg.get("end_of_speech_silence_seconds", 0.8) > 0.9:
                voice_cfg["end_of_speech_silence_seconds"] = 0.8
            general["speed_profile_applied"] = True
            config_mod.save(self._cfg())
        if general.get("shortcut_icon") != 2 and os.name == "nt":      # first launch: a proper icon on the Desktop
            ok, message = shortcut.ensure()
            if ok:
                general["shortcut_created"] = True
                general["shortcut_icon"] = 2
                config_mod.save(self._cfg())
            if not ok:
                self.st.say("SYS", message, hud.ORANGE)
        if not general.get("hands_free_profile_applied"):      # once: type without asking, browse in JARVIS Chrome
            self._cfg()["ai"]["confirm_typing"] = False
            self._cfg().setdefault("automation", {})["open_sites_in_my_chrome"] = False
            general["hands_free_profile_applied"] = True
            config_mod.save(self._cfg())
        threading.Thread(target=self._gate().preload, daemon=True).start()
        if self._cfg().get("gestures", {}).get("enabled") and gcam.libraries_ok() and gengine.model_ready():
            self.start_camera()                                       # it was on last time you used JARVIS
        if general.get("phone_remote", True):
            self.start_phone()
        self.st.say("SYS", "New here? Type /help to see what I can do, or click the Help button at the top.", hud.GREEN)
        self.start_hotkeys()
        self.start_capsule()
        threading.Thread(target=self.watch_levels, daemon=True).start()
        threading.Thread(target=lambda: stt.preload(self._cfg()), daemon=True).start()
        started = time.monotonic()
        lifecycle.reset()
        try:
            while not self.stop_event.is_set():
                self.frame()
                if lifecycle.exit_due():                      # "close yourself"
                    if self.proc is not None and self.proc.poll() is None:
                        self.proc.terminate()
                    break
                resting = self.st.state == "idle" and not self.ctl.busy and not self.ctl.recording
                if self.proc is not None and self.proc.poll() is not None and time.monotonic() - started > 5:
                    break                                   # the window was closed
                self.stop_event.wait(0.1 if resting else FRAME_SECONDS)       # no need to spin at 30 Hz while idle
        finally:
            if self.gesture_engine is not None:
                self.gesture_engine.stop()
            for part in (self.capsule, self.interrupter):
                if part is not None:
                    part.stop()
            try:
                import keyboard
                keyboard.unhook_all()
            except Exception:
                pass
            if self.phone is not None:
                self.phone.stop()
            if self.server is not None:
                self.server.shutdown()
