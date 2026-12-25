"""The JARVIS window: crisp high-DPI UI, up to 120fps smooth motion, instant centered startup,
and compact top-right globe box exclusively during voice mode."""
import collections
import ctypes
import json
import math
import os
import shutil
import time
import tkinter as tk

from automation import target
from core import secrets

from ui import orbmath, theme, widgets
from core import lifecycle
from ui.theme import lerp_color

MODELS = {
    "openai/gpt-oss-20b": "Faster  (gpt-oss-20b)",
    "openai/gpt-oss-120b": "Smarter  (gpt-oss-120b)",
}

# Smooth pacing: up to 120 FPS (8ms) when animating/active, 60 FPS (16ms) in steady idle
ACTIVE_TICK_MS = 8
IDLE_TICK_MS = 16

CHIPS = (
    "What windows are open?",
    "Open Notepad and type a note",
    "Play lofi music on YouTube",
)
STATUS_TEXT = {
    "idle": "Ready",
    "listening": "Listening...",
    "thinking": "Working...",
    "speaking": "Speaking...",
    "error": "Limit / Error",
}

HERO_BIG, HERO_SMALL = 310, 290
FULL_W, FULL_H = 1140, 760
BOX_W, BOX_H = 204, 212
BOX_MARGIN_X, BOX_MARGIN_Y = 20, 44
PLACEHOLDER = "Ask JARVIS anything (stays in full view for text)..."
SILENCE_STOP_SEC = 1.5
SILENCE_LEVEL_THRESHOLD = 0.015
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "jarvis_ui_state.json")


def _enable_windows_dpi_awareness() -> None:
    """Prevent Windows display scaling blurriness on startup."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware v2
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_enable_windows_dpi_awareness()


def load_ui_state() -> dict:
    try:
        path = os.path.abspath(STATE_FILE)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
                if isinstance(data, dict):
                    return data
    except Exception:
        pass
    return {}


def save_ui_state(data: dict) -> None:
    try:
        path = os.path.abspath(STATE_FILE)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError:
        pass


class ConfirmDialog(tk.Toplevel):
    """Permission question. Declining is the default: Escape, closing the window or Enter all say no."""

    def __init__(self, parent, question: str):
        super().__init__(parent, bg=theme.SURFACE)
        self.result = False
        self.title("JARVIS Permission")
        self.transient(parent)
        self.resizable(False, False)
        body = tk.Frame(self, bg=theme.SURFACE, padx=26, pady=22)
        body.pack(fill="both", expand=True)
        head = tk.Frame(body, bg=theme.SURFACE)
        head.pack(fill="x")
        badge = tk.Canvas(head, width=34, height=34, bg=theme.SURFACE, highlightthickness=0)
        badge.create_oval(
            2, 2, 32, 32,
            fill=lerp_color(theme.SURFACE, theme.AMBER, 0.22),
            outline=theme.AMBER,
            width=2,
        )
        badge.create_text(17, 17, text="!", fill=theme.AMBER, font=(theme.UI_FONT, 14, "bold"))
        badge.pack(side="left")
        tk.Label(
            head, text="  JARVIS needs your permission",
            bg=theme.SURFACE, fg=theme.TEXT, font=(theme.UI_FONT, 13, "bold"),
        ).pack(side="left")
        tk.Label(
            body, text="Requested action:",
            bg=theme.SURFACE, fg=theme.MUTED, anchor="w", font=(theme.UI_FONT, 10),
        ).pack(fill="x", pady=(16, 6))
        shown = question[len("Allow: "):].rstrip("?") if question.startswith("Allow: ") else question
        tk.Label(
            body, text=shown, bg=theme.BG, fg=theme.TEXT, justify="left",
            wraplength=420, anchor="w", font=(theme.MONO_FONT, 10), padx=12, pady=10,
        ).pack(fill="x")
        tk.Label(
            body, text="Nothing executes until you approve.",
            bg=theme.SURFACE, fg=theme.MUTED, anchor="w", font=(theme.UI_FONT, 9),
        ).pack(fill="x", pady=(8, 16))
        row = tk.Frame(body, bg=theme.SURFACE)
        row.pack(fill="x")
        widgets.RoundButton(
            row, size=38, kind="pill", width=130, text="Allow",
            base=theme.ACCENT, bg=theme.SURFACE, command=lambda: self._done(True),
        ).pack(side="right")
        widgets.RoundButton(
            row, size=38, kind="pill", width=130, text="Decline",
            base=theme.BORDER, fg=theme.TEXT, bg=theme.SURFACE,
            command=lambda: self._done(False),
        ).pack(side="right", padx=(0, 10))
        self.bind("<Escape>", lambda _e: self._done(False))
        self.bind("<Return>", lambda _e: self._done(False))
        self.protocol("WM_DELETE_WINDOW", lambda: self._done(False))
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_force()

    def _done(self, answer: bool) -> None:
        self.result = answer
        self.destroy()


class SettingsDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root, bg=theme.SURFACE)
        self.app = app
        self.title("JARVIS Settings")
        self.transient(app.root)
        self.resizable(False, False)
        body = tk.Frame(self, bg=theme.SURFACE, padx=26, pady=22)
        body.pack(fill="both", expand=True)
        tk.Label(
            body, text="Settings", bg=theme.SURFACE, fg=theme.TEXT,
            font=(theme.UI_FONT, 14, "bold"),
        ).pack(anchor="w")

        def switch(label, hint, value, command):
            row = tk.Frame(body, bg=theme.SURFACE)
            row.pack(fill="x", pady=(10, 0))
            text = tk.Frame(row, bg=theme.SURFACE)
            text.pack(side="left", fill="x", expand=True)
            tk.Label(
                text, text=label, bg=theme.SURFACE, fg=theme.TEXT,
                anchor="w", font=(theme.UI_FONT, 10, "bold"),
            ).pack(fill="x")
            tk.Label(
                text, text=hint, bg=theme.SURFACE, fg=theme.MUTED,
                anchor="w", font=(theme.UI_FONT, 9),
            ).pack(fill="x")
            widgets.Toggle(row, value, command).pack(side="right", padx=(16, 0))

        switch(
            "Speak answers",
            "Read JARVIS's replies aloud automatically",
            app.ctl.speak,
            app.set_speak,
        )
        switch(
            "Voice-mode top-right dock",
            "Dock to compact globe box only when using voice / wake word",
            app.voice_dock,
            app.set_voice_dock,
        )
        switch(
            "Always on top",
            "Keep JARVIS pinned above other windows",
            app.pinned,
            app.set_pinned,
        )
        switch(
            "Ask before typing",
            "Confirm every typing action (risky actions always ask)",
            bool(app.cfg.get("ai", {}).get("confirm_typing")),
            app.set_confirm_typing,
        )

        tk.Label(
            body, text="Groq API Keys & Rate-Limit Status",
            bg=theme.SURFACE, fg=theme.TEXT, anchor="w",
            font=(theme.UI_FONT, 10, "bold"),
        ).pack(fill="x", pady=(12, 4))

        add_row = tk.Frame(body, bg=theme.SURFACE)
        add_row.pack(fill="x", pady=(0, 6))
        self.key_label_entry = tk.Entry(
            add_row, bg=theme.BG, fg=theme.TEXT, insertbackground=theme.ACCENT,
            bd=1, relief="solid", width=10, font=(theme.MONO_FONT, 9),
        )
        self.key_label_entry.pack(side="left", padx=(0, 6), ipady=4)
        self.key_label_entry.insert(0, f"Key {len(app.api_keys) + 1}")

        self.key_secret_entry = tk.Entry(
            add_row, bg=theme.BG, fg=theme.TEXT, insertbackground=theme.ACCENT,
            bd=1, relief="solid", show="*", width=24, font=(theme.MONO_FONT, 9),
        )
        self.key_secret_entry.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=4)
        self.key_secret_entry.bind("<Return>", lambda _e: self._save_new_key())

        widgets.RoundButton(
            add_row, size=30, kind="pill", width=74, text="Save Key",
            base=theme.ACCENT, bg=theme.SURFACE, command=self._save_new_key, font_size=8,
        ).pack(side="right")

        self.key_list_frame = tk.Frame(body, bg=theme.SURFACE)
        self.key_list_frame.pack(fill="x", pady=(2, 4))
        self._rebuild_key_buttons()

        tk.Label(
            body, text="AI Model", bg=theme.SURFACE, fg=theme.TEXT,
            anchor="w", font=(theme.UI_FONT, 10, "bold"),
        ).pack(fill="x", pady=(10, 4))
        self.pills = {}
        current_model = app.cfg.get("ai", {}).get("model", "openai/gpt-oss-20b")
        choices = dict.fromkeys([current_model] + list(MODELS))
        for name in choices:
            pill = widgets.RoundButton(
                body, size=32, kind="pill", width=300,
                text=MODELS.get(name, name), bg=theme.SURFACE,
                command=lambda n=name: self._pick(app, n),
            )
            pill.pack(anchor="w", pady=2)
            self.pills[name] = pill
        self._paint(current_model)

        actions = tk.Frame(body, bg=theme.SURFACE)
        actions.pack(fill="x", pady=(12, 0))
        widgets.RoundButton(
            actions, size=34, kind="pill", width=155, text="Unlock Browser",
            base=theme.SURFACE2, fg=theme.AMBER, bg=theme.SURFACE,
            command=app.unlock_browser_profile,
        ).pack(side="left")
        widgets.RoundButton(
            actions, size=34, kind="pill", width=110, text="Close",
            base=theme.BORDER, fg=theme.TEXT, bg=theme.SURFACE, command=self.destroy,
        ).pack(side="right")

        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        r = app.root
        self.geometry(
            f"+{max(0, r.winfo_rootx() + (r.winfo_width() - self.winfo_reqwidth()) // 2)}"
            f"+{max(0, r.winfo_rooty() + 40)}"
        )

    def _status_badge(self, key_secret: str) -> tuple[str, str]:
        info = self.app.get_key_info(key_secret)
        st = info.get("status", "ready")
        detail = info.get("detail", "")
        if st == "limited":
            return f"LIMIT HIT ({detail})", theme.RED
        if st == "invalid":
            return "INVALID KEY", theme.RED
        if st == "error":
            return f"ERR ({detail})", theme.AMBER
        return "READY (NO LIMIT)", theme.GREEN

    def _rebuild_key_buttons(self) -> None:
        for child in self.key_list_frame.winfo_children():
            child.destroy()
        keys = self.app.api_keys
        active_id = self.app.active_key_id
        if not keys:
            tk.Label(
                self.key_list_frame, text="No saved keys yet. Paste a gsk_... key above.",
                bg=theme.SURFACE, fg=theme.MUTED, font=(theme.MONO_FONT, 8), anchor="w",
            ).pack(fill="x")
            return
        for item in keys:
            kid = item["id"]
            label = item.get("label") or kid
            secret = item.get("key", "")
            masked = f"...{secret[-4:]}" if len(secret) >= 4 else "****"
            is_active = kid == active_id
            status_text, status_color = self._status_badge(secret)
            row = tk.Frame(self.key_list_frame, bg=theme.SURFACE)
            row.pack(fill="x", pady=2)
            btn = widgets.RoundButton(
                row, size=30, kind="pill", width=205,
                text=f"{'ACTIVE · ' if is_active else ''}{label} ({masked})",
                base=theme.ACCENT if is_active else theme.BORDER,
                fg=theme.ON_ACCENT if is_active else theme.TEXT,
                bg=theme.SURFACE,
                command=lambda k=kid: self._switch_key(k),
                font_size=8,
            )
            btn.pack(side="left")
            tk.Label(
                row, text=status_text, bg=theme.SURFACE, fg=status_color,
                font=(theme.MONO_FONT, 7, "bold"), anchor="w",
            ).pack(side="left", padx=(6, 4))
            widgets.RoundButton(
                row, size=30, kind="pill", width=58, text="Remove",
                base=theme.SURFACE2, fg=theme.RED, bg=theme.SURFACE,
                command=lambda k=kid: self._remove_key(k), font_size=8,
            ).pack(side="right")

    def _save_new_key(self) -> None:
        secret = self.key_secret_entry.get().strip()
        if not secret:
            return
        label = self.key_label_entry.get().strip() or f"Key {len(self.app.api_keys) + 1}"
        self.app.add_and_use_api_key(label, secret)
        self.key_secret_entry.delete(0, "end")
        self.key_label_entry.delete(0, "end")
        self.key_label_entry.insert(0, f"Key {len(self.app.api_keys) + 1}")
        self._rebuild_key_buttons()

    def _switch_key(self, kid: str) -> None:
        self.app.select_api_key(kid)
        self._rebuild_key_buttons()

    def _remove_key(self, kid: str) -> None:
        self.app.remove_api_key(kid)
        self._rebuild_key_buttons()

    def _paint(self, chosen: str) -> None:
        for name, pill in self.pills.items():
            on = name == chosen
            pill.configure_button(
                base=theme.ACCENT if on else theme.BORDER,
                fg=theme.ON_ACCENT if on else theme.TEXT,
                hover_color=lerp_color(theme.ACCENT if on else theme.BORDER, "#ffffff", 0.2),
            )

    def _pick(self, app, name: str) -> None:
        app.set_model(name)
        self._paint(name)


def load_api_keys(state: dict) -> list[dict]:
    """Key values live in Windows Credential Manager; the state file holds only names."""
    items = []
    for item in state.get("groq_keys") or []:
        value = item.get("key") or secrets.get_key(f"groq-{item.get('id')}")
        if value:
            items.append(dict(item, key=value))
    return items


def public_keys(items: list[dict]) -> list[dict]:
    out = []
    for item in items:
        entry = {"id": item.get("id"), "label": item.get("label")}
        try:
            secrets.set_key(f"groq-{item.get('id')}", item["key"])
        except Exception:
            entry["key"] = item.get("key")     # never lose a key if secure storage fails
        out.append(entry)
    return out


class App:
    def __init__(self, root, controller, cfg: dict, save_cfg, client):
        self.root, self.ctl, self.cfg, self.save_cfg, self.client = root, controller, cfg, save_cfg, client
        self.t0 = time.monotonic()
        self.queue: collections.deque = collections.deque()
        self.typing: list | None = None
        self.streaming_reply: bool = False
        self.hero_h, self.flash_until, self.focus_glow, self.shown_status = float(HERO_BIG), 0.0, 0.0, ""
        self.started, self.focused, self.placeholder_on, self.level = False, False, True, 0.0

        self._ui_state = load_ui_state()
        self.pinned = bool(self._ui_state.get("always_on_top", False))
        # Dock to small top-right globe box ONLY during voice mode
        self.voice_dock = bool(self._ui_state.get("voice_dock", True))
        self.ctl.speak = bool(self._ui_state.get("speak_on_open", True))

        self.api_keys: list[dict] = load_api_keys(self._ui_state)
        self.active_key_id: str | None = self._ui_state.get("active_key_id")
        self._hydrate_initial_key()
        save_ui_state(dict(self._ui_state, groq_keys=public_keys(self.api_keys)))

        self.box_mode = False
        self._in_voice_session = False
        self._geom_animating = False
        self.settings, self.shown_state = None, "idle"
        self._last_clock_sec = -1
        self._last_telemetry = 0.0
        self._last_box_color = ""
        self._ui_cache: dict[str, tuple] = {}

        root.title("JARVIS")
        root.minsize(160, 160)
        root.configure(bg=theme.BG)
        self._dark_title_bar()

        # Compute aligned full-window bounds immediately so the window opens cleanly in place
        init_x, init_y, init_w, init_h = self._target_geometry(as_box=False)
        self._cur_geom = [float(init_x), float(init_y), float(init_w), float(init_h)]
        root.geometry(f"{init_w}x{init_h}+{init_x}+{init_y}")

        if self.pinned:
            self._apply_topmost(True)

        # Header bar
        self.header = tk.Frame(root, bg=theme.BG)
        self.header.pack(fill="x", padx=24, pady=(16, 2))
        tk.Label(
            self.header, text="JARVIS", bg=theme.BG, fg=theme.TEXT,
            font=(theme.UI_FONT, 16, "bold"),
        ).pack(side="left")
        tk.Label(
            self.header, text="  /  PERSONAL INTELLIGENCE SYSTEM", bg=theme.BG, fg=theme.MUTED,
            font=(theme.MONO_FONT, 8),
        ).pack(side="left", pady=(5, 0))

        self.clock = tk.Label(self.header, text="", bg=theme.BG, fg=theme.MUTED, font=(theme.MONO_FONT, 9))
        self.clock.pack(side="right", padx=(12, 12), pady=(5, 0))
        widgets.RoundButton(
            self.header, size=34, icon="gear", base=theme.SURFACE2, fg=theme.MUTED,
            command=self.open_settings,
        ).pack(side="right")
        self.box_btn = widgets.RoundButton(
            self.header, size=34, kind="pill", width=92,
            text="VOICE BOX", base=theme.SURFACE2, fg=theme.TEXT,
            command=self.toggle_box_mode, font_size=8,
        )
        self.box_btn.pack(side="right", padx=(0, 8))
        self.pin_btn = widgets.RoundButton(
            self.header, size=34, kind="pill", width=78,
            text="PINNED" if self.pinned else "PIN",
            base=theme.ACCENT if self.pinned else theme.SURFACE2,
            fg=theme.ON_ACCENT if self.pinned else theme.MUTED,
            command=self.toggle_pin, font_size=8,
        )
        self.pin_btn.pack(side="right", padx=(0, 8))
        self.pill = tk.Canvas(self.header, width=172, height=30, bg=theme.BG, highlightthickness=0)
        self.pill.pack(side="right", padx=(0, 10))

        # Dashboard row (left telemetry, center orb, right voice & quota)
        self.dashboard = tk.Frame(root, bg=theme.BG, height=336)
        self.dashboard.pack(fill="x", padx=24, pady=(8, 4))
        self.dashboard.pack_propagate(False)

        def info_panel(parent, title):
            panel = tk.Frame(
                parent, bg=theme.SURFACE, highlightthickness=1,
                highlightbackground=theme.BORDER, padx=14, pady=12, width=204,
            )
            panel.pack_propagate(False)
            tk.Label(
                panel, text=title, bg=theme.SURFACE, fg=theme.MUTED,
                font=(theme.MONO_FONT, 8, "bold"),
            ).pack(anchor="w")
            tk.Frame(panel, bg=theme.BORDER, height=1).pack(fill="x", pady=(9, 10))
            return panel

        self.left_panel = info_panel(self.dashboard, "SYSTEM / TELEMETRY")
        self.left_panel.pack(side="left", fill="y")
        self.system_values = {}
        for key, label in (("platform", "PLATFORM"), ("cpu", "PROCESSOR"), ("memory", "MEMORY"), ("python", "RUNTIME")):
            tk.Label(
                self.left_panel, text=label, bg=theme.SURFACE, fg=theme.MUTED,
                font=(theme.MONO_FONT, 7),
            ).pack(anchor="w", pady=(6, 1))
            value = tk.Label(
                self.left_panel, text="Collecting…", bg=theme.SURFACE, fg=theme.TEXT,
                font=(theme.MONO_FONT, 9), anchor="w", wraplength=172, justify="left",
            )
            value.pack(anchor="w", fill="x")
            self.system_values[key] = value
        tk.Label(
            self.left_panel, text="LIVE SESSION", bg=theme.SURFACE, fg=theme.MUTED,
            font=(theme.MONO_FONT, 7),
        ).pack(anchor="w", pady=(14, 2))
        self.session_value = tk.Label(
            self.left_panel, text="00:00:00", bg=theme.SURFACE, fg=theme.ACCENT,
            font=(theme.MONO_FONT, 13, "bold"),
        )
        self.session_value.pack(anchor="w")

        centre = tk.Frame(self.dashboard, bg=theme.BG)
        centre.pack(side="left", fill="both", expand=True, padx=14)
        self.orb = widgets.Orb(centre, height=310)
        self.orb.pack(fill="both", expand=True)

        self.right_panel = info_panel(self.dashboard, "VOICE / QUOTA")
        self.right_panel.pack(side="right", fill="y")
        self.operation_values = {}
        for key, label in (("state", "ASSISTANT STATE"), ("input", "AUDIO INPUT"), ("output", "AUDIO OUTPUT"), ("task", "ACTIVE TASK")):
            tk.Label(
                self.right_panel, text=label, bg=theme.SURFACE, fg=theme.MUTED,
                font=(theme.MONO_FONT, 7),
            ).pack(anchor="w", pady=(6, 1))
            value = tk.Label(
                self.right_panel, text="STANDBY", bg=theme.SURFACE, fg=theme.TEXT,
                font=(theme.MONO_FONT, 9), anchor="w", wraplength=172, justify="left",
            )
            value.pack(anchor="w", fill="x")
            self.operation_values[key] = value
        tk.Label(
            self.right_panel, text="API KEY LIMIT STATUS", bg=theme.SURFACE, fg=theme.MUTED,
            font=(theme.MONO_FONT, 7),
        ).pack(anchor="w", pady=(14, 2))
        self.key_quota_value = tk.Label(
            self.right_panel, text="READY (NO LIMIT)", bg=theme.SURFACE, fg=theme.GREEN,
            font=(theme.MONO_FONT, 8, "bold"), wraplength=172, justify="left", anchor="w",
        )
        self.key_quota_value.pack(anchor="w", fill="x")

        # Bottom input bar
        self.bar = tk.Frame(root, bg=theme.BG)
        self.bar.pack(side="bottom", fill="x", padx=24, pady=(8, 20))
        self.mic = widgets.RoundButton(
            self.bar, size=52, icon="mic", base=theme.SURFACE2, fg=theme.TEXT,
            command=self.ctl.voice_toggle,
        )
        self.mic.pack(side="left")
        self.box = tk.Frame(
            self.bar, bg=theme.SURFACE, highlightthickness=1, highlightbackground=theme.BORDER,
        )
        self.box.pack(side="left", fill="x", expand=True, padx=12)
        self.entry = tk.Entry(
            self.box, bg=theme.SURFACE, fg=theme.MUTED, insertbackground=theme.ACCENT,
            bd=0, highlightthickness=0, font=(theme.UI_FONT, 12),
        )
        self.entry.pack(fill="x", padx=14, ipady=11)
        self.entry.insert(0, PLACEHOLDER)
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)
        self.entry.bind("<Return>", lambda _e: self.send())
        slot = tk.Frame(self.bar, bg=theme.BG, width=52, height=52)
        slot.pack(side="left")
        slot.pack_propagate(False)
        self.send_btn = widgets.RoundButton(slot, size=52, icon="send", base=theme.ACCENT, command=self.send)
        self.stop_btn = widgets.RoundButton(slot, size=52, icon="stop", base=theme.RED, fg="#ffffff", command=self.ctl.stop)
        self.send_btn.pack()

        # Conversation stage
        self.stage = tk.Frame(root, bg=theme.BG)
        self.stage.pack(fill="both", expand=True, padx=24)
        self.chat = tk.Text(
            self.stage, bg=theme.BG, fg=theme.TEXT, bd=0, highlightthickness=0,
            wrap="word", cursor="arrow", padx=4, pady=8, height=1, state="disabled",
            font=(theme.UI_FONT, 11), spacing2=3, takefocus=0,
        )
        self.chat.pack(fill="both", expand=True)
        for tag, opts in {
            "who_you": {"foreground": theme.MUTED, "font": (theme.UI_FONT, 9, "bold"), "spacing1": 14, "lmargin1": 6},
            "who_jarvis": {"foreground": theme.ACCENT, "font": (theme.UI_FONT, 9, "bold"), "spacing1": 14, "lmargin1": 6},
            "you": {
                "background": theme.ACCENT_DARK, "foreground": "#e4f6ff",
                "lmargin1": 8, "lmargin2": 8, "rmargin": 120, "spacing1": 5, "spacing3": 6,
            },
            "jarvis": {
                "background": theme.SURFACE2, "foreground": theme.TEXT,
                "lmargin1": 8, "lmargin2": 8, "rmargin": 120, "spacing1": 5, "spacing3": 6,
            },
            "gap": {"font": (theme.UI_FONT, 4)},
            "step": {"foreground": theme.MUTED, "font": (theme.MONO_FONT, 9), "lmargin1": 22, "lmargin2": 36, "spacing1": 3},
            "ok": {"foreground": theme.GREEN, "font": (theme.MONO_FONT, 9), "lmargin1": 36, "lmargin2": 50},
            "failed": {"foreground": theme.RED, "font": (theme.MONO_FONT, 9), "lmargin1": 36, "lmargin2": 50},
            "note": {"foreground": theme.AMBER, "font": (theme.UI_FONT, 9, "italic"), "lmargin1": 22, "spacing1": 4},
            "error": {"foreground": theme.RED, "font": (theme.UI_FONT, 10), "lmargin1": 6, "spacing1": 6},
        }.items():
            self.chat.tag_configure(tag, **opts)

        self.welcome = tk.Frame(self.stage, bg=theme.BG)
        self.welcome.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(
            self.welcome, text="How can I help?", bg=theme.BG, fg=theme.TEXT,
            font=(theme.UI_FONT, 18, "bold"),
        ).pack()
        tk.Label(
            self.welcome, text="Type below for full view, or press the mic / say 'Hey Jarvis' for voice mode.",
            bg=theme.BG, fg=theme.MUTED, font=(theme.UI_FONT, 10),
        ).pack(pady=(2, 14))
        chips = tk.Frame(self.welcome, bg=theme.BG)
        chips.pack()
        for text in CHIPS:
            widgets.RoundButton(
                chips, size=32, kind="pill", width=len(text) * 7 + 30, text=text,
                base=theme.SURFACE2, fg=theme.TEXT, command=lambda t=text: self.submit(t), font_size=9,
            ).pack(side="left", padx=4)

        # Compact top-right globe box (used ONLY in voice mode or manual toggle)
        self.globe_box = tk.Frame(
            root, bg=theme.SURFACE, highlightthickness=1, highlightbackground=theme.BORDER,
        )
        self.box_limit_lbl = tk.Label(
            self.globe_box, text="KEY: READY", bg=theme.SURFACE, fg=theme.GREEN,
            font=(theme.MONO_FONT, 7, "bold"), anchor="w",
        )
        self.box_limit_lbl.pack(fill="x", padx=8, pady=(5, 0))
        self.box_globe = widgets.Orb(self.globe_box, height=140)
        self.box_globe.pack(fill="both", expand=True, padx=8, pady=(2, 2))
        box_controls = tk.Frame(self.globe_box, bg=theme.SURFACE)
        box_controls.pack(fill="x", padx=8, pady=(0, 7))
        self.box_mic = widgets.RoundButton(
            box_controls, size=26, icon="mic", base=theme.SURFACE2, fg=theme.TEXT,
            command=self.ctl.voice_toggle,
        )
        self.box_mic.pack(side="left")
        self.box_stop = widgets.RoundButton(
            box_controls, size=26, icon="stop", base=theme.RED, fg="#ffffff",
            command=self.ctl.stop,
        )
        self.box_stop.pack(side="left", padx=(4, 0))
        widgets.RoundButton(
            box_controls, size=26, kind="pill", width=68, text="FULL UI",
            base=theme.SURFACE2, fg=theme.TEXT, command=self.exit_voice_box_mode, font_size=7,
        ).pack(side="right")

        self._sync_key_quota_label()
        self._refresh_telemetry()

        root.protocol("WM_DELETE_WINDOW", self.close)
        # Immediate first paint so startup feels fast
        root.update_idletasks()
        self.root.after(ACTIVE_TICK_MS, self.tick)

    # ----- API key management & limit visibility -----
    def _persist_ui_state(self) -> None:
        self._ui_state.update({
            "groq_keys": public_keys(self.api_keys),
            "active_key_id": self.active_key_id,
            "always_on_top": self.pinned,
            "voice_dock": self.voice_dock,
            "speak_on_open": bool(self.ctl.speak),
        })
        save_ui_state(self._ui_state)

    def get_key_info(self, key_secret: str | None = None) -> dict:
        if self.client is not None and hasattr(self.client, "get_key_status"):
            return self.client.get_key_status(key_secret)
        return {"status": "ready", "detail": "No limit hit", "updated_at": 0.0}

    def _active_key_label(self) -> str:
        if self.active_key_id:
            match = next((item for item in self.api_keys if item.get("id") == self.active_key_id), None)
            if match:
                return match.get("label") or self.active_key_id
        return "Key"

    def _sync_key_quota_label(self) -> None:
        info = self.get_key_info()
        st = info.get("status", "ready")
        detail = info.get("detail", "")
        lbl = self._active_key_label()
        if st == "limited":
            full_text = f"{lbl}: LIMIT HIT ({detail})"
            short_text = f"{lbl}: LIMIT HIT"
            color = theme.RED
        elif st == "invalid":
            full_text = f"{lbl}: INVALID KEY"
            short_text = f"{lbl}: INVALID"
            color = theme.RED
        elif st == "error":
            full_text = f"{lbl}: {detail}"
            short_text = f"{lbl}: ERR"
            color = theme.AMBER
        else:
            full_text = f"{lbl}: READY (NO LIMIT)"
            short_text = f"{lbl}: READY"
            color = theme.GREEN
        self._set_label_cached("key_quota", self.key_quota_value, full_text, color)
        self._set_label_cached("box_limit", self.box_limit_lbl, short_text, color)

    def _hydrate_initial_key(self) -> None:
        current = getattr(self.client, "_key", None)
        if not isinstance(current, str):
            current = None                      # e.g. a test double: never treat it as a real key
        if current and not any(item.get("key") == current for item in self.api_keys):
            kid = f"key_{len(self.api_keys) + 1}"
            self.api_keys.append({"id": kid, "label": "Default", "key": current})
            if not self.active_key_id:
                self.active_key_id = kid
        if self.active_key_id:
            match = next((item for item in self.api_keys if item.get("id") == self.active_key_id), None)
            if match:
                self._apply_key_to_runtime(match["key"])
        elif self.api_keys:
            self.active_key_id = self.api_keys[0]["id"]
            self._apply_key_to_runtime(self.api_keys[0]["key"])

    def _apply_key_to_runtime(self, key_value: str) -> None:
        if self.client is not None:
            self.client._key = key_value
        os.environ["GROQ_API_KEY"] = key_value
        try:
            from core import secrets
            if hasattr(secrets, "set_key"):
                secrets.set_key("groq", key_value)
        except Exception:
            pass

    def add_and_use_api_key(self, label: str, secret_key: str) -> None:
        existing = next((item for item in self.api_keys if item.get("key") == secret_key), None)
        if existing:
            existing["label"] = label
            kid = existing["id"]
        else:
            kid = f"key_{int(time.time() * 1000)}"
            self.api_keys.append({"id": kid, "label": label, "key": secret_key})
        self.active_key_id = kid
        self._apply_key_to_runtime(secret_key)
        self._persist_ui_state()
        self._sync_key_quota_label()
        self._begin()
        self.add("note", f"Saved & switched to API key '{label}'.")

    def select_api_key(self, kid: str) -> None:
        match = next((item for item in self.api_keys if item.get("id") == kid), None)
        if not match:
            return
        self.active_key_id = kid
        self._apply_key_to_runtime(match["key"])
        self._persist_ui_state()
        self._sync_key_quota_label()
        self._begin()
        self.add("note", f"Switched active API key to '{match.get('label') or kid}'.")

    def remove_api_key(self, kid: str) -> None:
        self.api_keys = [item for item in self.api_keys if item.get("id") != kid]
        if self.active_key_id == kid:
            if self.api_keys:
                self.active_key_id = self.api_keys[0]["id"]
                self._apply_key_to_runtime(self.api_keys[0]["key"])
            else:
                self.active_key_id = None
                if self.client is not None:
                    self.client._key = None
        self._persist_ui_state()
        self._sync_key_quota_label()
        self._begin()
        self.add("note", "Removed API key.")

    # ----- small helpers -----
    def _apply_topmost(self, enabled: bool) -> None:
        try:
            self.root.attributes("-topmost", bool(enabled))
        except tk.TclError:
            pass

    def _set_label_cached(self, key: str, widget: tk.Label, text: str, fg: str) -> None:
        state = (text, fg)
        if self._ui_cache.get(key) != state:
            self._ui_cache[key] = state
            widget.configure(text=text, fg=fg)

    def _dark_title_bar(self) -> None:
        if os.name != "nt":
            return
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass

    def _target_geometry(self, as_box: bool) -> tuple[int, int, int, int]:
        sw = max(320, self.root.winfo_screenwidth())
        sh = max(240, self.root.winfo_screenheight())
        if as_box:
            bw = min(BOX_W, sw - 24)
            bh = min(BOX_H, sh - 64)
            x = max(12, sw - bw - BOX_MARGIN_X)
            y = BOX_MARGIN_Y
            return x, y, bw, bh
        fw = min(FULL_W, max(780, sw - 48))
        fh = min(FULL_H, max(580, sh - 72))
        x = max(0, (sw - fw) // 2)
        y = max(16, (sh - fh) // 2 - 8)
        return x, y, fw, fh

    def _set_box_mode(self, enabled: bool) -> None:
        if enabled == self.box_mode:
            return
        self.box_mode = enabled
        self._geom_animating = True
        if enabled:
            self.header.pack_forget()
            self.dashboard.pack_forget()
            self.bar.pack_forget()
            self.stage.pack_forget()
            self.globe_box.pack(fill="both", expand=True)
            self._apply_topmost(True)
        else:
            self.globe_box.pack_forget()
            self.header.pack(fill="x", padx=24, pady=(16, 2))
            self.dashboard.pack(fill="x", padx=24, pady=(8, 4))
            self.bar.pack(side="bottom", fill="x", padx=24, pady=(8, 20))
            self.stage.pack(fill="both", expand=True, padx=24)
            self._apply_topmost(self.pinned)

    def toggle_box_mode(self) -> None:
        self._set_box_mode(not self.box_mode)

    def exit_voice_box_mode(self) -> None:
        self._in_voice_session = False
        self._set_box_mode(False)

    def set_voice_dock(self, on: bool) -> None:
        self.voice_dock = bool(on)
        if not self.voice_dock and self.box_mode and self._in_voice_session:
            self._in_voice_session = False
            self._set_box_mode(False)
        self._persist_ui_state()
        self._begin()
        self.add("note", "Voice-mode top-right dock " + ("enabled." if on else "disabled."))

    def toggle_pin(self) -> None:
        self.set_pinned(not self.pinned)

    def set_pinned(self, on: bool) -> None:
        self.pinned = bool(on)
        self._apply_topmost(self.pinned or self.box_mode)
        self.pin_btn.configure_button(
            base=theme.ACCENT if self.pinned else theme.SURFACE2,
            fg=theme.ON_ACCENT if self.pinned else theme.MUTED,
            text="PINNED" if self.pinned else "PIN",
        )
        self._persist_ui_state()

    def unlock_browser_profile(self) -> None:
        """Remove leftover Chromium singleton lock files if a browser window was closed manually."""
        candidates = [
            os.path.join(os.getcwd(), ".jarvis_profile"),
            os.path.join(os.getcwd(), "browser_profile"),
            os.path.join(os.path.expanduser("~"), ".jarvis", "browser"),
        ]
        cleaned = 0
        lock_names = ("SingletonLock", "SingletonCookie", "SingletonSocket", "DevToolsActivePort")
        for base_dir in candidates:
            if not os.path.isdir(base_dir):
                continue
            for root_dir, _dirs, files in os.walk(base_dir):
                for name in lock_names:
                    target = os.path.join(root_dir, name)
                    if os.path.lexists(target):
                        try:
                            if os.path.isdir(target) and not os.path.islink(target):
                                shutil.rmtree(target, ignore_errors=True)
                            else:
                                os.remove(target)
                            cleaned += 1
                        except OSError:
                            pass
        self._begin()
        self.add("note", f"Browser lock check complete ({cleaned} stale lock item(s) cleared).")

    def _focus_in(self, _e=None) -> None:
        self.focused = True
        if self.placeholder_on:
            self.entry.delete(0, "end")
            self.entry.configure(fg=theme.TEXT)
            self.placeholder_on = False

    def _focus_out(self, _e=None) -> None:
        self.focused = False
        if not self.entry.get():
            self.entry.insert(0, PLACEHOLDER)
            self.entry.configure(fg=theme.MUTED)
            self.placeholder_on = True

    def add(self, tag: str, text: str) -> None:
        self.chat.configure(state="normal")
        if tag in ("you", "jarvis"):
            self.chat.insert("end", text.rstrip("\n"), tag)
            self.chat.insert("end", "\n", "gap")
        else:
            self.chat.insert("end", text if text.endswith("\n") else text + "\n", tag)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _begin(self) -> None:
        if not self.started:
            self.started = True
            self.welcome.destroy()

    # ----- actions from the person -----
    def send(self) -> None:
        text = "" if self.placeholder_on else self.entry.get().strip()
        if text:
            self.submit(text, from_entry=True)

    def submit(self, text: str, from_entry: bool = False) -> None:
        # Text input stays in the full window; never docks to the small box
        self._in_voice_session = False
        if self.box_mode:
            self._set_box_mode(False)
        if self.ctl.submit(text):
            self._begin()
            self.add("who_you", "You")
            self.add("you", f" {text} ")
            if from_entry:
                self.entry.delete(0, "end")

    def open_settings(self) -> None:
        if self.settings is not None and self.settings.winfo_exists():
            self.settings.lift()
            return
        self.settings = SettingsDialog(self)

    def set_speak(self, on: bool) -> None:
        self.ctl.speak = bool(on)
        self._persist_ui_state()

    def set_confirm_typing(self, on: bool) -> None:
        self.cfg.setdefault("ai", {})["confirm_typing"] = bool(on)
        self._save("Ask-before-typing is " + ("on." if on else "off."))

    def set_model(self, name: str) -> None:
        self.client.model = name
        self.cfg.setdefault("ai", {})["model"] = name
        self._save(f"Model set to {name}.")

    def _save(self, message: str) -> None:
        try:
            self.save_cfg(self.cfg)
            self.add("note", message + " (saved)")
        except Exception:
            self.add("note", message)

    def close(self) -> None:
        self._persist_ui_state()
        self.ctl.stop()
        self.root.destroy()

    # ----- events from JARVIS -----
    def handle(self, kind: str, payload) -> None:
        if kind in ("reply", "reply_start", "reply_word", "error", "step", "heard"):
            self._begin()
        if kind in ("wake", "voice_mode"):
            self._in_voice_session = True
            if self.voice_dock:
                self._set_box_mode(True)
            self._apply_topmost(True)
            try:
                self.root.lift()
            except tk.TclError:
                pass
        elif kind == "step":
            self.add("step", f"\u25b8 {payload}")
        elif kind == "ok":
            self.add("ok", f"\u2713 {payload}")
        elif kind == "failed":
            self.add("failed", f"\u2717 {payload}")
        elif kind == "reply_start":
            self.add("who_jarvis", "JARVIS")
            self.chat.configure(state="normal")
            self.chat.insert("end", " ", "jarvis")
            self.chat.configure(state="disabled")
            self.streaming_reply = True
        elif kind == "reply_word":
            if not self.streaming_reply:
                self.add("who_jarvis", "JARVIS")
                self.streaming_reply = True
            self.chat.configure(state="normal")
            self.chat.insert("end", str(payload), "jarvis")
            self.chat.configure(state="disabled")
            self.chat.see("end")
        elif kind == "reply_end":
            if self.streaming_reply:
                self.chat.configure(state="normal")
                self.chat.insert("end", " \n", "jarvis")
                self.chat.insert("end", "\n", "gap")
                self.chat.configure(state="disabled")
                self.chat.see("end")
                self.streaming_reply = False
        elif kind == "reply":
            self.add("who_jarvis", "JARVIS")
            self.typing = [f" {payload} ", 0]
        elif kind == "error":
            self.flash_until = time.monotonic() + 1.4
            self._sync_key_quota_label()
            if self.settings is not None and self.settings.winfo_exists():
                self.settings._rebuild_key_buttons()
            self.add("error", f"\u2717 {payload}")
        elif kind == "heard":
            self.add("who_you", "You (voice)")
            self.add("you", f" {payload} ")
        elif kind == "busy":
            busy = bool(payload)
            if busy:
                self.send_btn.pack_forget()
                self.stop_btn.pack()
            else:
                self.stop_btn.pack_forget()
                self.send_btn.pack()
                self._sync_key_quota_label()
                if self.settings is not None and self.settings.winfo_exists():
                    self.settings._rebuild_key_buttons()
        elif kind == "dictate":
            self.root.after(300, self._resume_dictation)
        elif kind == "confirm":
            self._ask(payload)

    def _resume_dictation(self) -> None:
        if not getattr(self.ctl.agent, "dictating", False):
            return
        if self.ctl.busy:
            self.root.after(200, self._resume_dictation)
        elif not self.ctl.recording:
            self.ctl.voice_toggle()

    def _ask(self, request) -> None:
        self.add("note", f"? {request.question}")
        dialog = ConfirmDialog(self.root, request.question)
        self.root.wait_window(dialog)
        self.add("note", "   allowed" if dialog.result else "   declined")
        request.resolve(dialog.result)

    # ----- high-refresh animation loop (up to 120 FPS) -----
    def _advance_typing(self) -> None:
        text, pos = self.typing
        pos = min(len(text), pos + 32)
        self.chat.configure(state="normal")
        self.chat.insert("end", text[self.typing[1]:pos], "jarvis")
        self.chat.configure(state="disabled")
        self.chat.see("end")
        if pos >= len(text):
            self.chat.configure(state="normal")
            self.chat.insert("end", "\n", "gap")
            self.chat.configure(state="disabled")
            self.typing = None
        else:
            self.typing[1] = pos

    def _animate_window_bounds(self) -> None:
        if not self._geom_animating or self.root.state() == "iconic":
            return
        tx, ty, tw, th = self._target_geometry(self.box_mode)
        cx, cy, cw, ch = self._cur_geom
        rate = 0.42
        nx = cx + (tx - cx) * rate
        ny = cy + (ty - cy) * rate
        nw = cw + (tw - cw) * rate
        nh = ch + (th - ch) * rate

        if abs(tx - nx) < 1.5 and abs(ty - ny) < 1.5 and abs(tw - nw) < 1.5 and abs(th - nh) < 1.5:
            self._cur_geom = [float(tx), float(ty), float(tw), float(th)]
            self._geom_animating = False
            try:
                self.root.geometry(f"{tw}x{th}+{tx}+{ty}")
            except tk.TclError:
                pass
            return

        self._cur_geom = [nx, ny, nw, nh]
        try:
            self.root.geometry(f"{int(round(nw))}x{int(round(nh))}+{int(round(nx))}+{int(round(ny))}")
        except tk.TclError:
            pass

    def tick(self) -> None:
        if lifecycle.exit_due():
            self.close()
            return
        frame_start = time.monotonic()
        try:
            self._frame(frame_start)
        finally:
            try:
                if self.root.state() == "iconic":
                    delay = 200
                else:
                    active_motion = (
                        self.typing is not None
                        or self.streaming_reply
                        or self._geom_animating
                        or self.shown_state != "idle"
                    )
                    target_ms = ACTIVE_TICK_MS if active_motion else IDLE_TICK_MS
                    elapsed_ms = int((time.monotonic() - frame_start) * 1000)
                    delay = max(1, target_ms - elapsed_ms)
                self.root.after(delay, self.tick)
            except tk.TclError:
                pass

    def _frame(self, now: float) -> None:
        target.remember()
        self.ctl.check_silence_timeout(silence_sec=SILENCE_STOP_SEC, threshold=SILENCE_LEVEL_THRESHOLD)
        self.queue.extend(self.ctl.drain())
        while self.queue:
            self.handle(*self.queue.popleft())
        if self.typing is not None:
            self._advance_typing()

        self._animate_window_bounds()

        state = "error" if now < self.flash_until else self.ctl.visual_state()
        if self.voice_dock and state == "listening" and not self.box_mode:
            self._in_voice_session = True
            self._set_box_mode(True)

        self.shown_state = state
        target_level = self.ctl.visual_level() if state in ("listening", "speaking") else 0.0

        if target_level > self.level:
            self.level += (target_level - self.level) * 0.78
        else:
            self.level += (target_level - self.level) * 0.25

        elapsed = now - self.t0
        spectrum = self.ctl.visual_spectrum()
        if self.box_mode:
            self.box_globe.draw(state, elapsed, self.level, spectrum)
        else:
            self.orb.draw(state, elapsed, self.level, spectrum)

        sec_int = int(elapsed)
        if sec_int != self._last_clock_sec:
            self._last_clock_sec = sec_int
            if not self.box_mode:
                self.clock.configure(text=time.strftime("%a  %d %b %Y    %H:%M:%S"))
            self.session_value.configure(text=time.strftime("%H:%M:%S", time.gmtime(max(0, sec_int))))

        pct = int(round(self.level * 100))
        self._sync_key_quota_label()

        if not self.box_mode:
            self._set_label_cached("state", self.operation_values["state"], state.upper(), orbmath.STATE_COLORS[state])
            self._set_label_cached(
                "input",
                self.operation_values["input"],
                f"CAPTURING · {pct}%" if state == "listening" else "STANDBY",
                theme.GREEN if state == "listening" else theme.MUTED,
            )
            self._set_label_cached(
                "output",
                self.operation_values["output"],
                f"PLAYING · {pct}%" if state == "speaking" else "STANDBY",
                theme.ACCENT if state == "speaking" else theme.MUTED,
            )
            self._set_label_cached(
                "task",
                self.operation_values["task"],
                "PROCESSING REQUEST" if state == "thinking" else "NONE",
                theme.VIOLET if state == "thinking" else theme.TEXT,
            )

            if now - self._last_telemetry > 3.0:
                self._last_telemetry = now
                self._refresh_telemetry()

            want = HERO_BIG if (not self.started and state == "idle") else HERO_SMALL
            self.hero_h += (want - self.hero_h) * 0.16
            if abs(int(self.hero_h) - int(float(self.orb.cget("height")))) >= 1:
                self.orb.configure(height=int(self.hero_h))

            self._paint_status(state, now)

        listening = state == "listening"
        speaking = state == "speaking"
        if self.box_mode:
            self.box_mic.configure_button(
                base=theme.RED if listening else theme.SURFACE2,
                fg="#ffffff" if listening else theme.TEXT,
                hover_color=lerp_color(theme.RED if listening else theme.SURFACE2, "#ffffff", 0.2),
            )
            if listening:
                self.box_mic.set_level(self.level, theme.RED)
            elif speaking and self.level > 0.03:
                self.box_mic.set_level(self.level * 0.65, theme.ACCENT)
            elif self.box_mic.ring:
                self.box_mic.set_level(0.0, None)
        else:
            self.mic.configure_button(
                base=theme.RED if listening else theme.SURFACE2,
                fg="#ffffff" if listening else theme.TEXT,
                hover_color=lerp_color(theme.RED if listening else theme.SURFACE2, "#ffffff", 0.2),
            )
            if listening:
                self.mic.set_level(self.level, theme.RED)
            elif speaking and self.level > 0.03:
                self.mic.set_level(self.level * 0.65, theme.ACCENT)
            elif self.mic.ring:
                self.mic.set_level(0.0, None)

        self.focus_glow += ((1.0 if self.focused else 0.0) - self.focus_glow) * 0.25
        box_color = lerp_color(theme.BORDER, theme.ACCENT, self.focus_glow)
        if box_color != self._last_box_color:
            self._last_box_color = box_color
            self.box.configure(highlightbackground=box_color)

    def _refresh_telemetry(self) -> None:
        import platform
        self.system_values["platform"].configure(text=f"{platform.system()} {platform.release()}")
        self.system_values["python"].configure(text=platform.python_version())
        try:
            import psutil
            self.system_values["cpu"].configure(text=f"{psutil.cpu_percent(interval=None):.0f}% UTILISATION")
            self.system_values["memory"].configure(text=f"{psutil.virtual_memory().percent:.0f}% IN USE")
        except Exception:
            self.system_values["cpu"].configure(text="METRIC UNAVAILABLE")
            self.system_values["memory"].configure(text="METRIC UNAVAILABLE")

    def _paint_status(self, state: str, now: float) -> None:
        text = STATUS_TEXT[state]
        pulse = 0.5 + 0.5 * abs(math.sin(now * 3.2)) if state != "idle" else 1.0
        key = (text, round(pulse, 2))
        if key == self.shown_status:
            return
        self.shown_status = key
        color = orbmath.STATE_COLORS[state]
        self.pill.delete("all")
        widgets._round_rect(self.pill, 1, 1, 171, 29, 14, fill=theme.SURFACE, outline=theme.BORDER)
        self.pill.create_oval(14, 10, 24, 20, fill=lerp_color(theme.SURFACE, color, 0.4 + 0.6 * pulse), outline="")
        self.pill.create_text(34, 15, text=text, anchor="w", fill=theme.TEXT, font=(theme.UI_FONT, 9))