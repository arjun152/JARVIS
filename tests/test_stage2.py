import io
import json
import struct
import unittest
import urllib.error
import wave
from unittest import mock

from core import config
from voice import stt, tts
from voice.recorder import Clip, parse_device


def make_clip(values, rate=16000):
    return Clip(struct.pack(f"<{len(values)}h", *values), rate)


class ClipTests(unittest.TestCase):
    def test_duration_and_peak(self):
        clip = make_clip([0, 1000, -2000, 500] * 4000)
        self.assertAlmostEqual(clip.duration, 1.0)
        self.assertEqual(clip.peak, 2000)

    def test_wav_roundtrip(self):
        clip = make_clip([100, -100] * 8000)
        with wave.open(io.BytesIO(clip.to_wav())) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 16000))
            self.assertEqual(wav.getnframes(), 16000)

    def test_problem_detection(self):
        self.assertIn("too short", make_clip([5000] * 1000).problem())
        self.assertIn("silence", make_clip([10] * 16000).problem())
        self.assertIsNone(make_clip([5000, -5000] * 8000).problem())

    def test_levels_are_normalised(self):
        levels = make_clip([16384] * 16000).levels()
        self.assertEqual(len(levels), 4)
        self.assertAlmostEqual(levels[0], 0.5)

    def test_empty_clip(self):
        self.assertEqual(make_clip([]).peak, 0)


class DeviceTests(unittest.TestCase):
    def test_parse(self):
        self.assertIsNone(parse_device(""))
        self.assertEqual(parse_device("3"), 3)
        self.assertEqual(parse_device("Realtek"), "Realtek")


class MultipartTests(unittest.TestCase):
    def test_structure(self):
        body, ctype = stt.build_multipart({"model": "m"}, "file", "a.wav", b"\x00\x01", "audio/wav")
        boundary = ctype.split("boundary=")[1].encode()
        self.assertIn(b'name="model"\r\n\r\nm', body)
        self.assertIn(b'filename="a.wav"', body)
        self.assertIn(b"\x00\x01", body)
        self.assertTrue(body.endswith(b"--" + boundary + b"--\r\n"))


class SttTests(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load(config.paths.Path(__import__("tempfile").mkdtemp()) / "c.json")
        patcher = mock.patch("voice.stt.secrets.get_key", return_value="gsk_test")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _response(self, payload):
        resp = mock.MagicMock()
        resp.read.return_value = json.dumps(payload).encode()
        resp.__enter__.return_value = resp
        return resp

    def test_success(self):
        with mock.patch("urllib.request.urlopen", return_value=self._response({"text": " hello there "})):
            self.assertEqual(stt.transcribe(b"x", self.cfg), "hello there")

    def test_retries_then_succeeds(self):
        effects = [urllib.error.URLError("down"), self._response({"text": "ok"})]
        with mock.patch("urllib.request.urlopen", side_effect=effects):
            self.assertEqual(stt.transcribe(b"x", self.cfg, sleep=lambda s: None), "ok")

    def test_gives_up_after_three(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(stt.SttError):
                stt.transcribe(b"x", self.cfg, sleep=lambda s: None)

    def test_bad_key(self):
        err = urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO(b"{}"))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(stt.SttError) as ctx:
                stt.transcribe(b"x", self.cfg)
        self.assertIn("rejected", str(ctx.exception))

    def test_offline_not_built(self):
        self.cfg["voice"]["stt_engine"] = "offline"
        with self.assertRaises(stt.SttError):
            stt.transcribe(b"x", self.cfg)


class TtsTests(unittest.TestCase):
    def test_command_has_no_text_in_it(self):
        cmd = tts.build_sapi_command()
        self.assertIn("$env:" + tts.SAPI_TEXT_VAR, cmd[-1])
        self.assertIn("$s.Rate = 2;", cmd[-1])

    def test_spoken_text_goes_through_the_environment_only(self):
        engine = tts.VoiceEngine.__new__(tts.VoiceEngine)      # skip audio setup; only the fallback is tested
        engine.monitor = mock.Mock()
        nasty = "it\u2019s fine'; calc; '"
        with mock.patch("voice.tts.subprocess.run") as run:
            engine._fallback_sapi(nasty)
        cmd = run.call_args.args[0]
        self.assertNotIn("calc", " ".join(cmd))
        self.assertEqual(run.call_args.kwargs["env"][tts.SAPI_TEXT_VAR], nasty)


class ConfigTests(unittest.TestCase):
    def _load(self, data):
        import tempfile
        from pathlib import Path
        path = Path(tempfile.mkdtemp()) / "c.json"
        path.write_text(json.dumps(data))
        return config.load(path)

    def test_old_config_gets_new_defaults(self):
        cfg = self._load({"general": {"assistant_name": "X"}})
        self.assertEqual(cfg["voice"]["stt_engine"], "cloud")
        self.assertEqual(cfg["voice"]["input_device"], "")

    def test_bad_values_rejected(self):
        with self.assertRaises(ValueError):
            self._load({"voice": {"tts_rate": 99}})
        with self.assertRaises(ValueError):
            self._load({"voice": {"stt_engine": "magic"}})


if __name__ == "__main__":
    unittest.main()
