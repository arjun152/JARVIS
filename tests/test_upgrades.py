import tempfile
import unittest
from pathlib import Path

from ai import session
from tests.test_stage5 import make_agent


class SessionTests(unittest.TestCase):
    def test_talk_survives_a_restart_without_tool_results(self):
        path = Path(tempfile.mkdtemp()) / "s.json"
        session.save(path, [{"role": "user", "content": "hi"}, {"role": "tool", "content": "secret page"},
                            {"role": "assistant", "content": "hello"}])
        self.assertEqual([m["content"] for m in session.load(path)], ["hi", "hello"])

    def test_damaged_file_is_ignored(self):
        path = Path(tempfile.mkdtemp()) / "s.json"
        path.write_text("{broken")
        self.assertEqual(session.load(path), [])


class LookupAndCheckTests(unittest.TestCase):
    def test_lookup_uses_browser_search(self):
        agent, client, *_ = make_agent([])
        seen = {}

        def chat(messages, tools, **kw):
            seen.update(kw, tools=tools)
            return {"content": "Answer【1†L2】"}

        client.model, client.chat = "openai/gpt-oss-120b", chat
        self.assertTrue(agent._lookup("who won").endswith("Answer"))
        self.assertEqual(seen["tools"], [{"type": "browser_search"}])

    def test_only_a_clear_no_counts_as_a_problem(self):
        agent, *_ = make_agent([])
        agent._look = lambda q: "NO, the window is empty."
        self.assertTrue(agent._screen_problem("type hi"))
        agent._look = lambda q: "I couldn't look at the screen."
        self.assertEqual(agent._screen_problem("type hi"), "")


if __name__ == "__main__":
    unittest.main()
