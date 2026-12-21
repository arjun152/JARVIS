import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai.agent import Agent
from automation import actions, input_control, windows
from core import config
from tests.test_stage5 import FakeClient, call, make_agent


def win(title, exe, hwnd=1):
    return windows.WindowInfo(hwnd, title, exe)


class BlockReasonTests(unittest.TestCase):
    def test_command_windows_are_refused(self):
        for title, exe in [("Command Prompt - run.bat  --agent", "cmd"), ("Windows PowerShell", "powershell"),
                           ("Terminal", "windowsterminal"), ("Run", "explorer"), ("anything", "pwsh"),
                           ("JARVIS console", "python")]:
            self.assertIsNotNone(actions.typing_block_reason(win(title, exe)), title)

    def test_normal_apps_are_allowed(self):
        for title, exe in [("Untitled - Notepad", "notepad"), ("Docs - Google Chrome", "chrome"),
                           ("notes.txt - Visual Studio Code", "code")]:
            self.assertIsNone(actions.typing_block_reason(win(title, exe)), title)

    def test_dangerous_key_combos(self):
        for keys in ["win+r", "Win + R", "windows+x", "ctrl+shift+esc", "ctrl+alt+delete"]:
            self.assertIsNotNone(actions.key_block_reason(keys), keys)
        for keys in ["enter", "ctrl+a", "ctrl+s", "win+d", "alt+tab"]:
            self.assertIsNone(actions.key_block_reason(keys), keys)


class ToolGuardTests(unittest.TestCase):
    def setUp(self):
        self.reg = actions.build_registry(config.load(Path(tempfile.mkdtemp()) / "c.json"))
        self.typed, self.pressed = [], []

    def run_tool(self, name, windows_list, front, **kwargs):
        with mock.patch.object(windows, "list_windows", return_value=windows_list), \
             mock.patch.object(windows, "find_windows", side_effect=lambda q: [
                 w for w in windows_list if q.lower() in w.title.lower() or q.lower() == w.exe]), \
             mock.patch.object(windows, "focus", return_value=True), \
             mock.patch.object(windows, "foreground_hwnd", return_value=front), \
             mock.patch.object(input_control, "type_text", side_effect=lambda t, i=10: (self.typed.append(t), len(t))[1]), \
             mock.patch.object(input_control, "press_keys", side_effect=self.pressed.append):
            return actions.execute(self.reg[name], **kwargs)

    def test_type_into_cmd_is_refused_and_nothing_is_typed(self):
        wins = [win("Command Prompt - run.bat --agent", "cmd", 5), win("Untitled - Notepad", "notepad", 6)]
        res = self.run_tool("type", wins, 5, text='rmdir /s /q "C:\\x"', into="cmd")
        self.assertFalse(res.ok)
        self.assertEqual(self.typed, [])

    def test_type_without_target_refused_when_a_console_is_in_front(self):
        wins = [win("Command Prompt", "cmd", 5), win("Untitled - Notepad", "notepad", 6)]
        res = self.run_tool("type", wins, 5, text="hello")
        self.assertFalse(res.ok)
        self.assertEqual(self.typed, [])

    def test_key_enter_refused_when_console_in_front(self):
        wins = [win("Command Prompt", "cmd", 5)]
        res = self.run_tool("key", wins, 5, keys="enter")
        self.assertFalse(res.ok)
        self.assertEqual(self.pressed, [])

    def test_win_r_refused_before_anything_is_pressed(self):
        res = self.run_tool("key", [win("Untitled - Notepad", "notepad", 6)], 6, keys="win+r")
        self.assertFalse(res.ok)
        self.assertEqual(self.pressed, [])

    def test_notepad_still_works(self):
        wins = [win("Untitled - Notepad", "notepad", 6)]
        res = self.run_tool("type", wins, 6, text="hello from jarvis", into="Notepad")
        self.assertTrue(res.ok)
        self.assertEqual(self.typed, ["hello from jarvis"])
        self.assertTrue(self.run_tool("key", wins, 6, keys="ctrl+a", into="Notepad").ok)


class AgentConfirmTests(unittest.TestCase):
    def test_type_and_key_always_ask_and_show_full_text(self):
        ran = []

        def tweak(reg):
            reg["type"].fn = lambda text, into=None: (ran.append(text), actions.ToolResult(True, "typed"))[1]
            reg["key"].fn = lambda keys, into=None: (ran.append(keys), actions.ToolResult(True, "pressed"))[1]

        long_text = "hello from jarvis " * 8
        agent, client, asked, _ = make_agent([
            {"content": "", "tool_calls": [call("type", {"text": long_text, "into": "notepad"}, "a"),
                                           call("key", {"keys": "enter", "into": "notepad"}, "b")]},
            {"content": "Not done."}], answers=[False, False], registry_tweak=tweak)
        agent.run("type something")
        self.assertEqual(ran, [])
        self.assertEqual(len(asked), 2)
        self.assertIn(long_text[:150], asked[0])
        outputs = [m["content"] for m in client.sent[1] if m["role"] == "tool"]
        self.assertTrue(all("declined" in o and "another way" in o for o in outputs))

    def test_approved_typing_runs(self):
        ran = []

        def tweak(reg):
            reg["type"].fn = lambda text, into=None: (ran.append(text), actions.ToolResult(True, "typed"))[1]

        agent, *_ = make_agent([
            {"content": "", "tool_calls": [call("type", {"text": "hello from jarvis", "into": "notepad"})]},
            {"content": "Typed."}], answers=[True], registry_tweak=tweak)
        agent.run("type hello from jarvis")
        self.assertEqual(ran, ["hello from jarvis"])

    def test_prompt_forbids_workarounds_and_cuts_words(self):
        agent, *_ = make_agent([])
        text = agent._system()["content"]
        self.assertIn("Never work around a missing tool", text)
        self.assertIn('text="hello from jarvis"', text)


if __name__ == "__main__":
    unittest.main()
