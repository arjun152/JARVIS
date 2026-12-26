"""Terminal dashboard: conversation, voice status, system levels and activity.

All drawing lives in ui/hud.py; this file wires it to the Controller, the hotkeys and the window.
"""
import os
import threading
import time

from rich.style import Style
from rich.text import Text
from textual.app import App
from textual.widgets import Input, Static

from automation import system_controls, target
from core import config as config_mod
from ai import switcher
from ai.llm import PROVIDERS, provider_model, set_provider_model, switch_client
from core import secrets
from core import lifecycle
from ui import dock, hud
from ui.capsule import Capsule, caption_for
from ui.pill import PillPolicy
from ui.terminal_camera import TerminalCamera
from voice import stt
from voice.interrupt import SpeechInterrupter

FRAME_SECONDS = 1 / 12
_styles: dict = {}


def _style(color):
    s = _styles.get(color)
    if s is None:
        s = _styles[color] = Style(color=color)
    return s


def grid_to_text(grid) -> Text:
    out = Text(no_wrap=True, overflow="crop", end="")
    rows = hud.to_runs(grid)
    for i, runs in enumerate(rows):
        for chunk, color in runs:
            out.append(chunk, style=_style(color))
        if i < len(rows) - 1:
            out.append("\n")
    return out


from ai import naming

class JarvisTerminal(App):
    TITLE = "JARVIS"
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: {hud.BG}; color: {hud.TXT}; }}
    #hud {{ width: 100%; height: 1fr; }}
    Input {{ height: 3; margin: 0 1; border: round #3a4553; background: {hud.BG}; color: #f0f6fc; }}
    Input:focus {{ border: round #6cb6ff; }}
    """
    BINDINGS = [("f2", "talk", "Talk"), ("escape", "halt", "Stop"), ("ctrl+q", "quit", "Quit"),
                ("f3", "dock", "Dock"), ("f4", "pin", "Pin"), ("f5", "reserve", "Reserve"),
                ("f6", "window", "Window"), ("f7", "camera", "Camera"), ("pageup", "scroll_up", "Scroll up"),
                ("pagedown", "scroll_down", "Scroll down")]

    def __init__(self, controller, wake_listener=None):
        super().__init__()
        self.ctl = controller
        self.wake = wake_listener
        self.st = hud.HudState()
        self.pending = None          # a yes/no question waiting for an answer
        self.hwnd = None
        cfg = self._cfg()
        layout = cfg.get("general", {}).get("terminal_layout", "full")
        self.layout_mode = layout if layout in ("full", "dock", "window") else "full"
        self.apply_glyphs(cfg.get("general", {}).get("glyphs", "auto"))
        self.pinned, self.reserve = True, True
        self.followup = True         # after a spoken exchange, keep listening (conversation mode)
        self.capsule = None          # the always-on-top pill (ui/capsule.py)
        self.pill = PillPolicy(lambda: self._cfg().get("capsule", {}))
        self.interrupter = None      # stops JARVIS when you talk over it (voice/interrupt.py)
        self.step_text, self.last_reply = "", ""
        self.was_active = False
        self.by_voice = False
        self._rctrl_down = self._rctrl_clean = False
        self._last_cfg_sync = 0.0
        self._last_draw = 0.0
        self.camera = TerminalCamera(self)

    # ----- setup -----
    def _cfg(self) -> dict:
        try:
            return self.ctl.voice.cfg
        except Exception:
            return {}

    @staticmethod
    def apply_glyphs(mode: str) -> None:
        """braille only where it is known to render (Windows Terminal); safe dots everywhere else."""
        if mode == "auto":
            mode = "braille" if os.environ.get("WT_SESSION") else "safe"
        hud.set_safe(mode != "braille")

    def compose(self):
        yield Static(id="hud")
        yield Input(placeholder="Type a command, or tap Right Ctrl and speak")

    def on_mount(self):
        self.query_one(Input).focus()
        secrets.use_slots(self.ctl.voice.cfg["ai"].get("key_slots"))
        active = self.ctl.voice.cfg["ai"].get("provider", "groq")
        if not secrets.get_active_key(active):
            self.st.say("ERR", f"No {active.title()} key stored. Type /key {active} and press Enter "
                               "(or /provider to switch).", hud.RED)
        if self.wake is not None and not self.wake.running:
            self.st.say("SYS", "Wake word is off (openwakeword missing). Run setup.bat once.", hud.ORANGE)
        self.st.say("SYS", f'Ready. Say "{naming.wake_phrase(self.ctl.voice.cfg)}", tap Right Ctrl, or type.', hud.TXT2)
        self.sync_config()
        dock.set_title("JARVIS")
        self.set_timer(0.6, self.attach_window)
        self.start_hotkeys()
        threading.Thread(target=self.preload_stt, daemon=True).start()
        self.set_interval(FRAME_SECONDS, self.frame)
        threading.Thread(target=self.watch_levels, daemon=True).start()
        self.start_capsule()
        if self._cfg().get("gestures", {}).get("enabled"):
            self.camera.start(view=False)                 # it was on last time; /camera view shows the video

    def action_camera(self):
        self.camera.show()

    # ----- the capsule -----
    def start_capsule(self):
        cfg = self._cfg()
        cap = cfg.get("capsule", {})
        if cap.get("enabled", True) and dock.available() and not Capsule.available():
            self.st.say("SYS", "The capsule needs Pillow. Run: .venv\\Scripts\\pip install pillow  (then restart).", hud.ORANGE)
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
            self.pill.dismiss()

    def capsule_hide(self):
        """Right-click on the pill."""
        if self.pill.mode() == "always":
            self.set_capsule(False)
        else:
            self.pill.dismiss()

    def capsule_click(self):
        """Clicking the capsule brings the terminal back."""
        dock.bring_back(self.hwnd)

    def voice_started(self, kind):
        """The person began a voice command ("wake" = Hey Jarvis, "manual" = Right Ctrl or the mic key)."""
        if self.pill.voice_start(kind, time.monotonic()) and self.capsule is not None:
            if self.hwnd and not dock.is_minimized(self.hwnd):
                dock.minimize(self.hwnd)           # typing never gets here, so typing never minimises

    def drive_capsule(self, state, level, spectrum):
        tail = (self.st.partial or self.last_reply or "")[-90:] if state == "speaking" else ""
        if self.capsule is not None:
            self.capsule.update(state, level, spectrum, caption_for(state, self.step_text, tail))
            self.capsule.set_visible(self.pill.should_show(state, bool(self.ctl.session_active), time.monotonic()))
            getattr(self.capsule, "show_text", lambda *a: None)(state, self.st.partial or "", self.last_reply or "")
        active = state != "idle"
        if active and not self.was_active:                       # a new request has just started
            self.step_text = ""
        self.was_active = active

    def watch_levels(self):
        """Read volume and brightness off the UI thread (some monitors answer slowly)."""
        while self.is_running:
            for name, read in (("volume", system_controls.get_volume), ("brightness", system_controls.get_brightness)):
                try:
                    setattr(self.st, name, read())
                except Exception:
                    setattr(self.st, name, None)
            time.sleep(3)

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

    def preload_stt(self):
        try:
            stt.preload(self.ctl.voice.cfg)
        except Exception:
            pass

    def on_unmount(self):
        self.camera.shutdown()
        for part in (self.capsule, self.interrupter):
            if part is not None:
                part.stop()
        if self.hwnd:
            dock.release(self.hwnd)
        try:
            import keyboard
            keyboard.unhook_all()
        except Exception:
            pass

    # ----- window placement -----
    def attach_window(self, tries: int = 0):
        if not dock.available():
            return
        self.hwnd = dock.find_window("JARVIS")
        if self.hwnd:
            self.apply_layout()
        elif tries < 8:
            self.set_timer(0.5, lambda: self.attach_window(tries + 1))

    def apply_layout(self):
        if not self.hwnd:
            return
        if self.layout_mode == "dock":
            dock.dock_right(self.hwnd, self.pinned, self.reserve)
        elif self.layout_mode == "full":
            dock.maximize(self.hwnd)
        else:
            dock.undock(self.hwnd, False)

    def action_dock(self):
        self.layout_mode = "full" if self.layout_mode == "dock" else "dock"
        self.apply_layout()
        self.st.say("SYS", "Docked to the right edge (compact HUD)." if self.layout_mode == "dock" else "Full-screen HUD.", hud.TXT2)

    def action_window(self):
        self.layout_mode = "window" if self.layout_mode != "window" else "full"
        self.apply_layout()

    def action_reserve(self):
        self.reserve = not self.reserve
        if self.hwnd and self.layout_mode == "dock":
            dock.dock_right(self.hwnd, self.pinned, self.reserve)
        self.st.say("SYS", "Other windows now stop at the dock." if self.reserve else "Dock now floats over other windows.", hud.TXT2)

    def action_pin(self):
        self.pinned = not self.pinned
        if self.hwnd:
            dock.set_on_top(self.hwnd, self.pinned)
        self.st.say("SYS", "Always on top." if self.pinned else "No longer on top.", hud.TXT2)

    def action_scroll_up(self):
        self.st.scroll += 4

    def action_scroll_down(self):
        self.st.scroll = max(0, self.st.scroll - 4)

    # ----- Right Ctrl, works even when another window has focus -----
    def start_hotkeys(self):
        try:
            import keyboard
        except ImportError:
            self.st.say("SYS", "Install the 'keyboard' package for the Right Ctrl hotkey (run setup.bat).", hud.ORANGE)
            return

        def on_key(event):
            if event.name == "right ctrl":
                if event.event_type == "down":
                    if not self._rctrl_down:
                        self._rctrl_down, self._rctrl_clean = True, True
                elif self._rctrl_down:
                    self._rctrl_down = False
                    if self._rctrl_clean:                    # a clean tap, not Ctrl+something
                        threading.Thread(target=self.ctl.user_toggle, daemon=True).start()
            elif event.event_type == "down":
                self._rctrl_clean = False

        keyboard.hook(on_key)

    def line(self, text, color=hud.TXT):
        self.st.say("SYS", text, color)

    # ----- the animation loop -----
    def frame(self):
        if lifecycle.exit_due():
            self.exit()
            return
        target.remember()
        self.ctl.check_silence_timeout(silence_sec=float(self.st.end_silence or 1.8))
        for kind, payload in self.ctl.drain():
            self.handle_event(kind, payload)
        state, level = self.ctl.visual_state(), self.ctl.visual_level()
        spectrum = self.ctl.visual_spectrum()
        self.camera.pump()
        self.st.tick(state, level, spectrum)
        self.drive_capsule(state, level, spectrum)
        now = time.monotonic()
        if now - self._last_cfg_sync > 1.0:
            self._last_cfg_sync = now
            self.sync_config()
        # redraw less when nothing moves, and least while the camera window needs the processor
        gap = 0.5 if self.camera.viewing else 0.2 if state == "idle" else 0.0
        if now - self._last_draw < gap:
            return
        self._last_draw = now
        view = self.query_one("#hud")
        w, h = view.size.width, view.size.height
        if w < 20 or h < 8:
            return
        view.update(grid_to_text(hud.compose(self.st, w, h, now)))

    def handle_event(self, kind, payload):
        self.st.apply_event(kind, payload)
        if kind in ("step", "note", "ok") and payload:
            self.step_text = str(payload)
        elif kind == "reply" and payload:
            self.last_reply = str(payload)
        if kind in ("wake", "voice_start"):
            self.voice_started("wake" if kind == "wake" else "manual")
        if kind == "heard":
            self.by_voice = True
        elif kind == "confirm":
            self.pending = payload
        elif kind == "dictate":
            self.set_timer(0.3, self.resume_dictation)
        elif kind in ("reply", "reply_end"):
            self.maybe_followup()
        elif kind == "relisten":
            self.set_timer(0.35, self.ctl.followup_listen)

    def maybe_followup(self):
        """Conversation mode: after each answer keep the mic open, so no wake word is needed."""
        if self.followup and (self.by_voice or self.ctl.session_active) and not getattr(self.ctl.agent, "dictating", False):
            self.set_timer(0.7, self.ctl.followup_listen)

    def resume_dictation(self):
        if not getattr(self.ctl.agent, "dictating", False):
            return
        if self.ctl.busy:
            self.set_timer(0.2, self.resume_dictation)
        elif not self.ctl.recording:
            self.ctl.voice_toggle()

    # ----- AI providers and keys -----
    @staticmethod
    def _mask(key):
        return "not set" if not key else ("*" * 4 + key[-4:] if len(key) > 8 else "set")

    def show_providers(self):
        cfg = self.ctl.voice.cfg
        active, active_slot = switcher.current()
        status = self.ctl.agent.client.get_key_status().get("status", "ready")
        rows = []
        from core import providers as _p
        for name in _p.known(cfg):
            have = secrets.slots_with_keys(name)
            rows.append(f"{name.title()}   model {provider_model(cfg, name)}")
            if not have:
                rows.append("    (no key stored)")
            for n in have:
                on = name == active and n == active_slot
                rows.append(f"  {'>' if on else ' '} slot {n}  {self._mask(secrets.get_key(secrets.key_name(name, n)))}"
                            + (f"   [{status}]" if on else ""))
        self.line("\n".join(rows) + "\n(> = in use. The other provider takes over automatically if it fails.)", hud.TXT)

    def switch_provider(self, arg):
        if not arg:
            provider, slot = switcher.current()
            self.line(f"Main AI: {switcher.label(provider, slot)} ({provider_model(self.ctl.voice.cfg, provider)}). "
                      f"Switch with /provider groq 2 or /provider gemini", hud.TXT2)
            return
        target = switcher.parse_target(arg)
        if target is None or target[1] == "new":
            self.line("Usage: /provider groq | gemini [SLOT]   e.g. /provider groq 2", hud.ORANGE)
            return
        ok, message = switcher.switch(*target)
        self.line(message, hud.GREEN if ok else hud.RED)

    def change_model(self, model):
        cfg = self.ctl.voice.cfg
        active = cfg["ai"].get("provider", "groq")
        if not model:
            self.line(f"{active.title()} model: {provider_model(cfg, active)}. Change it with /model NAME", hud.TXT2)
            return
        if " " in model or len(model) > 80:
            self.line("A model name is one word, e.g. /model gemini-3.8-flash", hud.ORANGE)
            return
        set_provider_model(cfg, active, model)
        config_mod.save(cfg)
        switch_client(self.ctl.agent.client, cfg)
        self.line(f"{active.title()} now uses {model}.", hud.GREEN)

    # ----- typed input and slash commands -----
    def _set_voice_option(self, key, value, message):
        cfg = self.ctl.voice.cfg
        old = cfg["voice"].get(key)
        cfg["voice"][key] = value
        problems = config_mod.validate(cfg)
        if problems:
            cfg["voice"][key] = old                   # reject: keep the working value
            self.line("; ".join(problems), hud.RED)
            return
        config_mod.save(cfg)
        self.sync_config()
        self.line(message, hud.GREEN)

    def on_input_submitted(self, event):
        text, box = event.value.strip(), event.input
        box.value = ""
        if box.password:                              # entering a key: never logged
            box.password = False
            if text:
                provider, slot = getattr(self, "key_target", None) or (self.ctl.voice.cfg["ai"].get("provider", "groq"), None)
                try:
                    slot = slot or secrets.active_slot(provider)
                    secrets.set_key(secrets.key_name(provider, slot), text)
                    self.ctl.agent.client._key = None
                    self.line(f"{switcher.label(provider, slot)} key stored in Windows Credential Manager.", hud.GREEN)
                    from ai.llm import switch_client
                    switch_client(self.ctl.agent.client, self.ctl.voice.cfg)   # join the rotation at once
                    if (provider, slot) != switcher.current():
                        self.line(f"Switch to it with /provider {provider} {slot}, or say \"switch to {provider} {slot}\".", hud.TXT2)
                except (ValueError, RuntimeError) as exc:
                    self.line(exc, hud.RED)
            self.key_target = None
        elif text == "/help":
            self.line("/keys   every provider, key slot and model\n/key groq 2   store a key in slot 2 (/key groq new = next free slot)\n"
                      "/delkey groq 2   remove one stored key\n/provider groq 2   switch the main AI and key (also: say \"switch to groq 2\")\n"
                      "/capsule on|off   the always-on-top voice pill\n/interrupt on|off   talk over JARVIS to stop it\n/signin   open Chrome on the JARVIS profile to sign in to Google\n/model [NAME]   show or change the main provider's model\n/stt offline|cloud|auto\n/idle SECONDS\n/pause SECONDS\n"
                      "/conversation\n/followup\n/glyphs safe|braille|auto\n/camera on|off|view|list (F7 shows the video)\n/mouse on|off   air mouse\n/gestures   list every hand sign\n/clear\n\n"
                      "Try: set volume to 40, increase brightness, mute")
        elif text.split(" ")[0].lower() in ("/camera", "/mouse", "/gestures"):
            self.camera.command(text)
        elif text == "/clear":
            self.st.lines.clear()
            self.st.scroll = 0
        elif text.startswith("/capsule"):
            arg = text[8:].strip().lower()
            if arg in ("on", "off"):
                self.set_capsule(arg == "on")
                self.line(f"Capsule {arg}.", hud.GREEN)
            else:
                self.line("Usage: /capsule on | off   (click the capsule to bring the terminal back, right-click to hide it)", hud.ORANGE)
        elif text.startswith("/interrupt"):
            arg = text[10:].strip().lower()
            if arg in ("on", "off") and self.interrupter is not None:
                self.interrupter.enabled = arg == "on"
                self.line(f"Talking over JARVIS to stop it is {arg}.", hud.GREEN)
            elif arg in ("on", "off"):
                self.line("The voice interrupt is not running (no microphone or capsule.voice_interrupt is false).", hud.ORANGE)
            else:
                self.line("Usage: /interrupt on | off", hud.ORANGE)
        elif text == "/signin":
            from browser import signin
            try:
                self.line(signin.open_for_signin(), hud.GREEN)
            except Exception as exc:
                self.line(exc, hud.RED)
        elif text == "/keys":
            self.show_providers()
        elif text == "/key" or text.startswith("/key "):
            arg = text[4:].strip()
            target = switcher.parse_target(arg) if arg else (self.ctl.voice.cfg["ai"].get("provider", "groq"), None)
            if target is None:
                self.line("Usage: /key groq | gemini [SLOT | new]   e.g. /key groq 2", hud.ORANGE)
            else:
                provider, slot = target
                if slot == "new":
                    slot = secrets.next_free_slot(provider)
                    if slot is None:
                        self.line(f"All {secrets.MAX_SLOTS} {provider.title()} slots are used. Remove one with /delkey.", hud.RED)
                        return
                self.key_target = (provider, slot)
                box.password = True
                where = f" (slot {slot})" if slot else ""
                self.line(f"Paste your {provider.title()} key{where} and press Enter (hidden, never logged).", hud.ORANGE)
        elif text.startswith("/delkey"):
            target = switcher.parse_target(text[7:])
            if target is None or target[1] == "new":
                self.line("Usage: /delkey groq 2   (a provider and a slot)", hud.ORANGE)
            else:
                provider, slot = target
                slot = slot or secrets.active_slot(provider)
                secrets.delete_key(secrets.key_name(provider, slot))
                self.ctl.agent.client._key = None
                self.line(f"{switcher.label(provider, slot)} key removed.", hud.GREEN)
        elif text == "/provider" or text.startswith("/provider "):
            self.switch_provider(text[9:].strip())
        elif text == "/model" or text.startswith("/model "):
            self.change_model(text[6:].strip())
        elif text.startswith("/stt"):
            choice = text[4:].strip().lower()
            if choice not in ("offline", "cloud", "auto"):
                self.line("Usage: /stt offline | cloud | auto   (offline needs install_offline_stt.bat)", hud.ORANGE)
            elif choice == "offline" and not stt.offline_available():
                self.line("faster-whisper is not installed. Run install_offline_stt.bat first.", hud.RED)
            else:
                self._set_voice_option("stt_engine", choice, f"Speech recognition: {choice}.")
                threading.Thread(target=self.preload_stt, daemon=True).start()
        elif text.startswith("/idle"):
            arg = text[5:].strip()
            try:
                self._set_voice_option("session_idle_timeout_seconds", float(arg),
                                       "Conversation never times out." if float(arg) == 0 else f"Stand by after {float(arg):g}s without speech.")
            except ValueError:
                self.line("Usage: /idle SECONDS   (0 = never go to standby on silence)", hud.ORANGE)
        elif text.startswith("/pause"):
            arg = text[6:].strip()
            try:
                self._set_voice_option("end_of_speech_silence_seconds", float(arg), f"A pause of {float(arg):g}s now ends a sentence.")
            except ValueError:
                self.line("Usage: /pause SECONDS   (0.5 - 6; how long a pause ends one sentence)", hud.ORANGE)
        elif text.startswith("/glyphs"):
            choice = text[7:].strip().lower()
            if choice not in ("auto", "braille", "safe"):
                self.line("Usage: /glyphs safe | braille | auto   (use safe if you see boxes or ? marks)", hud.ORANGE)
            else:
                self.ctl.voice.cfg["general"]["glyphs"] = choice
                config_mod.save(self.ctl.voice.cfg)
                self.apply_glyphs(choice)
                self.line(f"Dot style: {choice}.", hud.GREEN)
        elif text == "/conversation":
            self._set_voice_option("conversation_mode", not self.st.conversation,
                                   f"Conversation mode {'off' if self.st.conversation else 'on'}.")
        elif text == "/followup":
            self.followup = not self.followup
            self.line(f"Follow-up listening {'on' if self.followup else 'off'}.", hud.TXT2)
        elif self.pending:
            self.pending.resolve(text.lower() in ("y", "yes"))
            self.pending = None
        elif text:
            self.by_voice = False
            self.st.say("YOU", text, hud.WHITE)
            self.ctl.submit(text)

    def action_talk(self):
        self.ctl.user_toggle()

    def action_halt(self):
        self.ctl.stop()
        self.line("Stopped.", hud.ORANGE)
