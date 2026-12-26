"""A provider that writes its answer word by word over HTTPS (Fireworks AI). The server is pretended, on this PC: nothing is sent anywhere."""

import json
import sys
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ffdesk import brain, plan
from ffdrive import cloud
from ffdrive.cloud import Client, CloudError, Kept

MODEL = cloud.RECOMMENDED["fireworks"]


def piece(text=None, thought=None, end=None, **more):
    delta = {key: value for key, value in (("content", text), ("reasoning_content", thought)) if value is not None}
    return dict(object="chat.completion.chunk", choices=[dict(index=0, delta=delta, finish_reason=end)], **more)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Answer)
        self.asked, self.lines, self.pieces, self.pause = [], set(), [], 0
        self.status, self.done = 200, True
        self.stalls, self.late = (
            [],
            [],
        )  # seconds that a question waits before its answer begins, and behind the greeting
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, *_):
        pass  # after an error the other side hangs up, and that is right


class Answer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_POST(self):
        s = self.server
        s.lines.add(self.client_address)
        s.asked.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        time.sleep(s.stalls.pop(0) if s.stalls else 0)
        if s.status != 200:
            self.send_response(s.status)
            self.send_header("Content-Length", "2")
            self.end_headers()
            return self.wfile.write(b"{}")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def put(data):
            self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
            self.wfile.flush()

        put(b": they may greet first\n\n")
        time.sleep(s.late.pop(0) if s.late else 0)
        for one in s.pieces:
            put(b"data: " + json.dumps(one).encode() + b"\n\n")
            time.sleep(s.pause)
        if s.done:
            put(b"data: [DONE]\n\n")
        self.wfile.write(b"0\r\n\r\n")


class Words(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.line = Kept(lambda host: HTTPConnection("127.0.0.1", self.server.server_port, timeout=5))
        self.addCleanup(self.line.close)
        self.heard = []
        self.line.hear = self.heard.append

    def ask(self, **how):
        return Client("fireworks", transport=self.line, vault=lambda *_: "a-pretended-key").generate(
            MODEL, "the guide", "the screen", **how
        )

    def test_the_answer_is_heard_while_it_is_written(self):
        self.server.pieces = [
            piece(thought="hm"),
            piece("now: Opening\n"),
            piece("click #3"),
            piece(end="stop"),
            dict(
                choices=[],
                usage=dict(prompt_tokens=900, completion_tokens=7, prompt_tokens_details=dict(cached_tokens=800)),
            ),
        ]
        answer, used = self.ask()
        self.assertEqual(answer, "now: Opening\nclick #3")
        self.assertEqual(used, dict(input=900, output=7, cached=800))
        self.assertEqual(
            self.heard,
            ["", "now: Opening\n", "now: Opening\nclick #3", "now: Opening\nclick #3\n"],
            "a thought is a sign of life, and the last line is over as soon as the answer is",
        )

    def test_the_usage_may_come_with_the_last_piece(self):
        self.server.pieces = [piece("done: ok"), piece(end="stop", usage=dict(prompt_tokens=5, completion_tokens=2))]
        self.assertEqual(self.ask(), ("done: ok", dict(input=5, output=2)))

    def test_what_is_asked(self):
        self.server.pieces = [piece("ok", end="stop")]
        for effort, sent in ((None, "none"), ("none", "none"), ("low", "none"), ("medium", "low"), ("high", "high")):
            self.ask(effort=effort, history=[("user", "before"), ("assistant", "click #1")])
            path, body = self.server.asked[-1]
            self.assertEqual(
                (path, body["reasoning_effort"], body["stream"]), ("/inference/v1/chat/completions", sent, True)
            )
            self.assertEqual([one["role"] for one in body["messages"]], ["system", "user", "assistant", "user"])
        self.assertGreaterEqual(body["max_tokens"], 32000, "thinking counts too, and this one thinks at length")
        self.assertEqual(
            len({body["prompt_cache_key"] for _, body in self.server.asked}),
            1,
            "the same guide goes where it is known already",
        )
        self.assertEqual(len(self.server.lines), 1, "one line for all questions")

    def test_without_a_listener_it_is_the_same_answer(self):
        self.line.hear = None
        self.server.pieces = [piece("o"), piece("k", end="stop")]
        self.assertEqual(self.ask()[0], "ok")

    def test_a_question_that_got_stuck_is_asked_again(self):
        """26 December 2026: three of 939 never got an answer, and the user waited for up to thirteen seconds."""
        self.line.SILENT = 0.3
        self.server.pieces = [piece("click #3", end="stop")]
        for stuck in ("stalls", "late"):
            self.server.asked.clear()
            setattr(self.server, stuck, [1.5])
            began = time.monotonic()
            self.assertEqual(self.ask()[0], "click #3", stuck)
            self.assertLess(time.monotonic() - began, 1.2)
            self.assertEqual(len(self.server.asked), 2)

    def test_who_thinks_at_length_is_not_disturbed(self):
        self.line.SILENT = 0.3
        self.server.pieces, self.server.pause = [piece(thought="hm"), piece("done: ok", end="stop")], 0.6
        self.assertEqual(self.ask()[0], "done: ok")
        self.assertEqual(len(self.server.asked), 1)

    def test_twice_stuck_is_told(self):
        self.line.SILENT = 0.2
        self.line.connect = lambda host: HTTPConnection("127.0.0.1", self.server.server_port, timeout=0.5)
        self.server.stalls = [1.2, 1.2]
        with self.assertRaises(CloudError) as caught:
            self.ask()
        self.assertEqual(caught.exception.code, "timeout")

    def test_an_answer_that_was_cut_off_is_none(self):
        self.server.pieces, self.server.done = [piece("click #")], False
        with self.assertRaises(CloudError):
            self.ask()
        self.server.pieces, self.server.done = [piece("click #"), piece(end="length")], True
        with self.assertRaises(CloudError) as caught:
            self.ask()
        self.assertEqual(caught.exception.code, "empty_answer")

    def test_errors(self):
        self.server.status = 401
        with self.assertRaises(CloudError) as caught:
            self.ask()
        self.assertEqual(caught.exception.code, "no_access")
        self.server.status, self.server.pieces = 200, [piece("a"), dict(error=dict(message="secret words", code=500))]
        with self.assertRaises(CloudError) as caught:
            self.ask()
        self.assertNotIn("secret", str(caught.exception))
        self.server.pieces = [piece("ok", end="stop")]
        self.assertEqual(self.ask()[0], "ok", "the next question works again")

    def test_an_empty_account_is_told_as_that(self):
        self.server.status = 402
        with self.assertRaises(CloudError) as caught:
            self.ask()
        self.assertEqual(caught.exception.code, "no_credit")
        self.assertIn("credit", plan.trouble(caught.exception))

    def test_the_whole_way_from_the_desk(self):
        """A slow answer is not asked for a second time while it is being written, and a model of another provider does not read the pages."""
        desk = NS(
            s=dict(
                cloud_provider="fireworks",
                cloud_models=dict(fireworks=MODEL),
                cloud_endpoints={},
                reader="a-model-elsewhere",
            ),
            plan=NS(eyes=True),
        )
        model, parts = plan.Model(desk), []
        self.server.pause, self.server.pieces = (
            0.15,
            [
                piece(thought="hm"),
                piece(thought="hm"),
                piece(thought="hm"),
                piece("click #3\n"),
                piece("click #4", end="stop"),
            ],
        )
        for use in ("act", "read"):
            model.lines[use].append(Kept(lambda host: HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)))
        hangs, vault = dict(plan.HANGS), Client.__init__.__kwdefaults__["vault"]
        self.addCleanup(lambda: (plan.HANGS.update(hangs), Client.__init__.__kwdefaults__.update(vault=vault)))
        plan.HANGS.update(low=0.3)
        Client.__init__.__kwdefaults__.update(vault=lambda *_: "a-pretended-key")
        answer, used = model.ask("guide", "screen", "act", effort="low", hands=True, part=parts.append)
        self.assertEqual((answer, used["requests"], len(self.server.asked)), ("click #3\nclick #4", 1, 1))
        self.assertEqual(parts, ["click #3\n", "click #3\nclick #4", "click #3\nclick #4\n"])
        model.read("guide", "a long page")
        self.assertEqual(self.server.asked[-1][1]["model"], MODEL)


class Key(unittest.TestCase):
    def test_a_key_in_a_file_beside_the_program(self):
        with tempfile.TemporaryDirectory() as place:
            file = Path(place) / ".env.local"
            with patch.object(cloud, "KEYS", file):
                self.assertIsNone(cloud.key_in_file("fireworks"), "there is no such file")
                for line in (
                    "FIREWORKS_API: fw_abc123",
                    'export FIREWORKS_API_KEY="fw_abc123"',
                    "OTHER_KEY=x\nfireworks_api_key = fw_abc123\n",
                ):
                    file.write_text(line, "utf-8")
                    self.assertEqual(cloud.key_in_file("fireworks"), "fw_abc123")
                    self.assertIsNone(cloud.key_in_file("groq"), "each provider gets its own key only")
                file.write_text("FIREWORKS_API_KEY=\n# FIREWORKS_API_KEY=old", "utf-8")
                self.assertIsNone(cloud.key_in_file("fireworks"))
                file.write_text("MISTRAL_API_KEY=from-the-file", "utf-8")
                base = "https://nobody-has-this.example"
                self.assertEqual(cloud.credential("mistral", base), "from-the-file")
                self.assertIsNone(cloud.credential("mistral", base, "saved"), "it is not saved in Windows")

    def test_a_line_of_an_env_file_is_a_key_too(self):
        for text in (
            "fw_abc123",
            "FIREWORKS_API_KEY=fw_abc123",
            ' export FIREWORKS_API_KEY = "fw_abc123" ',
            "FIREWORKS_API_KEY='fw_abc123'\n",
            "FIREWORKS_API: fw_abc123",
        ):
            self.assertEqual(brain.only_key(text), "fw_abc123")
        for key in ("sk-Ab=cd==", "QUJDRA==", "ABC=DEF"):
            self.assertEqual(brain.only_key(key), key, "a key may have such a sign itself")


if __name__ == "__main__":
    unittest.main()
