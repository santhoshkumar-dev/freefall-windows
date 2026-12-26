"""The gateway of the Freefall plans. The app of a customer sends the same requests here that it would send with keys of its own: to the AI model and to the speech service.
The key of the PC is exchanged for ours, so ours never leave this server, and what is used is taken from the credits of the account.

Nothing that is said, seen or answered is kept or logged, only how much it was. Whose key it is and what is left is asked of the office (/api/freefall/gateway there),
and what was used is told to it a few times a minute.

  POST /inference/v1/chat/completions       as at Fireworks
  GET  /speech                              a WebSocket, as at Sarvam (speech-to-text-realtime)
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import sys
import time
import uuid
from collections import deque
from urllib.parse import urlencode

from aiohttp import ClientError, ClientSession, ClientTimeout, ClientWSTimeout, TCPConnector, WSMsgType, web

CREDIT, DOLLAR = 0.10, 90  # rupees: what one credit stands for, and what a dollar costs
SECOND = 0.49 / 60 / CREDIT  # credits for a second of sound (Sarvam, saaras:v4 live: 0.49 rupees a minute, 2026-12-26)
MODELS = {
    "accounts/fireworks/models/deepseek-v4p1-flash-1214": (0.15, 0.003, 0.60)
}  # dollars for a million tokens: read, read again from its store, written (2026-12-26)
PICTURE = 1500  # tokens, when the service did not come to say what it used
MOST = 32768  # tokens of an answer
OVERDRAFT = 50  # credits that an account may use after the last one is gone, so that somebody who cannot use their hands can still buy some by voice
BRAIN = "https://api.fireworks.ai/inference/v1/chat/completions"
EAR = "wss://api.sarvam.ai/speech-to-text-realtime/ws?"
FIXED = dict(
    model="saaras:v4", mode="codemix", stream_type="fast", endpointing="manual", encoding="mulaw", sample_rate="16000"
)
PASSED = (
    "messages",
    "max_tokens",
    "temperature",
    "reasoning_effort",
    "stream",
    "prompt_cache_key",
)  # what of a question goes on to the model

KEY = re.compile(r"ffk_[A-Za-z0-9_-]{43}")
FRESH, SOON = (
    60.0,
    4.0,
)  # seconds for which an answer of the office counts: of an account with credits, and of one without, which may be buying some
TELL = 20.0  # seconds between two reports to the office
REST = 20.0  # seconds without speech after which the line to the speech service is closed. It allows only some at a time, and most PCs are silent most of the day
LONGEST = 120  # seconds of one phrase
LINES, AT_ONCE, A_MINUTE = 5, 4, 60  # for each account: PCs that listen, questions at a time, questions in a minute
LAST = 20.0  # seconds for which an answer is still read after the PC has hung up: only its end says what it cost
UNKNOWN, USED_UP, LATER = 4401, 4402, 1013  # with these a WebSocket is closed
AWAY = ClientError, TimeoutError, ValueError, KeyError


class Shut(ValueError):
    """The speech service has hung up before it began to listen. `status` is what it closed with."""

    def __init__(self, status):
        self.status = status


def no(status, code, message, **headers):
    return web.json_response({"error": {"code": code, "message": message}}, status=status, headers=headers)


class Account:
    """What is known here of an account: the credits it had when the office was asked, and what was used since."""

    def __init__(self, name):
        self.name, self.left, self.unlimited = name, 0.0, False
        self.credits, self.seconds, self.questions = 0.0, 0.0, 0  # used, and not told to the office yet
        self.told = 0.0  # credits that it was told of, but has not answered yet
        self.lines, self.running, self.times = [], 0, deque()

    @property
    def may(self):
        return self.unlimited or self.left - self.told - self.credits > -OVERDRAFT

    def use(self, credits, seconds=0.0, questions=0):
        self.credits, self.seconds, self.questions = (
            self.credits + credits,
            self.seconds + seconds,
            self.questions + questions,
        )


class Office:
    """Where the accounts are kept. While it does not answer, what was known of an account goes on to count, and the reports wait."""

    def __init__(self, web, address, secret):
        self.web, self.address, self.secret = web, address.rstrip("/"), secret
        self.accounts, self.keys, self.reports = {}, {}, []

    async def ask(self, what, body):
        async with self.web.post(
            f"{self.address}/api/freefall/gateway/{what}",
            json=body,
            headers={"Authorization": f"Bearer {self.secret}"},
            timeout=ClientTimeout(total=8),
            allow_redirects=False,
        ) as reply:
            return reply.status, await reply.json() if reply.status == 200 else {}

    async def whose(self, key):
        """The account of a key, or None when there is none. TimeoutError: nobody can tell right now."""
        if not KEY.fullmatch(key):
            return None
        mark = hashlib.sha256(key.encode()).hexdigest()
        account, asked = self.keys.get(mark, (None, -FRESH))
        if time.monotonic() - asked < (FRESH if account and account.may else SOON):
            return account
        status, told = 0, {}
        with contextlib.suppress(*AWAY):
            status, told = await self.ask("check", {"keyHash": mark})
        if status == 200:
            account = self.accounts.setdefault(told["accountId"], Account(told["accountId"]))
            account.left, account.unlimited = told["left"], told["unlimited"]
        elif status == 404:
            account = None
        elif not account:
            print(f"problem: the office does not answer ({status})", flush=True)
            raise TimeoutError
        self.keys.pop(mark, None)
        self.keys[mark] = account, time.monotonic()
        while len(self.keys) > 20000:
            del self.keys[next(iter(self.keys))]
        return account

    async def settle(self):
        """Tells it what was used. What it does not hear now it is told again later, under the same number, so that it counts once."""
        for account in self.accounts.values():
            if account.credits or account.seconds or account.questions:
                report = dict(
                    ref=uuid.uuid4().hex,
                    accountId=account.name,
                    credits=round(account.credits, 4),
                    speechSeconds=round(account.seconds, 2),
                    aiRequests=account.questions,
                )
                self.reports.append((account, report))
                account.told += report["credits"]
                account.credits, account.seconds, account.questions = 0.0, 0.0, 0
        for one in list(self.reports):
            account, report = one
            try:
                status, answer = await self.ask("usage", report)
            except AWAY:
                return
            if status not in (200, 400, 404):
                return
            if status != 200:
                print(f"problem: the office does not take a report ({status})", flush=True)
            self.reports.remove(one)
            account.told = max(0.0, account.told - report["credits"])
            account.left = answer.get("left", account.left)


class Meter:
    """What an answer costs. The service says it with the last line. When that never came, it is guessed from how long everything is."""

    def __init__(self, question, prices):
        self.question, self.prices, self.rest, self.size, self.words, self.used = question, prices, b"", 0, 0, None

    def hear(self, piece):
        self.size += len(piece)
        *lines, self.rest = (self.rest + piece).split(b"\n")
        for line in lines:
            self._read(line)

    def _read(self, line):
        self.words += line.startswith(b"data:")
        if b'"usage"' in line:
            with contextlib.suppress(ValueError, AttributeError):
                self.used = json.loads(line.removeprefix(b"data:")).get("usage") or self.used

    @property
    def credits(self):
        if not self.size:
            return 0.0
        self._read(self.rest)
        if isinstance(self.used, dict):
            again = (self.used.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            tokens = (self.used.get("prompt_tokens") or 0) - again, again, self.used.get("completion_tokens") or 0
        else:
            parts = [
                part
                for one in self.question["messages"]
                for part in ([one["content"]] if isinstance(one["content"], str) else one["content"])
            ]
            tokens = (
                sum(
                    len(part) // 4 if isinstance(part, str) else len(part["text"]) // 4 if "text" in part else PICTURE
                    for part in parts
                ),
                0,
                self.words or self.size // 4,
            )
        return sum(count * price for count, price in zip(tokens, self.prices)) / 1e6 * DOLLAR / CREDIT


class Talk:
    """The live line of one PC. The one behind it, to the speech service, is there only while somebody talks and for a moment longer."""

    START, END = '{"event": "speech_start"}', '{"event": "speech_end"}'

    def __init__(self, gate, key, account, near, asked):
        self.gate, self.key, self.account, self.near, self.asked = gate, key, account, near, asked
        self.far, self.reader, self.todo = None, None, asyncio.Queue(600)
        self.before = self.here = 0  # phrases that went over earlier lines, and over this one
        self.open = 0  # phrases whose words are still missing

    async def run(self):
        await self.near.send_str('{"event": "session.begin"}')
        writer, long = asyncio.create_task(self._write()), None  # `long`: seconds of the phrase that is being said
        try:
            async for message in self.near:
                if message.type is WSMsgType.BINARY and long is not None:
                    seconds = len(message.data) / 16000
                    long += seconds
                    if long > LONGEST:
                        return await self.near.close(code=LATER, message=b"too long")
                    self.account.use(seconds * SECOND, seconds)
                    await self.todo.put(message.data)
                elif message.type is WSMsgType.TEXT:
                    event = json.loads(message.data).get("event")
                    if event == "speech_start":
                        with contextlib.suppress(TimeoutError):
                            if not await self.gate.office.whose(self.key):
                                return await self.near.close(code=UNKNOWN, message=b"this PC is not connected any more")
                        if not self.account.may:
                            return await self.near.close(code=USED_UP, message=b"the credits are used up")
                        long = 0.0
                        await self.todo.put(self.START)
                    elif event == "speech_end" and long is not None:
                        long = None
                        await self.todo.put(self.END)
        except (ValueError, AttributeError):
            await self.near.close(code=1007)
        finally:
            writer.cancel()
            await self._hang_up()

    async def _ring(self):
        async with asyncio.timeout(8):
            far = await self.gate.web.ws_connect(
                self.gate.ear + urlencode(self.asked),
                headers={"api-subscription-key": self.gate.ear_key},
                timeout=ClientWSTimeout(ws_close=1),
                max_msg_size=1 << 20,
            )
            first = await far.receive()
        if first.type is not WSMsgType.TEXT or json.loads(first.data).get("event") != "session.begin":
            await far.close()
            raise Shut(far.close_code)
        self.before, self.here, self.far = self.before + self.here, 0, far
        self.reader = asyncio.create_task(self._read(far, self.before))

    async def _hang_up(self):
        far, self.far = self.far, None
        if self.reader:
            self.reader.cancel()
        if far:
            await far.close()

    async def _write(self):
        try:
            while True:
                try:
                    async with asyncio.timeout(REST if self.far else None):
                        item = await self.todo.get()
                except TimeoutError:
                    await self._hang_up()
                    continue
                if item is self.START:
                    if not self.far:
                        await self._ring()
                    self.here += 1
                    self.open += 1
                if not self.far:
                    raise ConnectionError
                await (self.far.send_bytes if isinstance(item, bytes) else self.far.send_str)(item)
        except (*AWAY, ConnectionError) as problem:
            self.gate.problem("the speech service", getattr(problem, "status", None) or problem)
            await self.near.close(code=LATER, message=b"the speech service is not there")
            while True:  # until `run` has noticed it. It must not wait for a place here
                await self.todo.get()

    async def _read(self, far, before):
        with contextlib.suppress(ConnectionError, ValueError, AttributeError):
            async for message in far:
                told = json.loads(message.data) if message.type is WSMsgType.TEXT else {}
                if (event := told.get("event")) in ("transcript.partial", "transcript.final"):
                    self.open -= event == "transcript.final"
                    await self.near.send_str(
                        json.dumps(
                            dict(
                                event=event,
                                utterance_idx=told.get("utterance_idx", 0) + before,
                                text=told.get("text") or "",
                            ),
                            ensure_ascii=False,
                        )
                    )
        if far is self.far:  # it has hung up by itself
            self.far = None
            if self.open > 0:
                self.gate.problem("the speech service", far.close_code)
                await self.near.close(code=LATER, message=b"the speech service has hung up")


class Gate:
    def __init__(self, office, secret, brain_key, ear_key, brain=BRAIN, ear=EAR):
        self.address, self.secret, self.brain_key, self.ear_key, self.brain, self.ear = (
            office,
            secret,
            brain_key,
            ear_key,
            brain,
            ear,
        )
        self.web = self.office = None
        self.questions = self.problems = 0

    def problem(self, where, what):
        """Never what was said, only what went wrong."""
        self.problems += 1
        print(
            f"problem: {where}: {what if isinstance(what, int) else type(what).__name__}"
            + (
                " (it does not accept our key, or our credits there are used up)"
                if what in (401, 402, 403, 1003)
                else ""
            ),
            flush=True,
        )

    async def door(self, request):
        """(key, account, None), or the answer for somebody who may not come in."""
        kind, _, key = request.headers.get("Authorization", "").partition(" ")
        try:
            account = await self.office.whose(key.strip() if kind.lower() == "bearer" else "")
        except TimeoutError:
            return key, None, no(503, "office", "The Freefall plan cannot be checked right now.")
        if not account:
            await asyncio.sleep(0.3)
            return key, None, no(401, "not_connected", "This PC is not connected to an account.")
        return (
            key.strip(),
            account,
            None if account.may else no(402, "credits", "The credits of this account are used up."),
        )

    async def think(self, request):
        """A question to the AI model. The answer goes on to the PC word by word, as it comes."""
        _, account, refused = await self.door(request)
        if refused:
            return refused
        try:
            asked = await request.json()
            prices = MODELS[asked["model"]]
            question = {key: asked[key] for key in PASSED if key in asked}
            if not question["messages"] or not 0 < question.setdefault("max_tokens", 4000) <= MOST:
                raise ValueError
            Meter(question, prices)._read(b"")
        except (ValueError, KeyError, TypeError):
            return no(400, "request", "This is no question for the model of the plan.")
        now = time.monotonic()
        while account.times and now - account.times[0] > 60:
            account.times.popleft()
        if account.running >= AT_ONCE or len(account.times) >= A_MINUTE:
            return no(429, "too_many", "Too many questions at once.", **{"Retry-After": "5"})
        account.times.append(now)
        account.running += 1
        self.questions += 1
        meter = Meter(question, prices)
        try:
            async with self.web.post(
                self.brain,
                json=dict(question, model=asked["model"]),
                headers={"Authorization": f"Bearer {self.brain_key}"},
                allow_redirects=False,
                timeout=ClientTimeout(total=300, sock_connect=8, sock_read=100),
            ) as reply:
                if reply.status != 200:
                    if reply.status not in (400, 413, 422, 429):
                        self.problem("the AI service", reply.status)
                        return no(503, "model", "The AI service is not there right now.")
                    return no(
                        400 if reply.status == 422 else reply.status,
                        "model",
                        "The AI service did not take this question.",
                        **({"Retry-After": reply.headers["Retry-After"]} if "Retry-After" in reply.headers else {}),
                    )
                answer = web.StreamResponse(
                    headers={
                        "Content-Type": reply.headers.get("Content-Type", "application/json"),
                        "Cache-Control": "no-store",
                        "X-Accel-Buffering": "no",
                    }
                )
                await answer.prepare(request)
                gone = 0.0
                try:
                    async for piece in reply.content.iter_any():
                        meter.hear(piece)
                        if not gone:
                            try:
                                await answer.write(piece)
                            except ConnectionError:
                                gone = time.monotonic()
                        elif time.monotonic() - gone > LAST:
                            break
                    if not gone:
                        await answer.write_eof()
                except (ClientError, TimeoutError) as problem:
                    self.problem("the AI service", problem)
                    if request.transport:
                        request.transport.close()  # the PC is to notice that this was not all
                return answer
        except (ClientError, TimeoutError) as problem:
            self.problem("the AI service", problem)
            return no(503, "model", "The AI service is not there right now.")
        finally:
            account.running -= 1
            account.use(meter.credits, questions=int(meter.size > 0))

    async def listen(self, request):
        """Somebody's voice, to be written down."""
        key, account, refused = await self.door(request)
        if refused:
            return refused
        try:
            language, hints = (
                request.query.get("language_code", "auto"),
                json.loads(request.query.get("keyterms", "[]")),
            )
            if (
                not re.fullmatch(r"auto|[a-z]{2,3}-IN", language)
                or not isinstance(hints, list)
                or len(hints) > 50
                or not all(isinstance(one, str) and 0 < len(one) <= 64 for one in hints)
            ):
                raise ValueError
        except ValueError:
            return no(400, "request", "The speech service does not know that.")
        near = web.WebSocketResponse(heartbeat=30, max_msg_size=1 << 16, compress=False, timeout=2)
        await near.prepare(request)
        account.lines.append(near)
        if len(account.lines) > LINES:
            await account.lines[0].close(code=4000, message=b"too many connections")
        try:
            await Talk(
                self,
                key,
                account,
                near,
                dict(
                    FIXED,
                    language_code=language,
                    **({"keyterms": json.dumps(hints, ensure_ascii=False)} if hints else {}),
                ),
            ).run()
        except ConnectionError:
            pass
        finally:
            account.lines.remove(near)
        return near

    async def _life(self, app):
        async def tell():
            while True:
                await asyncio.sleep(TELL)
                await self.office.settle()

        async with ClientSession(
            connector=TCPConnector(limit=0, keepalive_timeout=60), headers={"User-Agent": "Freefall-Gate/1"}
        ) as self.web:
            self.office = Office(self.web, self.address, self.secret)
            teller = asyncio.create_task(tell())
            yield
            teller.cancel()
            await self.office.settle()

    async def _goodbye(self, app):
        for account in self.office.accounts.values():
            for line in list(account.lines):
                await line.close(code=1001, message=b"starting anew")

    def app(self):
        async def about(request):
            return web.Response(text="The gateway of the Freefall plans.\n")

        async def health(request):
            return web.Response(text="well\n")

        app = web.Application(client_max_size=12 << 20)
        app.router.add_get("/", about)
        app.router.add_get("/health", health)
        app.router.add_get("/speech", self.listen)
        app.router.add_post("/inference/v1/chat/completions", self.think)
        app.cleanup_ctx.append(self._life)
        app.on_shutdown.append(self._goodbye)
        return app


def main():
    names = "GATE_OFFICE", "FREEFALL_GATEWAY_SECRET", "FIREWORKS_API_KEY", "SARVAM_API_KEY"
    values = [os.environ.get(name, "").strip() for name in names]
    if missing := [name for name, value in zip(names, values) if not value]:
        sys.exit("Missing: " + ", ".join(missing))
    print("listening", flush=True)
    web.run_app(
        Gate(*values).app(),
        host=os.environ.get("GATE_HOST", "0.0.0.0"),
        port=int(os.environ.get("GATE_PORT", "8091")),
        print=None,
        access_log=None,
        shutdown_timeout=5,
    )


if __name__ == "__main__":
    main()
