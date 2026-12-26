"""The gateway of the plans (server/gate/gate.py), with stand-ins for the office, the AI service and the speech service: nothing is sent to a real one, and nothing is paid.
The app itself talks to it here, with the same code that talks to the real services.

  app/brain/python/python.exe -B tests/benchmark/test_gate.py          It needs aiohttp, here from backups/gate-libs. Without it nothing is tested.
"""

import asyncio
import hashlib
import json
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "server/gate"), str(ROOT / "tests/benchmark")]
sys.path.append(str(ROOT / "backups/gate-libs"))
try:
    from aiohttp import WSMsgType, web
except ImportError:
    sys.exit("NO TESTS: aiohttp is missing")
import gate as G  # noqa: E402
from ffdrive import cloud, far_ear as F, sarvam_ear as S  # noqa: E402
from test_far_ear import Away, tone  # noqa: E402

MODEL = next(iter(G.MODELS))
PC = "ffk_" + "a" * 43


def mark(key):
    return hashlib.sha256(key.encode()).hexdigest()


class Case(unittest.TestCase):
    """A whole little world on this PC: the office with its accounts, both services, and the gateway between them and the app."""

    def setUp(self):
        self.accounts, self.reports, self.office_up = (
            {mark(PC): dict(accountId="1" * 24, left=100.0, unlimited=False)},
            [],
            True,
        )
        self.questions, self.tokens, self.brain_status, self.slow = (
            [],
            dict(prompt_tokens=20000, completion_tokens=100, prompt_tokens_details=dict(cached_tokens=18000)),
            200,
            0,
        )
        self.voices, self.phrases, self.ear_up, self.dumb = [], [], True, False
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        for name, value in (("TELL", 60), ("SOON", 0), ("OVERDRAFT", 0)):
            patcher = patch.object(G, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.runners = []
        self.said = []
        patcher = patch("builtins.print", lambda *words, **_: self.said.append(" ".join(map(str, words))))
        patcher.start()
        self.addCleanup(patcher.stop)
        office, brain, ear = web.Application(), web.Application(client_max_size=1 << 24), web.Application()
        office.router.add_post("/api/freefall/gateway/{what}", self.office)
        brain.router.add_post("/chat", self.brain)
        ear.router.add_get("/", self.ear)
        self.gate = G.Gate(
            self.do(self.host(office)),
            "the secret",
            "brain key",
            "ear key",
            self.do(self.host(brain)) + "/chat",
            self.do(self.host(ear)) + "/?",
        )
        self.base = self.do(self.host(self.gate.app()))
        self.addCleanup(self.over)

    def over(self):
        for runner in reversed(self.runners):
            self.do(runner.cleanup())
        self.loop.call_soon_threadsafe(self.loop.stop)

    def do(self, work):
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(15)

    async def host(self, app):
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=0.2)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        self.runners.append(runner)
        return f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

    # ---- the stand-ins

    async def office(self, request):
        if not self.office_up:
            return web.Response(status=502)
        if request.headers.get("Authorization") != "Bearer the secret":
            return web.Response(status=401)
        body = await request.json()
        if request.match_info["what"] == "check":
            found = self.accounts.get(body["keyHash"])
            return web.json_response(found) if found else web.json_response({}, status=404)
        account = next(one for one in self.accounts.values() if one["accountId"] == body["accountId"])
        if body["ref"] not in [one["ref"] for one in self.reports]:
            self.reports.append(body)
            account["left"] = max(0, account["left"] - body["credits"])
        return web.json_response(dict(left=account["left"]))

    async def brain(self, request):
        body = await request.json()
        self.questions.append((request.headers["Authorization"], body))
        if self.brain_status != 200:
            return web.json_response(
                dict(error=dict(message="private words of the service")),
                status=self.brain_status,
                headers={"Retry-After": "7"},
            )
        if not body.get("stream"):
            return web.json_response(
                dict(choices=[dict(message=dict(content="done"), finish_reason="stop")], usage=self.tokens)
            )
        answer = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await answer.prepare(request)
        for word in ("open", " Music", "\ndone"):
            await answer.write(
                b"data: " + json.dumps(dict(choices=[dict(delta=dict(content=word))])).encode() + b"\n\n"
            )
            await asyncio.sleep(self.slow)
        await answer.write(
            b"data: "
            + json.dumps(dict(choices=[dict(delta={}, finish_reason="stop")], usage=self.tokens)).encode()
            + b"\n\ndata: [DONE]\n\n"
        )
        return answer

    async def ear(self, request):
        line = web.WebSocketResponse()
        await line.prepare(request)
        self.voices.append((request.headers["api-subscription-key"], dict(request.query), line))
        if not self.ear_up:
            await line.close(code=1003)
            return line
        await line.send_str('{"event": "session.begin"}')
        first = len(self.phrases)
        async for message in line:
            if message.type is WSMsgType.BINARY:
                self.phrases[-1] += message.data
                continue
            event = json.loads(message.data)["event"]
            if event == "speech_start":
                self.phrases.append(bytearray())
            elif event == "speech_end" and not self.dumb:
                await line.send_str(
                    json.dumps(
                        dict(
                            event="transcript.final",
                            utterance_idx=len(self.phrases) - 1 - first,
                            text=f"Phrase {len(self.phrases)}.",
                        )
                    )
                )
        return line

    # ---- the app

    def ask(self, key=PC, transport=None, **more):
        client = cloud.Client("fireworks", transport=transport or cloud.exchange, vault=lambda *_: key)
        client.base = self.base
        return client.generate(MODEL, "The guide.", "open music", **more)

    def refused(self, *said, **more):
        with self.assertRaises(cloud.CloudError) as caught:
            self.ask(*said, **more)
        return caught.exception.http

    def line(self, key=PC, code="auto", hints=("Leo",)):
        line = S.Gateway(key, code, lambda: hints, self.base.replace("http", "ws") + "/speech?")
        self.addCleanup(line.close)
        return line

    def used(self):
        account = next(iter(self.gate.office.accounts.values()))
        return account.told + account.credits

    def settle(self):
        self.do(self.gate.office.settle())


class Questions(Case):
    def test_the_answer_comes_word_by_word_and_is_paid_with_credits(self):
        heard, way = [], cloud.Kept()
        way.hear = heard.append
        answer, used = self.ask(transport=way)
        self.assertEqual((answer, heard[0]), ("open Music\ndone", "open"))
        self.assertEqual(used["cached"], 18000)
        ((key, body),) = self.questions
        self.assertEqual((key, body["model"], body["temperature"]), ("Bearer brain key", MODEL, 0))
        self.assertAlmostEqual(self.used(), (2000 * 0.15 + 18000 * 0.003 + 100 * 0.6) / 1e6 * 90 / 0.10, places=4)
        self.settle()
        self.assertEqual([(one["aiRequests"], one["speechSeconds"]) for one in self.reports], [(1, 0)])
        self.assertAlmostEqual(self.accounts[mark(PC)]["left"], 100 - self.reports[0]["credits"])
        way.close()

    def test_an_answer_in_one_piece(self):
        self.assertEqual(self.ask()[0], "done")
        self.assertGreater(self.used(), 0.3)

    def test_who_may_not_come_in(self):
        self.assertEqual(self.refused("ffk_" + "b" * 43), 401)
        self.assertEqual(self.refused("somebody's own key"), 401)
        self.accounts[mark(PC)]["left"] = 0
        self.assertEqual(self.refused(), 402)
        self.accounts[mark(PC)]["unlimited"] = True
        self.assertEqual(self.ask()[0], "done")
        self.assertEqual(len(self.questions), 1)

    def test_the_credits_end_in_between_and_come_back(self):
        self.accounts[mark(PC)]["left"] = 0.5
        self.ask()
        self.ask()
        self.assertEqual(self.refused(), 402)  # also before the office has heard of it
        self.settle()
        self.assertEqual(self.refused(), 402)
        self.accounts[mark(PC)]["left"] = 600  # they have bought some
        self.assertEqual(self.ask()[0], "done")

    def test_a_little_more_than_there_is_so_that_they_can_buy_some(self):
        self.accounts[mark(PC)]["left"] = -49.9
        with patch.object(G, "OVERDRAFT", 50):
            self.assertEqual(self.ask()[0], "done")
            self.assertEqual(self.refused(), 402)

    def test_only_the_model_of_the_plan_and_only_what_is_known(self):
        async def send(body):
            async with self.gate.web.post(
                self.base + "/inference/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {PC}"}
            ) as reply:
                return reply.status

        good = dict(model=MODEL, messages=[dict(role="user", content="x")], n=5, tools=["x"], user="x")
        self.assertEqual(self.do(send(good)), 200)
        self.assertEqual(set(self.questions[0][1]), {"model", "messages", "max_tokens"})
        for wrong in (
            dict(good, model="another"),
            dict(good, model=["x"]),
            dict(good, max_tokens=10**6),
            dict(good, messages=[]),
            {},
            [],
            "x",
            dict(good, max_tokens="x"),
        ):
            self.assertEqual(self.do(send(wrong)), 400, wrong)
        self.assertEqual(len(self.questions), 1)

    def test_our_own_trouble_with_the_service_is_not_theirs(self):
        self.brain_status = 401
        self.assertEqual(self.refused(), 503)
        self.brain_status = 429
        self.assertEqual(self.refused(), 429)
        self.assertEqual(self.used(), 0)
        self.assertIn("does not accept our key", " ".join(self.said))
        self.assertNotIn("private words", " ".join(self.said))

    def test_somebody_who_hangs_up_pays_what_it_cost(self):
        self.slow = 0.2
        way = cloud.Kept()
        way.hear = lambda text: way.line.sock.shutdown(socket.SHUT_RDWR) if text else None
        with self.assertRaises(Exception):
            self.ask(transport=way)
        for _ in range(40):
            time.sleep(0.05)
            if self.used():
                break
        self.assertAlmostEqual(self.used(), (2000 * 0.15 + 18000 * 0.003 + 100 * 0.6) / 1e6 * 90 / 0.10, places=4)

    def test_without_the_bill_it_is_guessed(self):
        meter = G.Meter(
            dict(
                messages=[
                    dict(role="user", content="x" * 4000),
                    dict(
                        role="user", content=[dict(type="text", text="y" * 400), dict(type="image_url", image_url={})]
                    ),
                ]
            ),
            G.MODELS[MODEL],
        )
        self.assertEqual(meter.credits, 0)
        meter.hear(b'data: {"choices": []}\n\ndata: {"cho')
        self.assertAlmostEqual(meter.credits, ((1000 + 100 + G.PICTURE) * 0.15 + 2 * 0.6) / 1e6 * 900, places=3)

    def test_not_too_many_at_once(self):
        with patch.object(G, "A_MINUTE", 2):
            self.ask()
            self.ask()
            self.assertEqual(self.refused(), 429)

    def test_the_office_is_away(self):
        self.ask()
        self.office_up = False
        self.settle()  # not heard: it is told again
        with patch.object(G, "FRESH", 0):
            self.assertEqual(self.ask()[0], "done")  # what was known goes on to count
        self.assertEqual(self.refused("ffk_" + "c" * 43), 503)
        self.settle()
        self.assertEqual(self.reports, [])
        self.office_up = True
        self.settle()
        self.settle()
        self.assertEqual(sum(one["aiRequests"] for one in self.reports), 2)
        self.assertEqual(self.used(), 0)


class Voices(Case):
    def test_somebody_talks_and_pays_by_the_second(self):
        line = self.line()
        self.assertTrue(line.back(3))
        self.assertEqual(self.voices, [], "a PC that is silent needs no line to the service")
        far = F.Far(line, Away(), "en")
        self.assertEqual(far.read(tone(2))[0], "Phrase 1.")
        self.assertEqual(far.read(tone(1, 700))[0], "Phrase 2.")
        ((key, asked, _),) = self.voices
        self.assertEqual(
            (key, asked["language_code"], asked["model"], asked["endpointing"], json.loads(asked["keyterms"])),
            ("ear key", "auto", "saaras:v4", "manual", ["Leo"]),
        )
        self.assertEqual([len(one) for one in self.phrases], [32000, 16000])
        self.settle()
        self.assertEqual(
            (self.reports[0]["speechSeconds"], self.reports[0]["credits"]), (3, round(3 * 0.49 / 60 / 0.10, 4))
        )

    def test_the_line_to_the_service_is_closed_in_silence_and_opened_again(self):
        with patch.object(G, "REST", 0.2):
            line = self.line()
            line.back(3)
            far = F.Far(line, Away(), "en")
            self.assertEqual(far.read(tone(1))[0], "Phrase 1.")
            time.sleep(0.6)
            self.assertTrue(self.voices[0][2].closed)
            self.assertTrue(line.up)
            self.assertEqual(far.read(tone(1, 900))[0], "Phrase 2.")
            self.assertEqual(len(self.voices), 2)

    def test_without_credits_the_pc_listens_by_itself(self):
        self.accounts[mark(PC)]["left"] = 0.05
        told, line = [], self.line()
        line.back(3)
        with patch.object(F, "BACK", 0.2):
            far = F.Far(line, Away(call=("stop", 0.9)), "en", tell=told.append)
            self.assertEqual(far.read(tone(1))[0], "Phrase 1.")
            self.assertEqual(far.read(tone(1, 900))[0], "stop")
            self.assertEqual(far.read(tone(1, 500))[0], "stop")
        self.assertEqual(told, [f"{S.USED_UP} Meanwhile I only know my name and “stop”."])
        self.assertEqual(len(self.phrases), 1)

    def test_the_speech_service_is_away(self):
        self.ear_up = False
        line = self.line()
        line.back(3)
        with patch.object(F, "BACK", 0.2):
            self.assertEqual(F.Far(line, Away(call=("stop", 0.9)), "en").read(tone(1))[0], "stop")
        self.assertIn("does not accept our key", " ".join(self.said))

    def test_who_may_not_talk(self):
        line = self.line("ffk_" + "b" * 43)
        self.assertFalse(line.back(3))
        self.assertTrue(line.refused)
        for wrong in ("language_code=x", "keyterms=x", 'keyterms={"a":1}', "keyterms=[1]"):

            async def look(query=wrong):
                async with self.gate.web.get(
                    self.base + "/speech?" + query, headers={"Authorization": f"Bearer {PC}"}
                ) as reply:
                    return reply.status

            self.assertEqual(self.do(look()), 400)

    def test_only_some_pcs_at_once(self):
        with patch.object(G, "LINES", 2):
            lines = [self.line() for _ in range(3)]
            for line in lines:
                line.back(3)
            time.sleep(0.3)
            self.assertLessEqual(len(next(iter(self.gate.office.accounts.values())).lines), 2)


if __name__ == "__main__":
    unittest.main()
