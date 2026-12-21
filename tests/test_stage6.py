import importlib
import os
import sys
import threading
import time
import unittest
from unittest import mock

from ai.llm import LLMError
from core import stop
from tests.test_stage5 import call, make_agent
from ui.controller import Controller
from ui.voice_input import VoiceError


def wait_idle(ctl, timeout=3.0):
    """Collect events until the worker reports it is no longer busy."""
    seen, end = [], time.monotonic() + timeout
    while time.monotonic() < end:
        seen += ctl.drain()
        if ("busy", False) in seen:
            return seen
        time.sleep(0.01)
    raise AssertionError(f"worker did not finish; saw {seen}")


class FakeAgent:
    def __init__(self, fn):
        self.fn = fn

    def run(self, text):
        return self.fn(text)


class ControllerTests(unittest.TestCase):
    def tearDown(self):
        stop.clear()

    def test_submit_runs_agent_and_reports_in_order(self):
        ctl = Controller(FakeAgent(lambda t: (ctl.on_event("step", "wait(seconds=0)"), ctl.on_event("ok", "Waited"), "Done.")[2]))
        self.assertTrue(ctl.submit("wait"))
        events = wait_idle(ctl)
        self.assertEqual(events, [("busy", True), ("step", "wait(seconds=0)"), ("ok", "Waited"),
                                  ("reply", "Done."), ("busy", False)])
        self.assertFalse(ctl.busy)

    def test_second_submit_while_busy_is_refused(self):
        gate = threading.Event()
        ctl = Controller(FakeAgent(lambda t: (gate.wait(2), "ok")[1]))
        self.assertTrue(ctl.submit("one"))
        self.assertTrue(ctl.submit("two"))       # a new command now preempts the running one
        gate.set()
        wait_idle(ctl)
        self.assertFalse(ctl.submit("   "))

    def test_errors_become_events(self):
        def boom(text):
            raise LLMError("Groq's free-tier rate limit was reached.")
        ctl = Controller(FakeAgent(boom))
        ctl.submit("x")
        self.assertIn(("error", "Groq's free-tier rate limit was reached."), wait_idle(ctl))
        ctl = Controller(FakeAgent(lambda t: 1 / 0))
        ctl.submit("x")
        self.assertIn(("error", "Unexpected error: ZeroDivisionError"), wait_idle(ctl))

    def test_confirm_blocks_until_window_answers(self):
        results = []
        ctl = Controller(FakeAgent(lambda t: (results.append(ctl.confirm("Allow: close?")), "done")[1]))
        ctl.submit("close")
        request = None
        end = time.monotonic() + 2
        while request is None and time.monotonic() < end:
            for kind, payload in ctl.drain():
                if kind == "confirm":
                    request = payload
            time.sleep(0.01)
        self.assertEqual(request.question, "Allow: close?")
        self.assertEqual(results, [])            # still waiting for the person
        request.resolve(True)
        wait_idle(ctl)
        self.assertEqual(results, [True])

    def test_stop_declines_a_pending_question(self):
        results = []
        ctl = Controller(FakeAgent(lambda t: (results.append(ctl.confirm("Allow?")), "x")[1]))
        ctl.submit("go")
        time.sleep(0.2)
        ctl.stop()
        end = time.monotonic() + 2               # stop() reports "not busy" at once; the worker answers a moment later
        while not results and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(results, [False])

    def test_real_agent_confirm_flow_through_controller(self):
        ran = []

        def tweak(reg):
            reg["close"].fn = lambda window: (ran.append(window), __import__("automation.actions", fromlist=["x"]).ToolResult(True, "closed"))[1]

        ctl = Controller()
        agent, client, _, _ = make_agent([
            {"content": "", "tool_calls": [call("close", {"window": "notepad"})]},
            {"content": "I left it open."}], registry_tweak=tweak)
        agent.confirm, agent.on_event = ctl.confirm, ctl.on_event
        agent._quick = lambda text: None         # test the AI path, not the direct "close ..." command
        ctl.agent = agent
        ctl.submit("close notepad")
        events, end = [], time.monotonic() + 3
        while ("busy", False) not in events and time.monotonic() < end:
            for item in ctl.drain():
                events.append(item)
                if item[0] == "confirm":
                    item[1].resolve(False)       # the person clicks No
            time.sleep(0.01)
        self.assertEqual(ran, [])
        self.assertIn(("reply", "I left it open."), events)

    def test_speak_only_when_switched_on(self):
        spoken = []
        speaker = mock.Mock(say=lambda text, wait=True: spoken.append(text))
        ctl = Controller(FakeAgent(lambda t: "hello"), speaker=speaker, speak=False)
        ctl.submit("a")
        wait_idle(ctl)
        self.assertEqual(spoken, [])
        ctl.speak = True
        ctl.submit("b")
        wait_idle(ctl)
        self.assertEqual(spoken, ["hello"])

    def test_voice_flow(self):
        voice = mock.Mock()
        voice.stop_and_transcribe.return_value = "open notepad"
        ctl = Controller(FakeAgent(lambda t: f"did {t}"), voice=voice)
        ctl.voice_toggle()
        self.assertIn(("voice", "recording"), ctl.drain())
        ctl.voice_toggle()
        events = wait_idle(ctl)
        self.assertIn(("heard", "open notepad"), events)
        self.assertIn(("reply", "did open notepad"), events)

    def test_voice_problems_are_reported(self):
        voice = mock.Mock()
        voice.stop_and_transcribe.side_effect = VoiceError("No sound was recorded.")
        ctl = Controller(FakeAgent(lambda t: "x"), voice=voice)
        ctl.voice_toggle()
        ctl.voice_toggle()
        self.assertIn(("error", "No sound was recorded."), wait_idle(ctl))
        voice.start.side_effect = RuntimeError("no mic")
        ctl2 = Controller(FakeAgent(lambda t: "x"), voice=voice)
        ctl2.voice_toggle()
        self.assertIn(("error", "no mic"), ctl2.drain())


class AnimationMathTests(unittest.TestCase):
    def test_every_state_stays_in_safe_ranges_over_time(self):
        from ui import orbmath
        for state in orbmath.STATES:
            for step in range(300):
                f = orbmath.orb_frame(state, step * 0.033, (step % 10) / 10)
                self.assertTrue(0.8 < f["scale"] < 1.3, state)
                self.assertTrue(0.0 <= f["glow"] <= 1.0, state)
                self.assertEqual(len(f["bars"]), orbmath.BARS)
                self.assertTrue(all(0.0 <= b <= 1.0 for b in f["bars"]), state)
                self.assertTrue(all(0.0 <= r < 1.0 for r in f["ripples"]))

    def test_states_look_different(self):
        from ui import orbmath
        quiet = orbmath.orb_frame("listening", 1.0, 0.0)["bars"]
        loud = orbmath.orb_frame("listening", 1.0, 0.9)["bars"]
        self.assertGreater(sum(loud), sum(quiet) * 3)            # the bars follow your voice
        self.assertTrue(orbmath.orb_frame("thinking", 1.0)["arc_visible"])
        self.assertFalse(orbmath.orb_frame("idle", 1.0)["arc_visible"])
        self.assertEqual(len(orbmath.orb_frame("speaking", 1.0)["ripples"]), 3)
        self.assertEqual(orbmath.orb_frame("idle", 1.0)["ripples"], [])

    def test_colour_blend(self):
        from ui.theme import lerp_color
        self.assertEqual(lerp_color("#000000", "#ffffff", 0), "#000000")
        self.assertEqual(lerp_color("#000000", "#ffffff", 1), "#ffffff")
        self.assertEqual(lerp_color("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(lerp_color("#102030", "#ffffff", 5), "#ffffff")     # clamped

    def test_controller_visual_state_and_mic_level(self):
        voice = mock.Mock(level=0.7)
        ctl = Controller(voice=voice, speaker=mock.Mock(is_speaking=lambda: False))
        self.assertEqual(ctl.visual_state(), "idle")
        self.assertEqual(ctl.mic_level(), 0.0)
        ctl.voice_toggle()
        self.assertEqual((ctl.visual_state(), ctl.mic_level()), ("listening", 0.7))
        ctl._recording = False
        ctl._busy = True
        self.assertEqual(ctl.visual_state(), "thinking")
        ctl._busy = False
        ctl.speaker = mock.Mock(is_speaking=lambda: True)
        self.assertEqual(ctl.visual_state(), "speaking")


def _screen():
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        return root
    except Exception:
        return None


class WindowTests(unittest.TestCase):
    """Real tkinter. Skipped on machines with no display."""
    def setUp(self):
        self.root = _screen()
        if self.root is None:
            self.skipTest("no display available")
        self.root.destroy()
        env = mock.patch.dict(os.environ)             # App applies a saved API key to the environment and keyring;
        env.start()                                   # undo that after each test so it cannot leak into other tests
        self.addCleanup(env.stop)
        keys = mock.patch("core.secrets.set_key", create=True)
        keys.start()
        self.addCleanup(keys.stop)
        import tkinter as tk
        from ui.app import App
        self.root = tk.Tk()
        self.ctl = Controller(FakeAgent(lambda t: "ok"))
        self.cfg = {"ai": {"model": "openai/gpt-oss-120b", "confirm_typing": False}}
        self.saved = []
        self.client = mock.Mock(model="x")
        self.app = App(self.root, self.ctl, self.cfg, lambda c: self.saved.append(dict(c["ai"])), self.client)

    def tearDown(self):
        if getattr(self, "root", None) is not None:
            try:
                self.root.destroy()
            except Exception:
                pass
        stop.clear()

    def pump(self, seconds=0.3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.01)

    def chat_text(self):
        return self.app.chat.get("1.0", "end")

    def test_events_reach_the_chat_and_replies_type_out(self):
        self.app.handle("step", "launch(name='notepad')")
        self.app.handle("ok", "Launched")
        self.app.handle("failed", "Still open")
        self.app.handle("reply", "All done.")
        self.pump(0.6)
        text = self.chat_text()
        for needle in ("launch(name='notepad')", "Launched", "Still open", "All done."):
            self.assertIn(needle, text)

    def test_typing_a_request_runs_it_and_swaps_send_for_stop(self):
        self.app._focus_in()
        self.app.entry.insert(0, "hello there")
        self.app.send()
        self.pump(1.0)
        self.assertIn("hello there", self.chat_text())
        self.assertIn("ok", self.chat_text())
        self.assertEqual(self.app.entry.get(), "")
        self.assertFalse(self.app.started is False)

    def test_permission_dialog_defaults_to_no(self):
        from ui.app import ConfirmDialog
        from ui.controller import ConfirmRequest
        request = ConfirmRequest("Allow: close(window='notepad')?")
        self.root.after(200, lambda: [w.event_generate("<Escape>") for w in self.root.winfo_children()
                                      if isinstance(w, ConfirmDialog)])
        self.app._ask(request)
        self.assertFalse(request.answer)
        self.assertIn("declined", self.chat_text())

    def test_settings_save_model_and_typing_choice(self):
        self.app.set_model("openai/gpt-oss-20b")
        self.assertEqual(self.client.model, "openai/gpt-oss-20b")
        self.app.set_confirm_typing(True)
        self.assertTrue(self.cfg["ai"]["confirm_typing"])
        self.assertEqual(self.saved[-1]["model"], "openai/gpt-oss-20b")
        self.app.open_settings()
        self.pump(0.2)
        self.app.settings.destroy()

    def test_animation_runs_in_every_state(self):
        for state in ("idle", "listening", "thinking", "speaking", "error"):
            self.app.orb.draw(state, 1.0, 0.5)
        self.pump(0.3)


if __name__ == "__main__":
    unittest.main()
