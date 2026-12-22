import unittest
from unittest.mock import MagicMock

from ai.agent import CANCELLED_REPLY, Agent
from core import config
from skills.base import Param, Tool, ToolResult


class QuickConfirmTest(unittest.TestCase):
    def run_command(self, text, answer):
        self.ran, self.asked = [], []

        def tool(name, risk):
            def fn(**kwargs):
                self.ran.append(name)
                return ToolResult(True, "ok")
            return Tool(name, name, risk, [Param("window", required=False)], fn, log=False)

        def confirm(question):
            self.asked.append(question)
            return answer

        registry = {"close": tool("close", "confirm"), "saveclose": tool("saveclose", "safe")}
        return Agent(config.DEFAULTS, registry, MagicMock(), confirm, memory=MagicMock()).run(text)

    def test_declined_close_does_nothing(self):
        self.assertEqual(self.run_command("close notepad", False), CANCELLED_REPLY)
        self.assertEqual(self.ran, [])

    def test_approved_close_runs(self):
        self.run_command("close notepad", True)
        self.assertEqual(self.ran, ["close"])

    def test_save_and_close_does_not_ask(self):
        self.run_command("save and close notepad", False)
        self.assertEqual((self.asked, self.ran), ([], ["saveclose"]))


if __name__ == "__main__":
    unittest.main()
