"""The ear of Freefall on a server: sound comes in, the raw words go out. The PC needs no speech model then.

Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat, run by transcribe.cpp on the processor.

Nothing is kept: no sound and no word is written to a file or a log, and both are gone with the phrase. The names on somebody's screen, what is a password and what the words
mean stay on their PC and never come here. Only who has a key is let in, and the server does not know the keys, only their fingerprints.

A PC keeps one WebSocket open (/hear) and sends the sound while somebody still talks, so that only a few bytes are missing when they stop:
  {"phrase": 7}                                                     a new phrase, and then its sound: 4 bytes with its number, the rest is 16 kHz µ-law
  {"look": 3, "phrase": 7, "from": 0, "to": 36800, "language": "ta", "rank": 0}      write that piece down. rank 0: it is over, 1: a pause, 2: somebody talks on
  {"look": 3, "text": "…", "took": 0.71, "waited": 0.02}            the answer. Or "missing" (the sound is not here), "skipped" (something newer came), "busy"
"""

from __future__ import annotations

import array
import asyncio
import hashlib
import json
import os
import signal
import threading
import time
from http import HTTPStatus
from pathlib import Path

from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

RATE = 16000
LONGEST = 45  # seconds a phrase may have
KEPT = 3  # phrases that are kept for each PC
LINES = 4  # connections for each key
FULL = 40  # looks that may wait
STALE = 20.0  # seconds after which nobody waits for an answer any more
PEEK = 2
UNSURE = 2  # the last words of half a sentence that may still change
REPORT = 600  # seconds between two lines in the log: only how many and how fast
ABOUT = "The ear of Freefall. Built with Indic-Transcribe-Flex from Bodhan AI / AI4Bharat.\n"


def _loud(byte):
    """One byte of µ-law as a sample from -1 to 1."""
    byte = ~byte & 255
    size = (((byte & 15) << 3) + 132 << ((byte & 112) >> 4)) - 132
    return (-size if byte & 128 else size) / 32768


LOUD = tuple(map(_loud, range(256)))


def sure(text):
    """What of the words of half a sentence will stay. The model gets it as the beginning of the whole one, and writes only the rest: that takes half the time, and is as often right
    (65 and 66 of 74 English sentences, 31.0 and 31.5 % of the words wrong in Tamil)."""
    words = text.split()[:-UNSURE]
    return " ".join(words) if len(words) > 1 else ""


class Look:
    """One piece of a phrase that somebody wants to have in words. `give(words, seconds, seconds waited)` hands them over."""

    def __init__(self, line, phrase, start, end, language, rank, give):
        self.line, self.phrase, self.end, self.language, self.rank, self.give, self.came = (
            line,
            phrase,
            end,
            language,
            rank,
            give,
            time.monotonic(),
        )
        self.place = start, language
        self.sound = phrase.sound[start if start else quiet(phrase.sound, end) : end]
        if len(self.sound) < RATE:  # a very short one gets silence behind it
            self.sound.extend([0.0] * (RATE - len(self.sound)))

    @property
    def begins(self):
        """Its first words, when they are known from an earlier look."""
        before = self.phrase.known.get(self.place)
        return sure(before[1]) if before and before[0] < self.end else ""


def quiet(sound, end):
    """Where the silence before the first word can be cut off: the model would listen to it for nothing."""
    first = next((at for at in range(0, min(end, RATE), 160) if max(map(abs, sound[at : at + 160])) > 0.012), 0)
    return max(0, first - RATE // 5)


class Phrase:
    """What somebody is saying: its sound, and {(where a piece begins, language): (where it ended, its words)}"""

    def __init__(self):
        self.sound, self.known = array.array("f"), {}


class Engine:
    """Reads one piece after another: what is over before what is still being said. `load()` -> (listen(sound, language, begins), stop()).
    `listen` gives the words, or None when it was stopped, and what it had of them until then."""

    def __init__(self, load, workers=1):
        self.news, self.todo, self.now = threading.Condition(), [], {}
        self.up, self.workers, self.broken = 0, workers, 0
        self.count = self.seconds = self.spent = self.slowest = 0
        for n in range(workers):
            threading.Thread(target=self._work, args=(n, load), daemon=True).start()

    def put(self, look):
        with self.news:
            for old in [one for one in self.todo if one.line is look.line and one.rank >= PEEK]:
                self.todo.remove(old)
                old.give(None, 0, 0)  # somebody has talked on: nobody needs that one any more
            if len(self.todo) >= FULL:
                look.give(False, 0, 0)
                return
            self.todo.append(look)
            if look.rank < PEEK and len(self.now) >= self.workers:
                for running, stop in self.now.values():
                    if running.rank >= PEEK:  # a glance at half a sentence makes room for a whole one
                        stop()
                        break
            self.news.notify()

    def forget(self, line):
        """This PC is gone."""
        with self.news:
            self.todo[:] = [one for one in self.todo if one.line is not line]
            for running, stop in self.now.values():
                if running.line is line:
                    stop()

    def _work(self, n, load):
        listen, stop = load()
        with self.news:
            self.up += 1
        while True:
            with self.news:
                while not self.todo:
                    self.news.wait()
                look = min(self.todo, key=lambda one: (one.rank, one.came))
                self.todo.remove(look)
                began = time.monotonic()
                if began - look.came > STALE:
                    look.give(False, 0, began - look.came)
                    continue
                self.now[n] = look, stop
            text = False
            try:
                text, words = listen(look.sound, look.language, look.begins)
                self.broken = 0
                if words:
                    look.phrase.known[look.place] = look.end, words  # also of one that was broken off
            except Exception as problem:  # never what was said, only what went wrong
                self.broken += 1
                print("problem:", type(problem).__name__, flush=True)
            took = time.monotonic() - began
            with self.news:
                del self.now[n]
                self.count += 1
                self.seconds += len(look.sound) / RATE
                self.spent += took
                self.slowest = max(self.slowest, time.monotonic() - look.came)
            look.give(text, took, began - look.came)

    @property
    def well(self):
        return (
            self.up == self.workers
            and self.broken < 5
            and all(time.monotonic() - look.came < 60 for look, _ in list(self.now.values()))
        )

    def report(self):
        """How much there was to do, and nothing about what it was."""
        with self.news:
            line = f"{self.count} looks, {self.seconds:.0f} s of sound, {self.spent / max(1, self.count):.2f} s each, the longest answer {self.slowest:.1f} s"
            self.count = self.seconds = self.spent = self.slowest = 0
        return line


class Keys:
    """{fingerprint of a key: whose it is}, from files in a folder: they are read again when something changes there."""

    def __init__(self, folder):
        self.folder, self.seen, self.known = Path(folder), None, {}

    def owner(self, header):
        now = tuple(
            sorted((str(file), (at := file.stat()).st_mtime_ns, at.st_size) for file in self.folder.glob("*.json"))
        )
        if now != self.seen:
            self.known = {}
            for name, *_ in now:
                try:
                    self.known.update(json.loads(Path(name).read_text("utf-8")))
                except (OSError, ValueError):
                    print("a file with keys cannot be read", flush=True)
            self.seen = now
        kind, _, key = (header or "").partition(" ")
        return (
            self.known.get(hashlib.sha256(key.strip().encode()).hexdigest())
            if kind.lower() == "bearer" and key.strip()
            else None
        )


class Server:
    def __init__(self, engine, keys, languages=("en",), address=""):
        self.engine, self.keys, self.languages, self.address = engine, keys, set(languages), address
        self.lines = {}  # whose they are: the open connections, the oldest first

    async def door(self, line, request):
        """Everything but the WebSocket of somebody with a key is answered here."""
        path = request.path.partition("?")[0]
        if path == "/health":
            return line.respond(
                HTTPStatus.OK if self.engine.well else HTTPStatus.SERVICE_UNAVAILABLE,
                "well\n" if self.engine.well else "not yet\n",
            )
        if path == "/":
            return line.respond(HTTPStatus.OK, ABOUT)
        if path != "/hear":
            return line.respond(HTTPStatus.NOT_FOUND, "There is nothing here.\n")
        line.owner = self.keys.owner(request.headers.get("Authorization"))
        if not line.owner:
            await asyncio.sleep(0.5)
            return line.respond(HTTPStatus.UNAUTHORIZED, "This needs a key.\n")

    async def talk(self, line):
        """One PC, as long as it is connected."""
        loop, phrases, tasks = asyncio.get_running_loop(), {}, set()
        mine = self.lines.setdefault(line.owner, [])
        mine.append(line)
        if len(mine) > LINES:
            await mine[0].close(4000, "too many connections")
        await line.send(json.dumps(dict(hello=1, address=self.address, about=ABOUT.strip())))

        async def answer(number, *piece):
            given = loop.create_future()

            def give(*what):
                loop.call_soon_threadsafe(lambda: given.done() or given.set_result(what))

            self.engine.put(Look(line, *piece, give))
            text, took, waited = await given
            told = (
                dict(skipped=True)
                if text is None
                else dict(busy=True)
                if text is False
                else dict(text=text, took=round(took, 3), waited=round(waited, 3))
            )
            try:
                await line.send(json.dumps(dict(look=number, **told), ensure_ascii=False))
            except ConnectionClosed:
                pass

        try:
            async for message in line:
                if isinstance(message, bytes):
                    phrase = phrases.get(int.from_bytes(message[:4], "little"))
                    if phrase and len(phrase.sound) < LONGEST * RATE:
                        phrase.sound.extend(map(LOUD.__getitem__, message[4:]))
                    continue
                order = json.loads(message)
                if "look" in order:
                    number, start, end = int(order["look"]), max(0, int(order.get("from", 0))), int(order["to"])
                    phrase = phrases.get(int(order["phrase"]))
                    if not phrase or len(phrase.sound) < end:
                        await line.send(json.dumps(dict(look=number, missing=True)))
                        continue
                    language = order.get("language")
                    task = asyncio.create_task(
                        answer(
                            number,
                            phrase,
                            start,
                            end,
                            language if language in self.languages else "en",
                            min(PEEK, max(0, int(order.get("rank", 0)))),
                        )
                    )
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
                elif "phrase" in order:
                    phrases[int(order["phrase"])] = Phrase()
                    while len(phrases) > KEPT:
                        del phrases[next(iter(phrases))]
                elif "forget" in order:
                    phrases.pop(int(order["forget"]), None)
        except (ConnectionClosed, ValueError, KeyError, TypeError):
            pass  # it hung up, or does not speak this language
        finally:
            self.engine.forget(line)
            for task in tasks:
                task.cancel()
            if line in mine:
                mine.remove(line)
            await line.close()

    def serve(self, host, port):
        return serve(
            self.talk,
            host,
            port,
            process_request=self.door,
            compression=None,
            max_size=1 << 18,
            max_queue=64,
            ping_interval=20,
            ping_timeout=20,
            open_timeout=10,
            server_header=None,
        )


def loader(file, threads):
    """The model on the processor. The workers share its weights in memory."""
    import transcribe_cpp as T

    T.set_log_callback(lambda *_: None)

    def load():
        model = T.Model(file, backend="cpu")
        session = model.session(n_threads=threads)

        def listen(sound, language, begins=""):
            try:
                words = " ".join([begins, session.run(sound, language=language, prefix=begins or None).text]).strip()
                return words, words
            except T.OutputTruncated:  # it began to repeat itself: that was no speech
                return "", ""
            except T.Aborted as stopped:
                return None, " ".join([begins, getattr(stopped.partial_result, "text", None) or ""]).strip()

        listen(array.array("f", bytes(4 * RATE)), "en")  # the first look takes longer than all others
        return listen, session.cancel

    with T.Model(file, backend="cpu", metadata_only=True) as about:
        languages = about.capabilities.languages
    return load, languages


async def main():
    load, languages = loader(
        os.environ.get("EAR_MODEL", "/models/Indic-Transcribe-flex-mixed-Q8_0.gguf"),
        int(os.environ.get("EAR_THREADS", "4")),
    )
    engine = Engine(load, int(os.environ.get("EAR_WORKERS", "1")))
    server = Server(engine, Keys(os.environ.get("EAR_KEYS", "/keys")), languages, os.environ.get("EAR_ADDRESS", ""))
    over = asyncio.Event()
    for name in ("SIGTERM", "SIGINT"):
        try:
            asyncio.get_running_loop().add_signal_handler(getattr(signal, name), over.set)
        except NotImplementedError:
            pass  # Windows
    async with server.serve(os.environ.get("EAR_HOST", "0.0.0.0"), int(os.environ.get("EAR_PORT", "8090"))):
        print("listening", flush=True)
        while not over.is_set():
            try:
                await asyncio.wait_for(over.wait(), REPORT)
            except TimeoutError:
                if engine.count:
                    print(engine.report(), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
