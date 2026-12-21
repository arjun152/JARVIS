import json
import tempfile
import unittest
from pathlib import Path

from core import config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "config.json"

    def test_first_run_creates_defaults(self):
        cfg = config.load(self.path)
        self.assertTrue(self.path.exists())
        self.assertEqual(cfg["general"]["assistant_name"], "JARVIS")

    def test_user_override_merges(self):
        self.path.write_text(json.dumps({"general": {"assistant_name": "Friday"}}))
        cfg = config.load(self.path)
        self.assertEqual(cfg["general"]["assistant_name"], "Friday")
        self.assertEqual(cfg["general"]["theme"], "dark")

    def test_corrupt_file_resets_and_backs_up(self):
        self.path.write_text("{not json")
        cfg = config.load(self.path)
        self.assertEqual(cfg["ai"]["provider"], "groq")
        self.assertTrue(self.path.with_suffix(".broken.json").exists())

    def test_invalid_choice_rejected(self):
        self.path.write_text(json.dumps({"general": {"theme": "neon"}}))
        with self.assertRaises(ValueError):
            config.load(self.path)

    def test_wrong_type_falls_back_to_default(self):
        self.path.write_text(json.dumps({"ai": {"max_plan_steps": "lots"}}))
        self.assertEqual(config.load(self.path)["ai"]["max_plan_steps"], 12)


if __name__ == "__main__":
    unittest.main()
