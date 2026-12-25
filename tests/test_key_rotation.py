import io
import json
import unittest
import urllib.error
from unittest import mock

from ai import llm
from core import secrets


def fake_keys(count):
    store = {secrets.key_name("groq", n): f"gsk_{n}" for n in range(1, count + 1)}
    return mock.patch.object(secrets, "get_key", store.get)


def server(bad: dict, calls: list):
    def opener(request, timeout):
        key = request.get_header("Authorization", "Bearer local").split()[1]
        calls.append(key)
        if key in bad:
            raise urllib.error.HTTPError(request.full_url, bad[key], "no", {}, io.BytesIO(b"nope"))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": key}}]}).encode())
    return opener


class KeyRotationTests(unittest.TestCase):
    def ask(self, client):
        return client.chat([{"role": "user", "content": "hi"}])["content"]

    def test_walks_past_dead_keys_without_waiting_then_remembers(self):
        calls, waits = [], []
        bad = {f"gsk_{n}": code for n, code in zip(range(1, 10), (401, 429, 403, 429, 401, 402, 429, 401, 429))}
        with fake_keys(10):
            client = llm.GroqClient("m", opener=server(bad, calls), sleep=waits.append)
            self.assertEqual(self.ask(client), "gsk_10")
            self.assertEqual(len(calls), 10)
            calls.clear()
            self.assertEqual(self.ask(client), "gsk_10")
            self.assertEqual(calls, ["gsk_10"])          # dead keys are not asked again
        self.assertEqual(waits, [])

    def test_server_down_skips_its_other_keys_and_uses_backup(self):
        calls = []

        def down(request, timeout):
            calls.append("groq")
            raise TimeoutError("hung")

        backup = llm.GroqClient("local", url="http://localhost:1/v1", provider="local", key_name=None,
                                opener=server({}, calls))
        with fake_keys(10):
            client = llm.GroqClient("m", opener=down, sleep=lambda s: None, backups=[backup])
            self.assertEqual(self.ask(client), "local")
        self.assertEqual(calls, ["groq", "local"])


if __name__ == "__main__":
    unittest.main()
