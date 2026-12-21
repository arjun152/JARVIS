import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import skills
from ai import quick
from ai.llm import GroqClient, LLMError, build_client
from automation import actions, files, system_controls
from core import config, history, paths
from skills import routines_skill, timers_skill

OLD_TOOLS = """launch apps windows focus minimize maximize restore close saveclose type key mouse move click doubleclick
scroll wait newfolder newfile listfiles findfile readfile renamefile movefile copyfile clipboard setclipboard browseropen
browserclose go websearch youtube openresult webinfo webclick webfill webpress webback tabs newtab switchtab closetab
setvolume changevolume mute setbrightness changebrightness screenshot""".split()


def cfg():
    return config.load(Path(tempfile.mkdtemp()) / "c.json")


class PluginTests(unittest.TestCase):
    def test_every_old_tool_still_exists_plus_new_ones(self):
        reg = actions.build_registry(cfg())
        for name in OLD_TOOLS + ["battery", "lock", "timer", "timers", "canceltimer", "whatdid", "undo", "routine", "routines"]:
            self.assertIn(name, reg)

    def test_a_new_skill_file_is_picked_up_with_no_other_edit(self):
        @skills.register_skill
        def extra(ctx):
            return [skills.Tool("hello_test", "x", "safe", [], lambda: skills.ToolResult(True, "hi"))]
        self.assertIn("hello_test", actions.build_registry(cfg()))
        skills.base._SETUPS.remove(extra)

    def test_a_broken_skill_does_not_break_the_rest(self):
        @skills.register_skill
        def broken(ctx):
            raise RuntimeError("boom")
        try:
            self.assertIn("setvolume", actions.build_registry(cfg()))
        finally:
            skills.base._SETUPS.remove(broken)


class OfflinePhraseTests(unittest.TestCase):
    def test_phrases(self):
        cases = {
            "set volume to 30": ("control", ("setvolume", {"level": 30})),
            "turn the brightness down by 20": ("control", ("changebrightness", {"amount": -20})),
            "mute": ("control", ("mute", {"state": "on"})),
            "what's my battery": ("control", ("battery", {})),
            "lock the screen": ("control", ("lock", {})),
            "set a timer for 5 minutes": ("control", ("timer", {"duration": "5 minutes"})),
            "set a 10 minute timer": ("control", ("timer", {"duration": "10 minute"})),
            "cancel the timer": ("control", ("canceltimer", {})),
            "undo that": ("control", ("undo", {})),
            "what did you just do": ("control", ("whatdid", {})),
        }
        for said, expected in cases.items():
            self.assertEqual(quick.parse(said), expected, said)

    def test_old_quick_behaviour_unchanged(self):
        self.assertEqual(quick.parse("open YouTube"), ("go", "youtube.com"))
        self.assertEqual(quick.parse("play Believer"), ("play", "Believer"))
        self.assertIsNone(quick.parse("open notepad and type hi"))

    def test_open_app_phrase_only_fires_for_a_known_app(self):
        from skills import apps_skill
        actions.build_registry(cfg())
        self.assertEqual(quick.parse("open the calculator"), ("control", ("launch", {"name": "calculator"})))
        self.assertNotIn(quick.parse("open the flibbertigibbet"), [("control", ("launch", {"name": "flibbertigibbet"}))])

    def test_timer_durations(self):
        p = timers_skill.parse_duration
        self.assertEqual((p("5 minutes"), p("an hour and a half"), p("forty five minutes"), p("90 seconds")), (300, 5400, 2700, 90))

    def test_timer_runs_and_announces(self):
        said = []
        timers_skill.add_notifier(said.append)
        reg = actions.build_registry(cfg())
        res = actions.execute(reg["timer"], duration="1 second", label="tea")
        self.assertTrue(res.ok)
        import time
        time.sleep(1.4)
        self.assertEqual(said, ["Your tea timer is done."])
        timers_skill._notifiers.clear()


class UndoTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp()).resolve()
        (self.home / "Documents").mkdir()
        (self.home / "Downloads").mkdir()
        self.reg = actions.build_registry(cfg())
        space = files.FileSpace(self.home)
        for name in ("movefile", "renamefile"):         # point the file tools at the temp home
            pass
        self.patch = mock.patch.object(files.Path, "home", return_value=self.home)
        self.patch.start()
        self.reg = actions.build_registry(cfg())
        self.hist = history.configure(None)

    def tearDown(self):
        self.patch.stop()

    def test_move_and_rename_then_undo_whole_request(self):
        (self.home / "Documents" / "a.txt").write_text("x")
        self.hist.new_group()
        self.assertTrue(actions.execute(self.reg["renamefile"], path="documents/a.txt", newname="b.txt").ok)
        self.assertTrue(actions.execute(self.reg["movefile"], source="documents/b.txt", dest="downloads").ok)
        self.assertTrue((self.home / "Downloads" / "b.txt").exists())
        self.assertIn("moved", actions.execute(self.reg["whatdid"]).message.lower())
        res = actions.execute(self.reg["undo"])
        self.assertTrue(res.ok, res.message)
        self.assertTrue((self.home / "Documents" / "a.txt").exists())
        self.assertFalse((self.home / "Downloads" / "b.txt").exists())
        self.assertFalse(actions.execute(self.reg["undo"]).ok)                  # nothing left to undo

    def test_undo_refuses_to_overwrite(self):
        (self.home / "Documents" / "a.txt").write_text("x")
        self.hist.new_group()
        actions.execute(self.reg["movefile"], source="documents/a.txt", dest="downloads")
        (self.home / "Documents" / "a.txt").write_text("new file in the old place")
        res = actions.execute(self.reg["undo"])
        self.assertFalse(res.ok)
        self.assertEqual((self.home / "Documents" / "a.txt").read_text(), "new file in the old place")

    def test_volume_undo_and_privacy(self):
        level = {"v": 40}
        with mock.patch.object(system_controls, "get_volume", lambda: level["v"]), \
             mock.patch.object(system_controls, "set_volume", lambda n: level.update(v=n) or n):
            self.hist.new_group()
            actions.execute(self.reg["setvolume"], level=10)
            self.assertEqual(level["v"], 10)
            self.assertTrue(actions.execute(self.reg["undo"]).ok)
            self.assertEqual(level["v"], 40)
        with mock.patch.object(actions.input_control, "type_text", return_value=5), \
             mock.patch.object(actions.windows, "foreground_hwnd", return_value=0), \
             mock.patch.object(actions.windows, "list_windows", return_value=[]):
            self.hist.new_group()
            actions.execute(self.reg["type"], text="my secret password")
        self.assertNotIn("secret", json.dumps([e.__dict__ for e in self.hist.entries]))

    def test_history_survives_restart(self):
        path = Path(tempfile.mkdtemp()) / "h.jsonl"
        h = history.configure(path)
        h.record("setvolume", "Volume is now 10%.", {"tool": "setvolume", "args": {"level": 40}})
        again = history.History(path)
        self.assertEqual(again.last_group()[0].undo["args"], {"level": 40})


class RoutineTests(unittest.TestCase):
    def test_routine_runs_safe_steps_and_skips_the_rest(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch.object(paths, "app_dir", return_value=folder):
            (folder / "routines.json").write_text(json.dumps(
                {"work mode": ["setbrightness 70", "setvolume 20", "close notepad", "nonsense 1"]}))
            reg = actions.build_registry(cfg())
            seen = []
            for name in ("setbrightness", "setvolume"):
                reg[name].fn = lambda level, n=name: (seen.append((n, level)), actions.ToolResult(True, "ok"))[1]
            self.assertEqual(quick.parse("work mode"), ("control", ("routine", {"name": "work mode"})))
            self.assertEqual(quick.parse("start work mode"), ("control", ("routine", {"name": "work mode"})))
            res = actions.execute(reg["routine"], name="work mode")
            self.assertEqual(seen, [("setbrightness", 70), ("setvolume", 20)])
            self.assertIn("2 of 4", res.message)
            self.assertIn("needs confirmation", res.message)

    def test_default_example_file_is_created(self):
        folder = Path(tempfile.mkdtemp())
        with mock.patch.object(paths, "app_dir", return_value=folder):
            self.assertIn("work mode", routines_skill.load_routines())
            self.assertTrue((folder / "routines.json").exists())


class Resp:
    def __init__(self, body): self.body = json.dumps(body).encode()
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): return False


def http_error(code, body="{}"):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(body.encode()))


class ProviderTests(unittest.TestCase):
    OK = {"choices": [{"message": {"role": "assistant", "content": "hi"}}]}

    def make(self, script, **kw):
        sent = []

        def opener(request, timeout=0):
            sent.append((request.full_url, json.loads(request.data)))
            item = script.pop(0)
            if isinstance(item, Exception):
                raise item
            return Resp(item)
        return opener, sent

    def test_retired_model_moves_to_the_spare_model(self):
        opener, sent = self.make([http_error(400, '{"error":"model_decommissioned"}'), self.OK])
        c = GroqClient("old", "gsk_x", opener=opener, sleep=lambda s: None, fallback_models=["new"])
        self.assertEqual(c.chat([{"role": "user", "content": "a"}])["content"], "hi")
        self.assertEqual([p["model"] for _, p in sent], ["old", "new"])
        self.assertEqual(c.model, "new")

    def test_rate_limit_falls_back_to_backup_provider_then_skips_primary(self):
        opener, sent = self.make([http_error(429), self.OK, self.OK])
        backup = GroqClient("gemini-x", "gk", opener=opener, sleep=lambda s: None, url="https://generativelanguage.googleapis.com/v1/chat",
                            provider="gemini", key_name="gemini", retries=1)
        c = GroqClient("m", "gsk_x", opener=opener, sleep=lambda s: None, retries=1, backups=[backup])
        tool_msgs = [{"role": "user", "content": "a"},
                     {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "t", "arguments": "{}"}}]},
                     {"role": "tool", "tool_call_id": "1", "content": "OK"}]
        self.assertEqual(c.chat(tool_msgs)["content"], "hi")
        url, payload = sent[1]
        self.assertIn("generativelanguage", url)
        self.assertIn("max_tokens", payload)
        self.assertNotIn("max_completion_tokens", payload)
        sig = payload["messages"][1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"]
        self.assertEqual(sig, "skip_thought_signature_validator")
        c.chat([{"role": "user", "content": "b"}])               # primary is in cooldown: goes straight to the backup
        self.assertEqual(len(sent), 3)
        self.assertIn("generativelanguage", sent[2][0])

    def test_groq_never_receives_gemini_extras(self):
        opener, sent = self.make([self.OK])
        c = GroqClient("m", "gsk_x", opener=opener)
        msgs = [{"role": "user", "content": "a"},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "extra_content": {"google": {}},
                                                                     "function": {"name": "t", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "1", "content": "OK"}]
        c.chat(msgs)
        self.assertNotIn("extra_content", sent[0][1]["messages"][1]["tool_calls"][0])

    def test_tool_call_garble_is_not_a_reason_to_switch(self):
        opener, sent = self.make([http_error(400, '{"error":"tool_use_failed"}')])
        backup = GroqClient("b", "k", opener=opener, provider="gemini", key_name="gemini")
        c = GroqClient("m", "gsk_x", opener=opener, retries=1, backups=[backup])
        with self.assertRaises(LLMError) as ctx:
            c.chat([{"role": "user", "content": "a"}])
        self.assertEqual(ctx.exception.code, 400)
        self.assertEqual(len(sent), 1)

    def test_everything_down_raises_a_clear_error_and_local_needs_no_key(self):
        opener, sent = self.make([urllib.error.URLError("offline"), urllib.error.URLError("offline")])
        local = GroqClient("q", url="http://localhost:11434/v1/chat/completions", provider="local", key_name=None,
                           opener=opener, sleep=lambda s: None, retries=1)
        c = GroqClient("m", "gsk_x", opener=opener, sleep=lambda s: None, retries=1, backups=[local])
        with self.assertRaises(LLMError):
            c.chat([{"role": "user", "content": "a"}])
        self.assertEqual(len(sent), 2)

    def test_build_client_reads_config(self):
        client = build_client(cfg())
        self.assertEqual([b.provider for b in client.backups], ["gemini", "local"])
        self.assertEqual(client.fallback_models, ["openai/gpt-oss-20b"])
        self.assertEqual(client.retries, 2)

    def test_vision_call_stays_on_primary(self):
        opener, sent = self.make([http_error(429)])
        backup = GroqClient("b", "k", opener=opener, provider="gemini", key_name="gemini")
        c = GroqClient("m", "gsk_x", opener=opener, sleep=lambda s: None, retries=1, backups=[backup])
        with self.assertRaises(LLMError):
            c.chat([{"role": "user", "content": "a"}], model="vision-model")
        self.assertEqual(len(sent), 1)


class SttFallbackTests(unittest.TestCase):
    def test_cloud_failure_uses_offline_model_when_installed(self):
        from voice import stt
        c = {"voice": {"stt_engine": "cloud", "stt_model": "m"}, "general": {"language": "en"}}
        with mock.patch.object(stt, "_transcribe_cloud", side_effect=stt.SttError("Could not reach Groq. Check your internet connection.")), \
             mock.patch.object(stt, "offline_available", return_value=True), \
             mock.patch.object(stt, "_transcribe_offline", return_value="hello"):
            self.assertEqual(stt.transcribe(b"x", c), "hello")

    def test_wrong_key_does_not_silently_switch(self):
        from voice import stt
        c = {"voice": {"stt_engine": "cloud", "stt_model": "m"}, "general": {"language": "en"}}
        with mock.patch.object(stt, "_transcribe_cloud", side_effect=stt.SttError("Groq rejected the API key.")), \
             mock.patch.object(stt, "offline_available", return_value=True):
            with self.assertRaises(stt.SttError):
                stt.transcribe(b"x", c)


if __name__ == "__main__":
    unittest.main()
