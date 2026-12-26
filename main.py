"""JARVIS entry point (Stage 3: desktop automation, files, clipboard, screenshots)."""
import argparse
import logging
import os
import sys

# keep the speech and vision libraries from claiming every processor core (must be set before they load)
for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "2")
if os.name == "nt":                       # other programs get the processor first, so the PC stays responsive
    try:
        import ctypes
        _k32 = ctypes.windll.kernel32
        _k32.GetCurrentProcess.restype = ctypes.c_void_p
        _k32.SetPriorityClass(ctypes.c_void_p(_k32.GetCurrentProcess()), 0x00004000)     # below normal
    except Exception:
        pass

if "--app" in sys.argv:                    # show the window and intro first, load everything else behind it
    from ui import early
    early.open_now()

from core import config as config_mod
from core import diagnostics, logging_setup, paths, secrets
from core.memory import MemoryStore

__version__ = "0.8.0-skills"
from ai import naming

log = logging.getLogger("jarvis")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jarvis", description="JARVIS desktop assistant")
    parser.add_argument("--version", action="store_true", help="show version")
    parser.add_argument("--check", action="store_true", help="run environment diagnostics")
    parser.add_argument("--check-llm", action="store_true", help="test the stored API key online")
    parser.add_argument("--set-key", metavar="PROVIDER", 
                        help="store an API key securely (groq or gemini)")
    parser.add_argument("--add-provider", nargs=3, metavar=("NAME", "ADDRESS", "MODEL"),
                        help="add an AI service by name, e.g. --add-provider openrouter https://... model-name")
    parser.add_argument("--delete-key", metavar="PROVIDER", 
                        help="remove a stored API key")
    parser.add_argument("--mic-test", action="store_true", help="list microphones and record 3 seconds")
    parser.add_argument("--say", metavar="TEXT", help="speak a sentence with the Windows voice")
    parser.add_argument("--listen", action="store_true", help="push-to-talk: hold the hotkey and speak")
    parser.add_argument("--listen-enter", action="store_true",
                        help="like --listen, but press Enter to start and stop (no hotkey)")
    parser.add_argument("--do", nargs="+", metavar="WORD",
                        help="run one automation action, e.g. --do launch notepad  (try: --do help)")
    parser.add_argument("--signin", action="store_true",
                        help="open a normal Chrome on the JARVIS profile so you can sign in to Google")
    parser.add_argument("--browse", action="store_true",
                        help="interactive session: type actions one per line; keeps the browser open")
    parser.add_argument("--agent", action="store_true",
                        help="talk to JARVIS in plain English (typed); it plans and runs actions")
    parser.add_argument("--ask", metavar="TEXT", help="give JARVIS one plain-English task, then exit")
    parser.add_argument("--ui", action="store_true", help="open the JARVIS window")
    parser.add_argument("--tui", action="store_true", help="animated terminal interface")
    parser.add_argument("--app", action="store_true", help="the JARVIS app window (HUD interface)")
    parser.add_argument("--wake", action="store_true",
                        help="with --ui: listen continuously for 'Hey Jarvis' in the background")
    parser.add_argument("--speak", action="store_true", help="with --agent/--ask: also speak the answers")
    parser.add_argument("--into", metavar="WINDOW", help="with --do type/key: focus this window first")
    parser.add_argument("--delay", type=float, default=0, metavar="SECONDS",
                        help="with --do: wait this long first (time to click the target window)")
    return parser


def _wake_paused(controller) -> bool:
    """"Hey Jarvis" also works while JARVIS is busy or talking, except when it is saying its own name."""
    return bool(controller.recording or (controller.speaker.is_speaking()
                                         and naming.name(controller.voice.cfg).lower() in controller.last_reply.lower()))


def _announce_timers(speaker=None, controller=None) -> None:
    """Tell the user when a timer finishes: a beep, plus speech or an on-screen note."""
    from skills import timers_skill

    def notify(text: str) -> None:
        try:
            import winsound
            winsound.Beep(880, 200)
        except Exception:
            pass
        if controller is not None:
            controller.on_event("note", text)
            speaker_ = controller.speaker
        else:
            print(f"\n[TIMER] {text}")
            speaker_ = speaker
        if speaker_ is not None:
            try:
                speaker_.say(text, wait=False)
            except Exception:
                pass

    timers_skill.add_notifier(notify)


def _dispatch(registry: dict, words: list[str], into=None) -> int:
    from automation import actions
    name, args = words[0].lower(), words[1:]
    if name == "help":
        for tool in registry.values():
            print(f"  {tool.usage():<38} {tool.description}  [{tool.risk}]")
        return 0
    tool = registry.get(name)
    if tool is None:
        print(f"Unknown action '{name}'. Try: help")
        return 1
    try:
        kwargs = actions.bind_cli(tool, args, {"into": into} if into else {})
    except actions.ToolArgError as exc:
        print(f"Error: {exc}")
        return 1
    result = actions.execute(tool, **kwargs)
    print(f"[{'OK' if result.ok else 'FAILED'}] {result.message}")
    return 0 if result.ok else 1


def _run_action(cfg: dict, words: list[str], into, delay: float) -> int:
    import time
    from automation import actions
    registry = actions.build_registry(cfg)
    if words[0].lower() in actions.BROWSER_TOOLS:
        print("Browser actions need a window that stays open between commands. Run: run.bat --browse")
        return 1
    if delay > 0 and words[0].lower() != "help":
        print(f"Starting in {delay:g} seconds...")
        time.sleep(delay)
    return _dispatch(registry, words, into)


def _browse(cfg: dict) -> int:
    """Interactive loop: one action per line. The browser stays open until 'quit'."""
    import re
    from automation import actions
    registry = actions.build_registry(cfg)
    _announce_timers()
    print("JARVIS interactive session. Type 'help' for actions, 'quit' to leave.")
    print("Example: go youtube.com   |   youtube python tutorial   |   openresult 1")
    try:
        while True:
            try:
                line = input("jarvis> ").strip()
            except EOFError:
                break
            if not line:
                continue
            if line.lower() in ("quit", "exit", "q"):
                break
            words = [w[1:-1] if len(w) > 1 and w[0] == w[-1] == '"' else w
                     for w in re.findall(r'"[^"]*"|\S+', line)]
            into = None
            if "--into" in words:
                i = words.index("--into")
                into = " ".join(words[i + 1:i + 2])
                words = words[:i] + words[i + 2:]
            if words:
                _dispatch(registry, words, into)
    except KeyboardInterrupt:
        print()
    finally:
        actions.shutdown()
    print("Goodbye.")
    return 0


def _agent(cfg: dict, first_task: str | None, speak: bool) -> int:
    from ai.agent import Agent
    from ai.llm import LLMError, build_client
    from automation import actions
    registry = actions.build_registry(cfg)
    memory = MemoryStore()

    def confirm(question: str) -> bool:
        return input(f"  ? {question} (y/n) ").strip().lower() in ("y", "yes")

    def on_event(kind: str, text: str) -> None:
        print({"step": "  ->", "ok": "  [OK]", "failed": "  [FAILED]"}[kind], text)

    agent = Agent(
        cfg,
        registry,
        build_client(cfg, retries=5),
        confirm,
        on_event,
        memory=memory,
    )
    agent.resume(paths.data_dir() / "session.json")
    speaker = None
    if speak:
        from voice import tts
        speaker = tts.Speaker(cfg["voice"]["tts_rate"], voice=cfg["voice"]["tts_voice"])
    _announce_timers(speaker=speaker)

    def handle(task: str) -> None:
        try:
            reply = agent.run(task)
        except LLMError as exc:
            print(f"[FAILED] {exc}")
            return
        print(f"JARVIS: {reply}")
        if speaker:
            try:
                speaker.say(reply)
            except Exception as exc:
                print(f"(could not speak: {exc})")

    try:
        if first_task:
            handle(first_task)
            return 0
        print("JARVIS agent. Type what you want in plain English; 'quit' to leave.")
        print("Example: open notepad and type hello   |   play lofi music on youtube")
        while True:
            try:
                task = input("you> ").strip()
            except EOFError:
                break
            if task.lower() in ("quit", "exit", "q"):
                break
            if task:
                handle(task)
    except KeyboardInterrupt:
        print()
    finally:
        actions.shutdown()
    return 0


def _ui(cfg: dict, wake: bool = False, terminal: bool = False, app: bool = False) -> int:
    try:
        import tkinter as tk
    except ImportError:
        print("This Python has no tkinter, so the window cannot open. Reinstall Python with 'tcl/tk' selected.")
        return 1
    from ai.agent import Agent
    from ai.llm import build_client
    from automation import actions
    from ui.controller import Controller
    from ui.voice_input import VoiceInput
    from voice import tts
    from voice.output_monitor import OutputMonitor
    from voice.recorder import parse_device
    from voice.wake_word import WakeWordListener

    registry = actions.build_registry(cfg)
    client = build_client(cfg, retries=5)
    monitor = OutputMonitor()
    memory = MemoryStore()
    controller = Controller(
        speaker=tts.Speaker(cfg["voice"]["tts_rate"], monitor=monitor, voice=cfg["voice"]["tts_voice"]),
        voice=VoiceInput(cfg),
        output_monitor=monitor,
    )
    _announce_timers(controller=controller)
    controller.agent = Agent(
        cfg,
        registry,
        client,
        controller.confirm,
        controller.on_event,
        memory=memory,
    )
    controller.agent.resume(paths.data_dir() / "session.json")
    if terminal:
        return _terminal(cfg, controller, wake)
    if app:
        return _app(cfg, controller)
    from ui.app import App
    try:                                   # crisp text on high-DPI screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root, controller, cfg, config_mod.save, client)

    wake_listener = None
    if wake:
        def _on_wake():
            try:
                import winsound
                winsound.Beep(880, 120)        # tells you to start speaking
            except Exception:
                pass
            root.after(0, lambda: (
                root.deiconify(),
                root.lift(),
                controller.wake_trigger(),
            ))

        wake_listener = WakeWordListener(

            name_getter=lambda: naming.name(controller.voice.cfg),
            on_wake=_on_wake,
            device=parse_device(cfg["voice"].get("input_device", "")),
            paused_check=lambda: _wake_paused(controller),
        )
        wake_listener.start()

    try:
        root.mainloop()
    finally:
        if wake_listener is not None:
            wake_listener.stop()
        actions.shutdown()
    return 0


def _app(cfg: dict, controller) -> int:
    """The HUD app window. Runs fine without a console (pythonw), so output goes to a log file."""
    import sys
    import threading
    from automation import actions
    from core import paths
    from ui.webapp import WebApp
    from voice.recorder import parse_device
    from voice.wake_word import WakeWordListener

    for handler in list(logging.getLogger().handlers):
        if type(handler) is logging.StreamHandler:
            logging.getLogger().removeHandler(handler)
    try:
        log_file = open(paths.app_dir() / "jarvis.log", "a", encoding="utf-8", buffering=1)
        logging.getLogger().addHandler(logging.StreamHandler(log_file))
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file
    except OSError:
        pass

    def on_wake():
        try:
            import winsound
            winsound.Beep(880, 120)
        except Exception:
            pass
        controller.wake_trigger()

    listener = WakeWordListener(

        name_getter=lambda: naming.name(controller.voice.cfg),
        on_wake=on_wake, device=parse_device(cfg["voice"].get("input_device", "")),
        paused_check=lambda: _wake_paused(controller))

    def load_wake_word():                 # takes a few seconds, so it must not delay the window
        try:
            listener.start()
        finally:
            listener.loading = False

    listener.loading = True
    threading.Thread(target=load_wake_word, daemon=True).start()
    try:
        WebApp(controller, listener).run()
    finally:
        listener.stop()
        controller.stop()
        actions.shutdown()
    return 0


def _terminal(cfg: dict, controller, wake: bool) -> int:
    from automation import actions
    from ui.terminal import JarvisTerminal
    from voice.recorder import parse_device
    from voice.wake_word import WakeWordListener

    root = logging.getLogger()              # console log lines would corrupt the screen
    for handler in list(root.handlers):
        if type(handler) is logging.StreamHandler:
            root.removeHandler(handler)
    listener = None
    if True:                                # the terminal always listens for "Hey Jarvis"
        def on_wake():
            try:
                import winsound
                winsound.Beep(880, 120)
            except Exception:
                pass
            controller.wake_trigger()

        listener = WakeWordListener(

            name_getter=lambda: naming.name(controller.voice.cfg),
            on_wake=on_wake, device=parse_device(cfg["voice"].get("input_device", "")),
            paused_check=lambda: _wake_paused(controller))
        listener.start()
    app = JarvisTerminal(controller, listener)
    try:
        app.run()
    finally:
        if listener is not None:
            listener.stop()
        controller.stop()
        actions.shutdown()
    return 0


def _print_rows(rows) -> int:
    failed = 0
    for name, ok, detail in rows:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        failed += 0 if ok else 1
    return failed


def _mic_test(cfg: dict) -> int:
    import time
    from voice.recorder import Recorder, list_input_devices, parse_device
    print("Input devices (the number is what you'd put in voice.input_device):")
    for index, name, is_default in list_input_devices():
        print(f"  {index}: {name}{'   <- default' if is_default else ''}")
    voice = cfg["voice"]
    recorder = Recorder(voice["sample_rate"], parse_device(voice["input_device"]))
    print("\nRecording 3 seconds. Say something now...")
    recorder.start()
    time.sleep(3)
    clip = recorder.stop()
    print("\nLevel over time:")
    for i, level in enumerate(clip.levels()):
        print(f"  {i * 0.25:4.2f}s |{'#' * int(level * 40):<40}| {level:.2f}")
    problem = clip.problem()
    print(f"\nPeak level: {clip.peak}/32768")
    print("[FAIL] " + problem if problem else "[PASS] Your microphone is working.")
    return 1 if problem else 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(f"JARVIS {__version__}")
        return 0

    try:
        cfg = config_mod.load()
    except ValueError as exc:
        print(f"Configuration error: {exc}")
        return 2
    logging_setup.setup(retention_days=cfg["privacy"]["log_retention_days"])
    from core import history, paths
    history.configure(paths.data_dir() / "action_history.jsonl" if cfg["privacy"]["save_conversation_history"] else None,
                      cfg["privacy"]["history_retention_days"])
    log.info("JARVIS %s starting", __version__)

    if args.add_provider:
        from core import providers as _new_providers
        from core import config as _new_cfg
        name, url, model = args.add_provider
        try:
            added = _new_providers.add(cfg, name, url, model)
        except ValueError as exc:
            print(f"Could not add provider: {exc}")
            return 1
        _new_cfg.save(cfg)
        print(f"Added '{added}'. Now store its key: run.bat --set-key {added}")
        return 0

    if args.set_key:
        key = input(f"Paste your {args.set_key} API key and press Enter: ")
        try:
            secrets.set_key(args.set_key, key)
        except (ValueError, RuntimeError) as exc:
            print(f"Could not store key: {exc}")
            return 1
        print("Key stored in Windows Credential Manager. Run 'cls' to clear the screen.")
        return 0

    if args.delete_key:
        secrets.delete_key(args.delete_key)
        print("Key removed (if it existed).")
        return 0

    if args.check:
        from automation import health as auto_health
        from voice import health
        return 1 if _print_rows(diagnostics.report(cfg) + health.report(cfg) + auto_health.report(cfg)) else 0

    if args.check_llm:
        ok, message = diagnostics.check_llm(cfg)
        print(f"[{'PASS' if ok else 'FAIL'}] {message}")
        return 0 if ok else 1

    if args.tui:
        return _ui(cfg, wake=True, terminal=True)

    if args.app:
        return _ui(cfg, wake=True, app=True)

    if args.ui:
        return _ui(cfg, wake=args.wake)

    if args.agent or args.ask:
        return _agent(cfg, args.ask, args.speak)

    if args.signin:
        from browser import signin
        from browser.web import BrowserError
        try:
            print(signin.open_for_signin())
        except BrowserError as exc:
            print(exc)
            return 1
        return 0

    if args.browse:
        return _browse(cfg)

    if args.do:
        return _run_action(cfg, args.do, args.into, args.delay)

    if args.mic_test or args.say or args.listen or args.listen_enter:
        from voice import ptt, tts
        from voice.recorder import AudioError
        try:
            if args.mic_test:
                return _mic_test(cfg)
            if args.say:
                tts.Speaker(cfg["voice"]["tts_rate"], voice=cfg["voice"]["tts_voice"]).say(args.say)
                return 0
            ptt.run_listen_loop(cfg, use_hotkey=args.listen)
        except KeyboardInterrupt:
            print("\nStopped.")
            return 0
        except (AudioError, tts.TtsError) as exc:
            print(f"Error: {exc}")
            return 1
        return 0

    print(f"{cfg['general']['assistant_name']} is ready (Stage 3: desktop automation, files, clipboard, screenshots).")
    print("Try: run.bat --check, --mic-test, --listen, --do help")
    return 0


if __name__ == "__main__":
    sys.exit(main())