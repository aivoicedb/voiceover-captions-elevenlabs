import base64
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import voiceover as v

SCRIPT = "You won't believe this. It costs nothing at all today."


def timing(text, step=0.1):
    return {"characters": list(text), "character_start_times_seconds": [round(i * step, 3) for i in range(len(text))],
            "character_end_times_seconds": [round((i + 1) * step, 3) for i in range(len(text))]}


class Web(BaseHTTPRequestHandler):
    calls, script, alignment = [], [], True

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.calls.append((self.path, self.headers["xi-api-key"], body))
        status = self.script.pop(0) if self.script else 200
        data = {"detail": {"code": "paid_plan_required"}}
        if status == 200:
            data = {"audio_base64": base64.b64encode(f"mp3 {len(self.calls)}".encode()).decode(),
                    "alignment": timing(body["text"]) if Web.alignment else None}
        data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("character-cost", str(2 * len(body["text"])))
        if status == 302:
            self.send_header("Location", "/other")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.calls.append(("GET", self.headers["xi-api-key"], None))
        self.send_error(404)

    def log_message(self, *args):
        pass


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.out = self.dir / "out"
        server = HTTPServer(("127.0.0.1", 0), Web)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Web.calls, Web.script, Web.alignment = [], [], True
        patch = unittest.mock.patch.dict(os.environ, ELEVENLABS_BASE_URL=f"http://127.0.0.1:{server.server_port}",
                                         ELEVENLABS_API_KEY="k", VOICEOVER_WAIT="0", no_proxy="127.0.0.1")
        patch.start()
        self.addCleanup(patch.stop)

    def go(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = v.main([*args, "--out", str(self.out)])
        return code, out.getvalue(), err.getvalue()

    def file(self, text=SCRIPT, name="hook.txt"):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def made(self, ending):
        return sorted(self.out.glob("*" + ending))

    def test_plan_sends_nothing(self):
        code, out, _ = self.go(self.file())
        self.assertEqual((code, Web.calls, self.out.exists()), (0, [], False))
        self.assertIn(f"To record: {len(SCRIPT)} characters", out)
        self.assertIn("2x credits", out)
        self.assertNotIn("2x credits", self.go(self.file(), "--voice", "Miles")[1])

    def test_makes_audio_captions_and_word_times(self):
        code, out, _ = self.go(self.file(), "--make", "--yes")
        self.assertEqual(code, 0)
        path, key, body = Web.calls[0]
        self.assertEqual(path, "/v1/text-to-speech/apOzcbHULxCnvWfHPd41/with-timestamps?output_format=mp3_44100_128")
        self.assertEqual((key, body), ("k", {"text": SCRIPT, "model_id": "eleven_v4"}))
        self.assertEqual(self.made(".mp3")[0].read_bytes(), b"mp3 1")
        self.assertEqual(self.made(".srt")[0].read_bytes().decode(),
                         "1\n00:00:00,000 --> 00:00:02,400\nYou won't believe this.\n\n"
                         "2\n00:00:02,400 --> 00:00:04,400\nIt costs nothing at\n\n"
                         "3\n00:00:04,400 --> 00:00:05,400\nall today.\n")
        self.assertEqual(json.loads(self.made(".json")[0].read_text(encoding="utf-8"))[1], {"text": "won't", "start": 0.4, "end": 0.9, "space": True})
        self.assertIn(f"cost of {2 * len(SCRIPT)} characters", out)

    def test_same_script_is_paid_for_once(self):
        path = self.file()
        self.go(path, "--make", "--yes")
        before = self.made(".srt")[0].read_text(encoding="utf-8")
        code, out, _ = self.go(path, "--make", "--words", "1")
        self.assertEqual((code, len(Web.calls)), (0, 1))
        self.assertIn("already recorded", out)
        self.assertNotEqual(self.made(".srt")[0].read_text(encoding="utf-8"), before)
        self.made(".json")[0].unlink()
        code, out, _ = self.go(path, "--make", "--yes")
        self.assertEqual((code, len(Web.calls)), (0, 1))
        self.assertIn("missing or damaged", out)
        self.go(path, "--make", "--yes", "--take", "2")
        self.go(path, "--make", "--yes", "--voice", "marcus")
        self.go(path, "--make", "--yes", "--model", "eleven_v3")
        self.assertEqual(Web.calls[-1][2]["model_id"], "eleven_v3")
        self.go(path, "--make", "--yes", "--voice", "SomeOtherVoice")
        self.assertIn("/SomeOtherVoice/", Web.calls[-1][0])
        self.go(self.file(SCRIPT + " More."), "--make", "--yes")
        self.assertEqual((len(Web.calls), len(self.made(".mp3"))), (6, 6))

    def test_asks_before_spending(self):
        with unittest.mock.patch("builtins.input", return_value="y") as ask:
            self.assertEqual(self.go(self.file(), "--make")[0], 1)
        self.assertIn("at 2x", ask.call_args[0][0])
        with unittest.mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(self.go(self.file(), "--make")[0], 1)
        self.assertEqual(Web.calls, [])
        with unittest.mock.patch("builtins.input", return_value="yes") as ask:
            self.assertEqual(self.go(self.file(), "--make", "--voice", "miles")[0], 0)
        self.assertNotIn("at 2x", ask.call_args[0][0])
        self.assertEqual(len(Web.calls), 1)

    def test_failed_run_keeps_finished_scripts(self):
        Web.script = [429, 200, 402, 500]
        files = [self.file(), self.file("Second one.", "b.txt")]
        code, _, err = self.go(*files, "--make", "--yes")
        self.assertEqual(code, 2)
        self.assertIn("paid ElevenLabs plan", err)
        self.assertEqual(self.go(*files, "--make", "--yes")[0], 2)
        self.assertEqual(len(Web.calls), 4)
        self.assertEqual(self.go(*files, "--make", "--yes")[0], 0)
        self.assertEqual([call[2]["text"] for call in Web.calls], [SCRIPT, SCRIPT] + ["Second one."] * 3)

    def test_key_does_not_follow_a_redirect(self):
        Web.script = [302]
        self.assertEqual(self.go(self.file(), "--make", "--yes")[0], 2)
        self.assertEqual(len(Web.calls), 1)

    def test_audio_is_kept_without_timing(self):
        Web.alignment = False
        code, out, _ = self.go(self.file(), "--make", "--yes")
        self.assertEqual((code, len(self.made(".mp3")), self.made(".srt")), (0, 1, []))
        self.assertIn("has no captions", out)

    def test_bad_input(self):
        for args, message in [
            ((self.file("...", "dots.txt"),), "no words"),
            ((self.file("a" * 5001, "long.txt"),), "5,001 characters"),
            ((str(self.dir / "missing.txt"),), "Can't read"),
            ((self.file(), "--words", "0"), "1 or more"),
        ]:
            code, _, err = self.go(*args)
            self.assertEqual(code, 2)
            self.assertIn(message, err)
        os.environ["ELEVENLABS_API_KEY"] = ""
        self.assertIn("Set ELEVENLABS_API_KEY", self.go(self.file(), "--make", "--yes")[2])
        with unittest.mock.patch.object(os, "environ", {**os.environ, "ELEVENLABS_API_KEY": "bad\nkey"}):
            self.assertIn("line break", self.go(self.file(), "--make", "--yes")[2])
        self.assertEqual(Web.calls, [])


class Captions(unittest.TestCase):
    def texts(self, text, most=4, **options):
        return [caption[2] for caption in v.captions(v.find_words(timing(text)), most, **options)]

    def test_tags_are_left_out(self):
        self.assertEqual(self.texts("[laughs] Oh no. [very\nsad]Bye."), ["Oh no.", "Bye."])

    def test_long_words_make_short_captions(self):
        self.assertEqual(self.texts("Extraordinarily uncharacteristic behaviour here", 9), ["Extraordinarily uncharacteristic", "behaviour here"])

    def test_chinese_and_japanese_have_no_added_spaces(self):
        self.assertEqual(self.texts("今日は雨。 傘を持つ", 5), ["今日は雨。", "傘を持つ"])
        self.assertEqual(self.texts("今日は雨。「傘を持つ」", 5), ["今日は雨。", "「傘を持つ」"])
        self.assertEqual(self.texts("「傘を持つ。」次の文", 5), ["「傘を持つ。」", "次の文"])
        self.assertEqual(self.texts("使用 AI 工具", 9), ["使用 AI 工具"])

    def test_a_pause_starts_a_new_caption(self):
        words = [{"text": "Wait", "start": 0, "end": 0.4, "space": False}, {"text": "what", "start": 1.4, "end": 1.4, "space": True}]
        self.assertEqual(v.captions(words, 4), [(0, 0.4, "Wait"), (1.4, 1.45, "what")])

    def test_fast_captions_do_not_overlap(self):
        words = [{"text": "a", "start": 1.0, "end": 1.02, "space": False}, {"text": "cat", "start": 1.02, "end": 1.3, "space": True}]
        self.assertEqual(v.captions(words, 1), [(1.0, 1.02, "a"), (1.02, 1.3, "cat")])

    def test_quotes_after_a_sentence(self):
        self.assertEqual(self.texts('He said "go." Then left'), ['He said "go."', "Then left"])

    def test_clock(self):
        self.assertIn("01:01:01,235 --> 01:01:02,000", v.srt([(3661.2349, 3661.9996, "x")]))


if __name__ == "__main__":
    unittest.main()
