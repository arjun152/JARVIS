"""Configuration management: JSON file with defaults, validation and atomic saves."""
import copy
import json
import logging
import os
from pathlib import Path
from typing import Any

from core import paths

log = logging.getLogger(__name__)

DEFAULTS: dict[str, Any] = {
    "general": {
        "assistant_name": "JARVIS",
        "theme": "dark",
        "language": "en",
        "phone_remote": True,           # serve the phone page on your Wi-Fi; "/phone off" turns it off
        "start_with_windows": False,
        "glyphs": "auto",               # "auto", "braille" (Windows Terminal) or "safe" (any console font)
        "performance": "auto",           # "auto" adapts to your PC, "low" is lightest, "high" is smoothest (60 fps)
        "shortcut_created": False,       # the Desktop/Start-menu icon is made once, on first launch
        "speed_profile_applied": False,  # one-time switch to the faster listening pause
        "terminal_layout": "full",      # "full" (maximised HUD), "dock" (right-edge strip) or "window"
    },
    "voice": {
        "input_mode": "push_to_talk",   # "push_to_talk" or "wake_word"
        "push_to_talk_hotkey": "ctrl+space",
        "wake_phrase": "hey jarvis",
        "wake_word_enabled": False,     # off by default: saves CPU on low-end PCs
        "stt_engine": "cloud",           # "cloud" (Groq Whisper), "offline" (faster-whisper) or "auto"
        "stt_model": "whisper-large-v3-turbo",
        "speech_language": "",            # "" = detect English/Hindi/Malayalam; or force "ml", "hi", "en"
        "multilingual": True,            # understand English, Hindi and Malayalam (cloud speech only)
        "speech_model": "tiny.en",      # offline engine model: tiny.en (fast) or base.en (more accurate)
        "input_device": "",             # "" = Windows default; or a device number / name part
        "sample_rate": 16000,
        "tts_rate": 0,                  # -10 (slow) to 10 (fast)
        "tts_voice": "en-US-AndrewMultilingualNeural",   # a natural, warm neural voice (change it in the VOICE panel)
        "speak_responses": True,
        "conversation_mode": True,      # stay listening between questions; no wake word needed again
        "session_idle_timeout_seconds": 0,   # 0 = never go to standby on silence; say "stand by" or tap Right Ctrl
        "end_of_speech_silence_seconds": 0.6,  # pause that ends ONE sentence (it never ends the session)
        "max_command_seconds": 12,      # send the command even if background noise never goes quiet
        "sleep_phrases": ["stand by", "standby", "go to sleep", "stop listening", "that's all",
                          "that is all", "goodbye jarvis", "good night jarvis", "dismissed"],
    },
    "gestures": {                       # hand-gesture control through a camera (off until you switch it on)
        "enabled": False,
        "source": "0",                  # camera number (0 = the laptop's own) or a phone stream like http://192.168.1.5:8080/video
        "hold_seconds": 0.7,            # how long a sign must be held before it counts
        "volume_step": 5,               # percent per thumbs-up / thumbs-down
        "air_mouse": True,              # allow the call-me sign to turn the hand into a mouse
        "map": {},                      # change what a sign does, e.g. {"fist": "stop"}; "" switches one off
    },
    "speaker": {                        # voice lock: only YOUR voice is obeyed (set up in the VOICE panel)
        "enabled": False,
        "threshold": 0.45,              # how close a voice must be to yours (set automatically when you enrol)
        "min_seconds": 0.5,             # clips shorter than this cannot be judged and are let through
        "adapt": True,                  # slowly follow small changes in your voice and microphone
    },
    "capsule": {                        # the always-on-top pill with the voice animation
        "enabled": True,
        "show_on": "wake",              # when the pill appears: "wake" = only after "Hey Jarvis" (default),
                                        # "voice" = for any voice command (also Right Ctrl / mic button), "always" = always on screen
        "collapse_terminal": True,      # minimise the JARVIS window when you start a VOICE command (typing never does)
        "voice_interrupt": True,        # start talking over JARVIS and it stops and listens
        "interrupt_sensitivity": 1.0,   # 0.5 = needs louder speech, 2.0 = reacts to quieter speech
        "top_margin": 8,                # pixels from the top edge of the screen
        "idle_hold_seconds": 3.0,       # how long the big capsule stays after JARVIS finishes
    },
    "ai": {
        "provider": "groq",              # any name in custom_providers, or groq / gemini
        "custom_providers": {},          # services you add: /addprovider NAME ADDRESS MODEL             # "groq" or "gemini"
        "key_slots": {"groq": 1, "gemini": 1},   # which stored key is in use for each provider (/provider groq 2, or say \"switch to groq 2\")
        "model": "openai/gpt-oss-120b",
        "reasoning_effort": "low",      # "low" answers much faster than the default; "medium"/"high" think longer
        "fallback_models": ["openai/gpt-oss-20b"],   # tried in order if "model" is retired or removed
        "vision_model": "qwen/qwen3.8-27b",   # reads screenshots; Groq retires models, so this is configurable
        "vision_fallback_models": [],   # more vision models to try if vision_model is retired
        # Used automatically when Groq is down, rate-limited or has no working model. Any OpenAI-compatible
        # service works. "key" is the name used with run.bat --set-key (empty = no key needed, e.g. local).
        "backups": [
            {"name": "gemini", "enabled": True, "key": "gemini", "model": "gemini-3.8-flash", "timeout": 30,
             "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"},
            {"name": "local", "enabled": True, "key": "", "model": "qwen3:4b", "timeout": 120,
             "url": "http://localhost:11434/v1/chat/completions"},     # Ollama: install it, then: ollama pull qwen3:4b
        ],
        "backup_cooldown_seconds": 60,  # how long to skip a provider that just failed
        "max_plan_steps": 12,
        "verify_actions": True,          # after multi-step tasks, check the screen (sends one screenshot to the AI)
        "step_timeout_seconds": 30,
    },
    "automation": {
        "confirm_file_deletes": True,
        "confirm_sending_messages": True,
        "confirm_form_submits": True,
        "confirm_purchases": True,
        "launch_timeout_seconds": 10,
        "open_sites_in_my_chrome": True,   # "open YouTube" uses your open Chrome (new tab) instead of the separate JARVIS Chrome window
        "youtube_in_jarvis_chrome": True,  # YouTube opens where JARVIS can search and count videos
        "reuse_running": ["chrome", "msedge", "firefox", "brave", "opera", "vivaldi"],   # opening these focuses the open window instead of starting another; [] = always start a new one
        "typing_interval_ms": 10,
        "app_aliases": {},              # e.g. {"my editor": "C:\\\\Program Files\\\\Notepad++\\\\notepad++.exe"}
        "emergency_stop_hotkey": "ctrl+alt+shift+q",
        "screenshot_folder": "",        # empty = Pictures/JARVIS Screenshots
    },
    "privacy": {
        "save_conversation_history": True,
        "history_retention_days": 30,
        "log_retention_days": 14,
    },
}

_VALID_CHOICES = {
    ("general", "theme"): {"dark", "light"},
    ("general", "terminal_layout"): {"full", "dock", "window"},
    ("general", "glyphs"): {"auto", "braille", "safe"},
    ("voice", "input_mode"): {"push_to_talk", "wake_word"},
    ("ai", "reasoning_effort"): {"low", "medium", "high"},
    ("general", "performance"): {"auto", "low", "high"},
    ("voice", "stt_engine"): {"cloud", "offline", "auto"},
}


def _merge(base: dict, override: dict) -> dict:
    """Recursively overlay `override` on `base`, ignoring unknown keys."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key not in base:
            log.warning("Ignoring unknown config key: %s", key)
            continue
        if isinstance(base[key], dict) and isinstance(value, dict):
            # An empty default dict (like app_aliases) means "user-defined keys allowed".
            result[key] = _merge(base[key], value) if base[key] else dict(value)
        elif isinstance(value, type(base[key])) or (
                isinstance(value, (int, float)) and not isinstance(value, bool)
                and isinstance(base[key], (int, float)) and not isinstance(base[key], bool)):
            result[key] = value
        else:
            log.warning("Bad type for config key %s; using default", key)
    return result


def validate(config: dict) -> list[str]:
    """Return a list of human-readable problems (empty list = valid)."""
    problems = []
    for (section, key), allowed in _VALID_CHOICES.items():
        if config[section][key] not in allowed:
            problems.append(f"{section}.{key} must be one of {sorted(allowed)}")
    from core import providers as _providers
    if config["ai"].get("provider", "groq") not in _providers.known(config):
        problems.append(f"ai.provider '{config['ai']['provider']}' is not known; add it with /addprovider NAME ADDRESS MODEL")
    if not -10 <= config["voice"]["tts_rate"] <= 10:
        problems.append("voice.tts_rate must be between -10 and 10")
    if not 8000 <= config["voice"]["sample_rate"] <= 48000:
        problems.append("voice.sample_rate must be between 8000 and 48000")
    v = config["voice"]
    if not isinstance(v["session_idle_timeout_seconds"], (int, float)) or v["session_idle_timeout_seconds"] < 0:
        problems.append("voice.session_idle_timeout_seconds must be 0 (never) or more")
    if not isinstance(v["end_of_speech_silence_seconds"], (int, float)) or not 0.5 <= v["end_of_speech_silence_seconds"] <= 6:
        problems.append("voice.end_of_speech_silence_seconds must be between 0.5 and 6")
    if config["capsule"]["show_on"] not in ("wake", "voice", "always"):
        problems.append('capsule.show_on must be "wake", "voice" or "always"')
    if config["automation"]["launch_timeout_seconds"] < 1:
        problems.append("automation.launch_timeout_seconds must be at least 1")
    if not 0 <= config["automation"]["typing_interval_ms"] <= 500:
        problems.append("automation.typing_interval_ms must be between 0 and 500")
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in config["automation"]["app_aliases"].items()):
        problems.append("automation.app_aliases must map names to program paths (text)")
    for provider, slot in config["ai"]["key_slots"].items():
        if not isinstance(slot, int) or isinstance(slot, bool) or not 1 <= slot <= 50:
            problems.append(f"ai.key_slots.{provider} must be a whole number from 1 to 50")
    if not 0.3 <= config["gestures"]["hold_seconds"] <= 3:
        problems.append("gestures.hold_seconds must be between 0.3 and 3")
    if not 1 <= config["gestures"]["volume_step"] <= 25:
        problems.append("gestures.volume_step must be between 1 and 25")
    if not 0.1 <= config["speaker"]["threshold"] <= 0.95:
        problems.append("speaker.threshold must be between 0.1 and 0.95")
    if not 0.2 <= config["capsule"]["interrupt_sensitivity"] <= 5:
        problems.append("capsule.interrupt_sensitivity must be between 0.2 and 5")
    if config["ai"]["max_plan_steps"] < 1:
        problems.append("ai.max_plan_steps must be at least 1")
    if config["ai"]["step_timeout_seconds"] < 1:
        problems.append("ai.step_timeout_seconds must be at least 1")
    if not all(isinstance(m, str) for m in config["ai"]["fallback_models"] + config["ai"]["vision_fallback_models"]):
        problems.append("ai.fallback_models and ai.vision_fallback_models must be lists of model names")
    if not all(isinstance(b, dict) and isinstance(b.get("url"), str) and isinstance(b.get("model"), str)
               for b in config["ai"]["backups"]):
        problems.append("each entry in ai.backups needs a text 'url' and 'model'")
    return problems


def load(path: Path | None = None) -> dict:
    """Load config, creating it with defaults on first run. Never raises on bad files."""
    path = path or paths.config_file()
    if not path.exists():
        save(DEFAULTS, path)
        return copy.deepcopy(DEFAULTS)
    try:
        user_data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(user_data, dict):
            raise ValueError("config root must be an object")
    except (OSError, ValueError) as exc:
        backup = path.with_suffix(".broken.json")
        log.error("Config unreadable (%s). Backing up to %s and resetting.", exc, backup)
        try:
            os.replace(path, backup)
        except OSError:
            pass
        save(DEFAULTS, path)
        return copy.deepcopy(DEFAULTS)
    config = _merge(DEFAULTS, user_data)
    problems = validate(config)
    if problems:
        for problem in problems:
            log.error("Invalid config: %s", problem)
        raise ValueError("Invalid configuration: " + "; ".join(problems))
    return config


def save(config: dict, path: Path | None = None) -> None:
    """Atomic save: write a temp file then replace, so a crash can't corrupt config."""
    path = path or paths.config_file()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, indent=2), encoding="utf-8")
    os.replace(tmp, path)
