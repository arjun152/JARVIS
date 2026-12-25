import unittest
from unittest import mock

from ai import quick
from ai.agent import Agent


class NoPromptTests(unittest.TestCase):
    def test_only_words_you_said_skip_the_send_warning(self):
        agent = mock.Mock(history=[{"role": "user", "content": "Send Sam I'm running late"}])
        self.assertTrue(Agent._user_said(agent, "I'm running late"))
        self.assertFalse(Agent._user_said(agent, "Happy birthday, have a lovely day"))
        self.assertFalse(Agent._user_said(agent, ""))
        agent.history = [{"role": "user", "content": "write something nice"}]
        self.assertFalse(Agent._user_said(agent, "thing"))

    def test_commands(self):
        for said, tool in (("shut down my PC", "poweroff"), ("turn the computer off now", "poweroff"),
                           ("cancel shutdown", "cancelpoweroff"), ("close yourself", "quitjarvis"),
                           ("Jarvis, close Jarvis", "quitjarvis")):
            self.assertEqual(quick.parse(said), ("control", (tool, {})), said)
        self.assertEqual(quick.parse("close this chrome tab"), ("closetab", ""))
        self.assertEqual(quick.parse("close notepad")[0], "close")


if __name__ == "__main__":
    unittest.main()
