"""Free regression checks for the benchmark layer and the fixes it drove. No network, no input.

Run: app\\brain\\python\\python.exe -B tests\\benchmark\\test_offline.py
"""
import asyncio
import json
import os
import subprocess as sp
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ffdrive import bench, cloud, cloud_drive, router, window_actions, winutil  # noqa: E402

JPEG = b"\xff\xd8synthetic"
REPLY = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "click 500 500"}]}}],
         "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3}}


class Bench(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.folder = Path(self.dir.name)
        self.path = self.folder / "ledger.jsonl"
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(bench.ENV, None)
        bench._loaded.clear()

    def config(self, **changes):
        raw = dict(lane="planning", ledger=str(self.path), run="r1", case="011", seed=1, repeat=0, session="s",
                   max_calls=3, pids=[42], titles=["Field Lab"]) | changes
        file = self.folder / f"config{len(list(self.folder.glob('config*')))}.json"
        file.write_text(json.dumps(raw), "utf-8")
        os.environ[bench.ENV] = str(file)

    def client(self, transport=lambda *a: REPLY, provider="gemini"):
        self.seen = []
        return cloud.Client(provider, transport=transport, vault=lambda *a: "k" * 12,
                            observe=lambda stage, **f: self.seen.append((stage, f)))

    # -- ordinary use
    def test_ordinary_use_has_no_filter_and_no_counter(self):
        self.assertIsNone(bench.load())
        answer, usage = self.client().generate("gemini-helium", "s", "t", jpeg=JPEG)
        self.assertEqual((answer, usage["input"]), ("click 500 500", 7))
        self.client(lambda *a: {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": "ok"}]}]}, "openai").generate("gpt-6.1-terra", "s", "t")
        source = "".join((ROOT / "ffdrive" / f).read_text("utf-8") for f in ("host.py", "cloud.py", "router.py"))
        for leftover in ("Field Lab", "Freefall Lab", "Field test", "field-test", "Test call limit"):
            self.assertNotIn(leftover, source)

    # -- ledger
    def test_ledger_counts_concurrent_processes_once_each(self):
        bench.Ledger.create(self.path, 0, "test", 40)
        code = ("import sys;sys.path.insert(0,sys.argv[1]);from ffdrive.bench import *\n"
                "n=0\nfor i in range(10):\n try: Ledger(sys.argv[2]).reserve(run='x');n+=1\n except BenchError: pass\nprint(n)")
        workers = [sp.Popen([sys.executable, "-B", "-c", code, str(ROOT), str(self.path)], stdout=sp.PIPE, text=True)
                   for _ in range(6)]
        granted = sum(int(w.communicate(timeout=50)[0]) for w in workers)
        self.assertEqual(granted, 40)
        self.assertEqual(bench.Ledger(self.path).status()["remaining"], 0)

    def test_ledger_survives_restart_and_includes_prior_calls(self):
        bench.Ledger.create(self.path, 148, "prior")
        bench.Ledger(self.path).reserve()
        bench.Ledger(self.path).reserve()
        with self.assertRaises(bench.BenchError):
            bench.Ledger(self.path).reserve()
        with self.assertRaises(FileExistsError):
            bench.Ledger.create(self.path, 0, "reset")

    def test_missing_or_damaged_state_sends_nothing(self):
        sent = []
        self.config()
        for damage in (None, "", "{}\n", '{"kind":"open","limit":999,"prior":0}\n', '{"kind":"open","limit":9,"prior":0}\nnope\n'):
            if damage is not None:
                self.path.write_text(damage, "utf-8")
            with self.assertRaises(cloud.CloudError) as caught:
                self.client(lambda *a: sent.append(1)).generate("gemini-helium", "s", "t")
            self.assertEqual(caught.exception.code, "budget")
        os.environ[bench.ENV] = str(self.folder / "absent.json")
        with self.assertRaises(cloud.CloudError):
            self.client(lambda *a: sent.append(1)).generate("gemini-helium", "s", "t")
        self.assertEqual(sent, [])

    def test_failed_attempts_stay_counted_and_are_not_replayed(self):
        """Cases 086 and 088: timeout and rate limit."""
        bench.Ledger.create(self.path, 0, "test")
        self.config()
        for code, http in (("timeout", None), ("rate_limit", 429)):
            sent = []

            def fail(*a):
                sent.append(1)
                raise cloud.CloudError("x", code, http)
            with self.assertRaises(cloud.CloudError) as caught:
                self.client(fail).generate("gemini-helium", "s", "t")
            self.assertEqual((caught.exception.code, len(sent)), (code, 1))
            self.assertEqual(self.seen[-1][1]["code"], code)
        self.assertEqual(bench.Ledger(self.path).status()["used"], 2)

    def test_only_an_overload_refusal_is_repeated(self):
        """503 is retried a bounded number of times, each attempt counted; timeouts and stops are not."""
        from unittest import mock
        from ffdrive import cloud_drive
        bench.Ledger.create(self.path, 0, "test")
        self.config(max_calls=20)

        def run(errors, stopped=lambda: False):
            sent = []

            def transport(*a):
                sent.append(1)
                if errors:
                    code, http = errors.pop(0)
                    raise cloud.CloudError("x", code, http)
                return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "wait"}]}}]}
            provider = cloud_drive.CloudDriveProvider("gemini", "", "gemini-helium", lambda f: b"\xff\xd8x",
                                                      lambda: stopped(sent) if sent else False, lambda *a, **k: None,
                                                      client=self.client(transport))
            try:
                code = provider.answer("s", "t", None, "planning")[0]
            except cloud.CloudError as exc:
                code = exc.code
            return code, len(sent)
        busy, go = ("overloaded", 503), lambda sent: False
        with mock.patch.object(cloud_drive, "OVERLOAD_WAITS", (.01, .01)):
            self.assertEqual(run([busy], go), ("wait", 2))
            self.assertEqual(run([busy] * 5, go), ("overloaded", 3))
            self.assertEqual(run([("timeout", None)], go), ("timeout", 1))
            self.assertEqual(run([busy], lambda sent: True), ("stopped", 1))
            # An answer without any words is asked for once more, and only once.
            self.assertEqual(run([("empty_answer", 200)], go), ("wait", 2))
            self.assertEqual(run([("empty_answer", 200)] * 3, go), ("empty_answer", 2))
        self.assertEqual(bench.Ledger(self.path).status()["used"], 11)

    def test_quota_errors_are_explained(self):
        def body(quota, delay, value="20"):
            return json.dumps({"error": {"message": "secret text", "details": [
                {"violations": [{"quotaId": quota, "quotaValue": value}]}, {"retryDelay": delay}]}}).encode()
        text, code, _ = cloud.quota_message(body("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "70382s"))
        self.assertEqual((text, code), ("Today's free limit of 20 requests for this model is used up. It resets in about 20 hours.", "daily_quota"))
        text, code, _ = cloud.quota_message(body("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "31.5s"))
        self.assertEqual((text, code), ("Provider rate limit reached. Try again in 31 seconds.", "rate_limit"))
        groq = b'{"error": {"message": "Rate limit reached for tokens per %s (%s): Limit 1"}}'
        self.assertEqual(cloud.quota_message(groq % (b"minute", b"TPM"), "21.4")[1:], ("rate_limit", 22))
        self.assertEqual(cloud.quota_message(groq % (b"day", b"TPD"), "900")[1:], ("daily_quota", 901))
        for junk in (b"", b"[]", b"nope", b'{"error": 3}', b'{"error": {"details": [4]}}'):
            self.assertEqual(cloud.quota_message(junk)[1], "rate_limit")

    def test_groq_gets_a_square_picture_and_no_sampling(self):
        import base64, io
        from PIL import Image
        from ffdrive import cloud_drive
        wide = Image.new("RGB", (1000, 562), "white")
        data = io.BytesIO(); wide.save(data, "JPEG")
        bodies = []

        def transport(base, path, headers, body):
            bodies.append(body)
            return {"choices": [{"finish_reason": "stop", "message": {"content": "click 557 311"}}]}
        provider = cloud_drive.CloudDriveProvider("groq", "", "qwen/qwen3.8-27b", lambda f: data.getvalue(), lambda: False,
            lambda *a, **k: None, client=cloud.Client("groq", transport=transport, vault=lambda *a: "gsk_fixture_key"))
        self.assertEqual(provider.answer("s", "t", None, "planning")[0], "click 557 311")
        url = bodies[0]["messages"][1]["content"][1]["image_url"]["url"]
        sent = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))
        self.assertEqual(sent.size, (1000, 1000))
        self.assertGreater(sent.getpixel((500, 540))[0], 240)
        self.assertLess(sent.getpixel((500, 600))[0], 15)
        self.assertEqual((bodies[0]["temperature"], bodies[0]["reasoning_effort"]), (0, "none"))
        self.assertEqual(cloud.coordinate_space("gemini", "gemini-helium"), "norm1000")

    def test_foundry_reads_the_env_file_and_never_reveals_it(self):
        from unittest import mock
        from ffdrive import foundry
        env = self.folder / "project.env"
        env.write_text('AZURE_TENANT_ID="11111111-2222-3333-4444-555555555555"\nAZURE_CLIENT_ID=app\nAZURE_CLIENT_SECRET=hush=hush\n'
                       "AZURE_OPENAI_ENDPOINT=https://unit-test.openai.azure.com/\nAZURE_OPENAI_DEPLOYMENT_LUNA=luna-x\n", "utf-8")
        values = foundry.config(env)
        self.assertEqual((values["secret"], values["model"], values["base"]),
                         ("hush=hush", "luna-x", "https://unit-test.openai.azure.com/openai/v1"))
        sent = []

        def transport(base, path, headers, body):
            sent.append((base + path, headers, body))
            return {"choices": [{"finish_reason": "stop", "message": {"content": "wait"}}]}
        with mock.patch.object(foundry, "env_path", return_value=env), mock.patch.object(foundry, "token", return_value="short-lived"):
            cloud.Client("foundry", values["base"], transport=transport).generate("luna-x", "s", "t")
        url, headers, body = sent[0]
        self.assertEqual(url, "https://unit-test.openai.azure.com/openai/v1/chat/completions")
        self.assertEqual(headers, {"Authorization": "Bearer short-lived"})
        self.assertNotIn("max_tokens", body)
        env.write_text("AZURE_CLIENT_SECRET=hush=hush\n", "utf-8")
        with self.assertRaises(cloud.CloudError) as caught:
            foundry.config(env)
        self.assertIn("AZURE_TENANT_ID", caught.exception.detail)
        self.assertNotIn("hush", str(caught.exception) + caught.exception.detail)
        with self.assertRaises(cloud.CloudError):
            cloud.endpoint("foundry", "https://example.com/openai/v1")

    def test_openai_terra_request(self):
        sent = []

        def transport(base, path, headers, body):
            sent.append((base + path, body))
            return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "wait"}]}]}
        cloud.Client("openai", vault=lambda *a: "fixture", transport=transport).generate("gpt-6.1-terra", "s", "t", jpeg=b"\xff\xd8x")
        url, body = sent[0]
        self.assertEqual(url, "https://api.openai.com/v1/responses")
        self.assertEqual((body["reasoning"], body["max_output_tokens"], body["store"]), ({"effort": "low"}, 2000, False))
        self.assertEqual(cloud.coordinate_space("openai", "gpt-6.1-terra"), "pixels")

    def test_foundry_listening_sends_each_phrase_after_a_pause(self):
        from ffdrive import foundry_live as live
        loud, quiet = b"\x01" * live.FRAME, bytes(live.FRAME)

        class Detector:
            def reset(self): pass
            def speech(self, frame, active): return frame == loud

        def run(frames, transcribe=lambda pcm: {"transcript": "Open Paint"}):
            frames, events = iter(frames), []
            live.listen(lambda size: next(frames, b""), Detector(), transcribe, lambda kind, **f: events.append((kind, f.get("text"))))
            return events
        phrase = [quiet] * 5 + [loud] * 10 + [quiet] * live.PAUSE
        sizes = []
        events = run(phrase * 2, lambda pcm: sizes.append(len(pcm)) or {"transcript": "Open Paint"})
        self.assertEqual([t for k, t in events if k == "final"], ["Open Paint"] * 2)
        self.assertEqual(sizes, [(4 + 10 + 3) * live.FRAME] * 2)                      # lead-in and tail kept
        self.assertFalse([e for e in run([quiet] * 5 + [loud] * 2 + [quiet] * 9) if e[0] == "final"])      # a cough
        self.assertFalse([e for e in run([loud] * 6) if e[0] == "final"])             # mic closed mid-phrase
        self.assertFalse([e for e in run(phrase, lambda pcm: {"transcript": "Thank you."}) if e[0] == "final"])
        events = run(phrase * 4)
        self.assertEqual(sum(k == "final" for k, _ in events), live.PER_MINUTE)
        self.assertEqual(sum(k == "notice" for k, _ in events), 1)                    # dropped, never run late

    def test_foundry_speech_skips_silence_and_sends_one_clip(self):
        import io
        from unittest import mock
        from ffdrive import foundry
        sent = []

        class Opener:
            def open(self, request, timeout):
                sent.append(request)
                return io.BytesIO(b'{"text": " Open Paint "}')
        values = {"base": "https://unit-test.openai.azure.com/openai/v1"}
        with mock.patch.object(foundry, "config", return_value=values), mock.patch.object(foundry, "token", return_value="short"), \
                mock.patch("ffdrive.bench.load", return_value=None):
            with self.assertRaises(cloud.CloudError):
                foundry.transcribe(bytes(32000), opener=Opener())
            self.assertEqual(sent, [])
            self.assertEqual(foundry.transcribe(b"\x00\x10" * 16000, opener=Opener())["transcript"], "Open Paint")
            values["base"] = "https://example.com/openai/v1"
            with self.assertRaises(cloud.CloudError):
                foundry.transcribe(b"\x00\x10" * 16000, opener=Opener())
        self.assertEqual([r.full_url for r in sent], ["https://unit-test.openai.azure.com/openai/deployments/whisper"
                                                      "/audio/transcriptions?api-version=2024-10-21"])

    def test_case_limit_and_provider_limit(self):
        bench.Ledger.create(self.path, 0, "test")
        self.config(max_calls=1)
        self.client().generate("gemini-helium", "s", "t")
        for provider in ("gemini", "openai"):
            with self.assertRaises(cloud.CloudError):
                self.client(provider=provider).generate("gemini-helium", "s", "t")
        self.assertEqual(bench.Ledger(self.path).status()["used"], 1)

    def test_window_scope(self):
        self.config()
        allowed = bench.load().window_allowed
        self.assertTrue(allowed(SimpleNamespace(pid=42, title="Field Lab · 011")))
        self.assertFalse(allowed(SimpleNamespace(pid=43, title="Field Lab · 011")))
        self.assertFalse(allowed(SimpleNamespace(pid=42, title="Inbox")))
        self.assertFalse(allowed(None))

    def test_card_wording(self):
        """Case 016: a coloured card on a board is not payment data."""
        for text in ("Drag the orange card into Done", "Select the leftmost card", "my credit card is lost", "use the debit card", "bank details"):
            self.assertTrue(cloud.permits_text(text), text)
        for text in ("card 4111 1111 1111 1111", "my card is 4111-1111-1111-1111"):
            self.assertFalse(cloud.permits_text(text), text)

    # -- planner replies
    def test_untrusted_replies(self):
        """Case 087: malformed action syntax."""
        for text, verb, why in (("click 1 2", "click 1 2", None), ("```\nclick 1 2\n```", "click 1 2", None),
                                ("Sure, clicking now\nclick 1 2", None, "not_a_command"), ("``` ```", None, "empty_reply"),
                                ('type "hello"\ndone "x"', 'type "hello"', None), ("rm -rf /", None, "not_a_command"),
                                ("", None, "empty_reply")):
            self.assertEqual(cloud_drive.proposal(text)[:2], (verb, why), text)

    def provider(self, answer, stopped=lambda: False):
        events = []
        p = cloud_drive.CloudDriveProvider("gemini", "", "gemini-helium", lambda f: f.jpeg, stopped,
                                           lambda ev, **f: events.append((ev, f)), client=self.client(answer))
        return p, events

    async def ask(self, p):
        frame = SimpleNamespace(jpeg=JPEG, seq=3, width=100, height=50)
        text = SimpleNamespace(content="x")
        return [part async for part in p.stream([text, text], images=[frame])]

    def test_stop_does_not_wait_for_the_socket(self):
        """Case 081, and the runs that ended after capture with no result."""
        stop = threading.Event()

        def slow(*a):
            stop.set()
            time.sleep(4)
            return REPLY
        p, events = self.provider(slow, stop.is_set)
        start = time.monotonic()
        with self.assertRaises(cloud.CloudError) as caught:
            asyncio.run(self.ask(p))
        self.assertLess(time.monotonic() - start, 1)
        self.assertEqual(caught.exception.code, "stopped")

    def test_preflight_refusal_is_not_a_network_attempt(self):
        p, events = self.provider(lambda *a: self.fail("sent"))

        def refuse(frame):
            raise cloud.CloudError("no", "window_scope")
        p.screen = refuse
        with self.assertRaises(cloud.CloudError):
            asyncio.run(self.ask(p))
        self.assertEqual([f["stage"] for _, f in events], ["preflight"])
        self.assertEqual((events[0][1]["code"], p.calls), ("window_scope", 0))

    def test_completed_call_trace(self):
        p, events = self.provider(lambda *a: REPLY)
        self.assertEqual(asyncio.run(self.ask(p)), ["click 500 500"])
        self.assertEqual([f["stage"] for ev, f in events if ev == "trace"],
                         ["preflight", "request_start", "request_end", "response"])
        self.assertEqual(p.calls, 1)
        self.assertNotIn("click 500", json.dumps(events))

    # -- routing
    def test_trailing_politeness(self):
        for said, plain in (("Can you open YouTube please?", "Open YouTube"), ("open wikipedia, thanks!", "open wikipedia"),
                            ("Search Wikipedia for Saturn please", "Search Wikipedia for Saturn")):
            self.assertEqual(router.parse(said).url, router.parse(plain).url)
        self.assertIn("please+please+please", router.parse("search youtube for please please please").url)
        self.assertIn("wikipedia.org", router.parse("Look up Ada Lovelace on Wikipedia").url)

    def test_a_second_command_is_no_part_of_the_search(self):
        for said in ("Search YouTube for how to tie a tie, then play the first video.", "Search YouTube for how to tie a tie and play the first video", "Search Google for the weather in Chennai then read it to me",
                     "search wikipedia for black holes and write three facts in notepad", "Search YouTube for how to tie a tie. Then play the first one.", "Search for salt and pepper shakers and show me the cheapest",
                     "Search for red shoes, sort them by price", "Look up Ada Lovelace on Wikipedia and tell me when she was born", "find lofi on youtube and play it", "Open YouTube and search for lofi and play the second one",
                     "google the capital of Peru and note it", "search bing for tide times. Read them out"):
            self.assertIsNone(router.parse(said), said)
        for said, query in (("Search YouTube for tom and jerry", "tom+and+jerry"), ("Search for rock and roll", "rock+and+roll"), ("search google for salt, pepper and oil", "salt%2C+pepper+and+oil"), ("look up drag and drop on wikipedia", "drag+and+drop"),
                            ("search youtube for the good, the bad and the ugly", "the+good%2C+the+bad+and+the+ugly"), ("Search Google for St. Mary's Island", "St.+Mary"), ("Open YouTube and search for cats and dogs", "cats+and+dogs")):
            self.assertIn(query, router.parse(said).url, said)

    def test_reason_codes_hold_no_names(self):
        self.assertEqual(router.reason_code('"secret app" is not an allowed app'), "app_not_allowed")
        self.assertEqual(router.reason_code("the window in front changed to msedge; stopped"), "foreground_changed")
        self.assertEqual(router.reason_code("something new"), "other")

    def test_scroll_waits_for_a_lazy_browser_tree(self):
        """Case 021/022: the first UI Automation walk of Edge sees no document."""
        answers = [(None, "no scrollable area")] * 2 + [(True, "Scrolled down (verified, now 46% down).")]
        edge = SimpleNamespace(exe="msedge.exe")
        with patch.object(window_actions, "_uia_scroll_once", side_effect=answers) as once:
            self.assertTrue(window_actions._uia_scroll(edge, "down", "page")[0])
            self.assertEqual(once.call_count, 3)
        with patch.object(window_actions, "_uia_scroll_once", return_value=(False, "the scroll position did not change")) as once:
            self.assertFalse(window_actions._uia_scroll(edge, "down", "page")[0])
            self.assertEqual(once.call_count, 1, "a scroll that was sent must never be sent twice")

    # -- pointer
    def test_glide_reports_refused_and_missed_input(self):
        """A target animation is not evidence that the OS cursor moved."""
        with patch.object(winutil, "cursor", return_value=(5, 5)):
            with patch.object(winutil, "_send", return_value=False):
                self.assertFalse(winutil.glide(400, 400))
                self.assertFalse(winutil.last_glide["sent"])
            with patch.object(winutil, "_send", return_value=True):
                self.assertFalse(winutil.glide(400, 400))
                self.assertEqual(winutil.last_glide["landed"], (5, 5))


if __name__ == "__main__":
    unittest.main()
