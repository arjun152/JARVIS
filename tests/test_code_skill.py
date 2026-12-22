import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from automation import actions
from automation.files import FileSpace
from core import config
from skills import code_skill
from skills.base import Context


class CodeSkillTest(unittest.TestCase):
    def test_saves_code_once_without_fences(self):
        with tempfile.TemporaryDirectory() as home:
            Path(home, "Documents").mkdir()
            ctx = Context(cfg=config.DEFAULTS, registry={}, extras={}, files=FileSpace(Path(home)))
            tool = code_skill.setup(ctx)[0]
            with patch.object(code_skill, "build_client") as client:
                client.return_value.chat.return_value = {"content": "```python\nprint(1)\n```"}
                self.assertTrue(actions.execute(tool, filename="a.py", task="print one").ok)
                self.assertFalse(actions.execute(tool, filename="a.py", task="print one").ok)
            self.assertEqual(Path(home, "Documents", "a.py").read_text(), "print(1)\n")


if __name__ == "__main__":
    unittest.main()
