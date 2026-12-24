"""Synthetic cloud regression suite. No external connections or desktop input."""
import json
import asyncio
import base64
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ffdrive.cloud import Client, CloudConnectionError, CloudError, endpoint, exchange, permits_text
from ffdrive.cloud_worker import request
from ffdrive.gemini_live import MODEL, conversation


class CloudTests(unittest.TestCase):
    def test_gemini_live_audio_and_transcription(self):
        sent = []
        raw_audio = b"\x00\x00" * 40
        frames = [
            {"setupComplete": {}},
            {"serverContent": {"inputTranscription": {"text": "Two plus two?"},
                               "outputTranscription": {"text": "Four."},
                               "modelTurn": {"parts": [{"inlineData": {
                                   "mimeType": "audio/pcm;rate=24000",
                                   "data": base64.b64encode(raw_audio).decode()}}]}}},
            {"serverContent": {"turnComplete": True}, "usageMetadata": {"promptTokenCount": 12}},
        ]

        class Session:
            def __init__(self):
                self.frames = iter(frames)

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                pass

            async def send(self, data):
                sent.append(json.loads(data))

            async def recv(self):
                return json.dumps(next(self.frames))

        def connect(uri):
            self.assertTrue(uri.startswith("wss://generativelanguage.googleapis.com/ws/"))
            self.assertTrue(uri.endswith("?key=fake%2Bkey"))
            return Session()

        for transcription in (False, True):
            sent.clear()
            result = asyncio.run(conversation(b"\x00" * 3200, connect, "fake+key", transcribe_only=transcription))
            self.assertEqual(sent[0]["setup"]["model"], "models/" + MODEL)
            self.assertEqual(sent[1], {"realtimeInput": {"activityStart": {}}})
            self.assertEqual(sent[-1], {"realtimeInput": {"activityEnd": {}}})
            self.assertEqual(result["transcript"], "Two plus two?")
            self.assertEqual(result["answer"], "Four.")
            self.assertEqual(base64.b64decode(result["audio"]), b"" if transcription else raw_audio)
            self.assertEqual(result["usage"], {"input": 12})

    def test_protocols_and_usage(self):
        fixtures = {
            "openai": ("/responses", "Authorization", {
                "status": "completed", "output": [{"type": "message", "content": [
                    {"type": "output_text", "text": "ok"}]}], "usage": {"input_tokens": 5}}),
            "anthropic": ("/messages", "x-api-key", {"stop_reason": "end_turn", "content": [
                {"type": "text", "text": "ok"}], "usage": {"input_tokens": 5}}),
            "gemini": ("/models/example:generateContent", "x-goog-api-key", {
                "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}],
                "usageMetadata": {"promptTokenCount": 5}}),
            "xai": ("/chat/completions", "Authorization", {
                "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 5}}),
            "cohere": ("/v2/chat", "Authorization", {"finish_reason": "COMPLETE",
                "message": {"content": [{"type": "text", "text": "ok"}]},
                "usage": {"tokens": {"input_tokens": 5}}}),
        }
        for provider, (expected_path, header, fixture) in fixtures.items():
            with self.subTest(provider=provider):
                def transport(base, path, headers, body):
                    self.assertEqual(path, expected_path)
                    self.assertEqual(base, endpoint(provider))
                    self.assertEqual(headers[header].removeprefix("Bearer "), "fixture-only")
                    self.assertIn("Synthetic question", json.dumps(body))
                    return fixture

                client = Client(provider, transport=transport, vault=lambda *_: "fixture-only")
                self.assertEqual(client.generate("example", "Test instruction", "Synthetic question"),
                                 ("ok", {"input": 5}))

    def test_discovery(self):
        calls = []
        def transport(base, path, headers, body):
            calls.append(path)
            if len(calls) == 1:
                return {"models": [{"name": "models/embedding", "supportedGenerationMethods": ["embedContent"]}],
                        "nextPageToken": "a&b"}
            return {"models": [{"name": "models/example", "supportedGenerationMethods": ["generateContent"],
                                "inputTokenLimit": 10000}]}
        client = Client("gemini", transport=transport, vault=lambda *_: "fixture-only")
        self.assertEqual(client.models(), [{"id": "example", "context": 10000, "vision": None, "pricing": None}])
        self.assertEqual(calls, ["/models", "/models?pageToken=a%26b"])

    def test_only_catalog_retries_transport_errors(self):
        requests = []

        def transport(base, path, headers, body):
            requests.append(path)
            if len(requests) == 1 or body is not None:
                raise CloudConnectionError("Temporary connection error.")
            return {"data": [{"id": "example"}]}

        client = Client("openai", transport=transport, vault=lambda *_: "synthetic-only")
        self.assertEqual(client.models()[0]["id"], "example")
        with self.assertRaises(CloudConnectionError):
            client.generate("example", "test", "test")
        self.assertEqual(requests, ["/models", "/models", "/responses"])

    def test_endpoint_and_key_scope(self):
        for url in ("http://example.org", "https://user:pass@example.org", "https://site.invalid/?query=1",
                    "https://example.org/a/../b", "https://example.org/a#b", "https://example.org/%2F"):
            with self.subTest(url=url), self.assertRaises(CloudError):
                endpoint("custom", url)
        self.assertEqual(endpoint("openai", "https://other.example/v1"), "https://api.openai.com/v1")
        self.assertEqual(endpoint("custom", "https://EXAMPLE.org:443/v1/"), "https://example.org/v1")
        vault = {("custom", "https://example.org/v1"): "synthetic-secret"}
        with self.assertRaisesRegex(CloudError, "Save an API key"):
            Client("custom", "https://other.example/v1", vault=lambda *k: vault.get(k),
                   transport=lambda *_: self.fail("network reached")).models()
        with self.assertRaisesRegex(CloudError, "credential material"):
            Client("custom", "https://example.org/v1", vault=lambda *k: vault.get(k),
                   transport=lambda *_: {"data": [{"id": "synthetic-secret"}]}).models()

    def test_protected_text_is_blocked_before_network(self):
        for text in ("My api key is foo", "Use 123456 to continue", "card 4111 1111 1111 1111"):
            self.assertFalse(permits_text(text))
        for text in ("What is two plus two?", "Show the payment details"):
            self.assertTrue(permits_text(text))
        with patch("ffdrive.cloud_worker.Client.generate", side_effect=AssertionError("network reached")):
            with self.assertRaises(CloudError):
                request({"kind": "answer", "provider": "gemini", "model": "example", "text": "My password is sample."})

    def test_gemini_drive_image_payload(self):
        jpeg = b"\xff\xd8fixture"

        def transport(base, path, headers, body):
            self.assertEqual(path, "/models/gemini-helium:generateContent")
            self.assertEqual(body["contents"][0]["parts"][0]["text"], "Navigate to the fixture folder.")
            inline = body["contents"][0]["parts"][1]["inlineData"]
            self.assertEqual(inline["mimeType"], "image/jpeg")
            self.assertEqual(base64.b64decode(inline["data"]), jpeg)
            self.assertNotIn("local", base)
            return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "press #1"}]}}]}

        client = Client("gemini", transport=transport, vault=lambda *_: "fixture-key")
        self.assertEqual(client.generate("gemini-helium", "Use Drive commands.", "Navigate to the fixture folder.",
                                         jpeg=jpeg)[0], "press #1")

    def test_attachment_is_one_window_only(self):
        from ffdrive import parity,cloud_drive
        from types import SimpleNamespace
        from PIL import Image
        win=SimpleNamespace(hwnd=99,pid=41,exe="sample.exe",title="Synthetic",rect=(0,0,80,60))
        job=dict(kind="window",ticket=cloud_drive.window_ticket(win),provider="gemini",
                 model="gemini-helium",text="Describe the 2026 report")
        with (patch.object(parity.wu,"info",return_value=win), patch.object(parity.wu,"protected_reason",return_value=None),
              patch.object(parity.wu,"input_desktop",return_value="Default"), patch.object(parity,"Capture") as capture,
              patch.object(parity,"scan",return_value=[]), patch.object(Client,"generate",return_value=("Fixture",{})) as send):
            target=capture.return_value
            target.bound.return_value=win
            target.image.return_value=Image.new("RGB",(80,60),"green")
            target.fields=[]
            self.assertEqual(request(job)["answer"],"Fixture")
            self.assertTrue(send.call_args.kwargs["jpeg"].startswith(b"\xff\xd8"))
            target.fields=[(1,1,50,50)]
            with self.assertRaises(CloudError):
                request(job)
            win.title="Replaced"
            with self.assertRaises(CloudError):
                request(job)
            send.assert_called_once()

    def test_incomplete_response_is_rejected(self):
        client = Client("openai", transport=lambda *_: {"status": "incomplete", "output": []},
                        vault=lambda *_: "fixture-only")
        with self.assertRaisesRegex(CloudError, "no usable answer"):
            client.generate("example", "test", "test")

    def test_transport_status_and_redirect_on_loopback(self):
        called = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                called.append(self.path)
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/must-not-follow")
                elif self.path == "/ok":
                    self.send_response(200)
                else:
                    self.send_response(int(self.path.strip("/")))
                self.end_headers()
                self.wfile.write(b'{"data": []}' if self.path == "/ok" else b'synthetic secret error body')

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                headers = {"Authorization": "Bearer synthetic-fixture"}
                self.assertEqual(exchange(base, "/ok", headers), {"data": []})
                for path, message in (("/redirect", "redirect blocked"), ("/401", "access to the planner is gone"),
                                      ("/429", "rate limit")):
                    with self.subTest(path=path), self.assertRaisesRegex(CloudError, message):
                        exchange(base, path, headers)
                self.assertEqual(called, ["/ok", "/redirect", "/401", "/429"])
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
