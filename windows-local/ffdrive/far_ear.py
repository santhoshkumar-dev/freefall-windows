"""The ear on a server: the speech model runs there (server/ear.py), so this PC needs none, and no graphics card.

Only the sound of somebody who talks goes there, while they talk, and raw words come back. What must stay on this PC does:
- while Freefall asks for a password or a code, this PC listens by itself, with the speech model when it has one, else with the recogniser of Windows (windows_ear.py),
- while it sleeps, this PC waits for its name. Only what sounds like that goes to the server,
- names on the screen and the user's own words are compared here, as with the ear on this PC.
When the server is away, this PC goes on: with the speech model when it has one, else it still knows its name and “stop”.
"""

from __future__ import annotations

import json
import queue
import re
import socket
import ssl
import threading
import time
from collections import OrderedDict
from urllib.parse import urlsplit

import numpy as np

from . import indic_ear, windows_ear
from .mind import STOP, bare

KEPT = 3  # phrases of which it is known here what the server has
SLOW = 12.0  # seconds after which an answer does not come any more
BACK = 1.5  # so long a phrase waits for a connection that has just broken off
TRIES = 0.3, 8.0  # seconds between two attempts to connect: the first, and the longest
PEEK = 2
AWAY = "I can't reach the speech server. Is the internet on? Meanwhile I only know my name and “stop”."
AWAY_HERE = "The speech server does not answer, so this PC listens by itself."
AGAIN = "I hear everything again."
REFUSED = "The speech server does not know the key of this PC."
UNSURE = "I did not get that for sure. Please say it slowly: Alpha for A, Bravo for B, and capital before a big letter."


class Gone(OSError):
    """The server is away right now."""


def small(pcm):
    """16-bit sound in half the size, as µ-law. It hears just as well with it: 166 and 165 of 195 English sentences, 31.6 and 32.0 % of the words wrong in Tamil."""
    sound = np.frombuffer(pcm[: len(pcm) // 2 * 2], "<i2").astype(np.int32)
    size = np.minimum(np.abs(sound), 32635) + 132
    step = np.log2(size).astype(np.int32) - 7
    return (~((sound < 0) << 7 | step << 4 | (size >> step + 3) & 15) & 255).astype(np.uint8).tobytes()


class Line:
    """The connection. It lives in threads of its own, so that neither the microphone nor anybody else ever waits for the network."""

    def __init__(self, server, key, address="", keep=lambda address: None):
        where = urlsplit(server)
        self.safe, self.host = where.scheme in ("https", "wss"), where.hostname
        self.port = where.port or (443 if self.safe else 80)
        self.key, self.address, self.keep = key, address, keep  # the way that is shorter than the one by its name
        self.news = threading.Condition()
        self.out = queue.SimpleQueue()
        self.socket, self.round, self.over, self.refused = None, 0, False, False
        self.number, self.phrase, self.sent, self.answers = 0, 0, OrderedDict(), {}
        self.direct, self.took = False, (0.0, 0.0)
        small(bytes(3200))  # the first time takes longer, and it is not to be the first word
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._write, daemon=True).start()

    # ---- the network

    def _open(self, address=""):
        from websockets.sync.client import connect

        plain = socket.create_connection((address or self.host, self.port), 4)
        try:
            plain.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            line = connect(
                f"{'wss' if self.safe else 'ws'}://{self.host}:{self.port}/hear",
                sock=plain,
                ssl=ssl.create_default_context() if self.safe else None,
                server_hostname=self.host if self.safe else None,
                additional_headers={"Authorization": f"Bearer {self.key}"},
                user_agent_header="Freefall/1",
                compression=None,
                open_timeout=6,
                ping_interval=20,
                ping_timeout=15,
                close_timeout=1,
                max_size=1 << 20,
            )
            return line, json.loads(line.recv(timeout=5))
        except BaseException:
            plain.close()
            raise

    def _dial(self):
        """Straight to the server when its address is known: its name may lead over another continent. The certificate is checked for the name either way."""
        from websockets.exceptions import WebSocketException

        self.direct = False
        if self.address:
            try:
                line, _ = self._open(self.address)
                self.direct = True
                return line
            except (OSError, ValueError, WebSocketException):
                pass  # it has moved, or the way is closed
        line, hello = self._open()
        address = str(hello.get("address") or "")
        if address:
            try:
                better, _ = self._open(address)
                line.close()
                line, self.direct = better, True
                if address != self.address:
                    self.address = address
                    self.keep(address)
            except (OSError, ValueError, WebSocketException):
                pass
        return line

    def _run(self):
        from websockets.exceptions import InvalidStatus, WebSocketException

        wait = TRIES[0]
        while not self.over:
            try:
                line = self._dial()
            except (OSError, ValueError, WebSocketException) as problem:
                self.refused = isinstance(problem, InvalidStatus) and problem.response.status_code == 401
                with self.news:
                    self.news.notify_all()
                    self.news.wait_for(lambda: self.over, wait)
                wait = min(TRIES[1], wait * 2)
                continue
            wait = TRIES[0]
            with self.news:
                self.socket, self.refused = line, False
                self.round += 1
                self.sent.clear()  # a new connection knows nothing of the old one
                self.news.notify_all()
            try:
                for message in line:
                    told = json.loads(message)
                    with self.news:
                        if told.get("look") in self.answers:
                            self.answers[told["look"]] = told
                            self.news.notify_all()
            except (OSError, ValueError, WebSocketException):
                pass
            with self.news:
                self.socket = None
                self.round += 1
                self.sent.clear()
                self.news.notify_all()

    def _write(self):
        from websockets.exceptions import WebSocketException

        while (item := self.out.get()) is not None:
            turn, message = item
            line = self.socket
            if line and turn == self.round:
                try:
                    line.send(message)
                except (OSError, WebSocketException):
                    pass  # `_run` notices it as well

    @property
    def up(self):
        return self.socket is not None

    def back(self, seconds):
        """Wait a moment for the connection. Whether it is there."""
        with self.news:
            return self.news.wait_for(lambda: self.up or self.over or self.refused, seconds) and self.up

    def close(self):
        with self.news:
            self.over, line = True, self.socket
            self.news.notify_all()
        self.out.put(None)
        if line:
            line.close()

    # ---- phrases. All of this is called with `news` held

    def _put(self, message):
        self.out.put((self.round, message))

    def _new(self):
        self.phrase += 1
        self.sent[self.phrase] = bytearray()
        while len(self.sent) > KEPT:
            self.sent.popitem(last=False)
        self._put(json.dumps(dict(phrase=self.phrase)))
        return self.phrase

    def _add(self, number, pcm):
        self.sent[number] += pcm
        head, sound = number.to_bytes(4, "little"), small(pcm)
        for at in range(0, len(sound), 1 << 16):
            self._put(head + sound[at : at + (1 << 16)])

    def begin(self, pcm):
        """Somebody has begun to talk: what follows goes to the server at once. Its number, or 0 when the server is away."""
        with self.news:
            if not self.up:
                return 0
            number = self._new()
            self._add(number, pcm)
            return number

    def more(self, number, pcm):
        with self.news:
            if number in self.sent:
                self._add(number, pcm)

    def look(self, pcm, start, end, language, rank, hurry=lambda: False):
        """The words in the samples `start` to `end` of a phrase. "" when something newer came in between, or `hurry` tells that something more important waits."""
        with self.news:
            if not self.up:
                raise Gone(REFUSED if self.refused else AWAY)
            for number, there in reversed(self.sent.items()):
                size = min(len(there), len(pcm))
                if size and there[:size] == pcm[:size]:
                    if size < len(pcm):
                        self._add(number, pcm[size:])
                    break
            else:
                number = self._new()
                self._add(number, pcm)
            self.number += 1
            mine, turn = self.number, self.round
            self.answers[mine] = None
            self._put(
                json.dumps(
                    dict(look=mine, phrase=number, to=end, language=language, rank=rank)
                    | ({"from": start} if start else {})
                )
            )
            late = time.monotonic() + SLOW
            while not (self.answers[mine] or self.round != turn or self.over) and time.monotonic() < late:
                self.news.wait(0.05 if rank >= PEEK else late - time.monotonic())
                if rank >= PEEK and not self.answers[mine] and hurry():
                    del self.answers[mine]
                    return ""  # the server breaks it off as soon as the next look comes
            told, line = self.answers.pop(mine), self.socket
        if told and "text" in told:
            self.took = told.get("took", 0), told.get("waited", 0)
            return told["text"]
        if told and told.get("skipped"):
            return ""
        if not told and turn == self.round and line:
            line.close()  # it hangs: a new connection may do better
        raise Gone(AWAY)


class Near:
    """What this PC can do by itself."""

    def __init__(self, language, whole=indic_ear.there, windows=windows_ear.Windows):
        self.language, self.lock, self.model = language, threading.Lock(), None
        self.has = whole()
        self.windows = None if self.has else windows()

    def whole(self):
        """The speech model on this PC, when there is one. It is loaded when it is needed for the first time."""
        with self.lock:
            if self.has and not self.model:
                try:
                    self.model = indic_ear.Indic(False, self.language)
                except OSError:
                    try:
                        self.model = indic_ear.Indic(True, self.language)
                    except OSError:
                        self.has, self.windows = False, windows_ear.Windows()
            return self.model

    def heard(self, kind, pcm):
        """(words, how sure) with what Windows brings along."""
        text, sure = self.windows.heard(kind, pcm) if self.windows else ("", 0.0)
        return " ".join(text.replace("...", " ").split()), sure

    def close(self):
        for one in (self.model, self.windows):
            if one:
                one.close()


def spelled(text):
    """Whether this can have been spelled: behind “capital” stands a letter, behind “double” a letter or a digit."""
    letter = "|".join(windows_ear.NATO)
    return not re.search(
        rf"\bcapital\b(?! (?:{letter})\b)|\bdouble\b(?! (?:{letter}|{'|'.join(windows_ear.DIGITS)})\b)", text
    )


class Far(indic_ear.Indic):
    """The same ear with the model on a server. `here`: nothing that is said may leave this PC now. `rank`: 0 a phrase is over, 1 a pause, 2 somebody talks on."""

    def __init__(self, line, near, language="ta", here=lambda: False, tell=lambda text: None):
        self.line, self.near, self.language, self.here, self.tell = line, near, language, here, tell
        self.words, self.rank, self.hurry, self.excuse = "", lambda: 0, lambda: False, ""
        self.stream, self.alone, self.settles = 0, False, getattr(line, "settles", False)
        self.apart = False  # this phrase is much quieter than the user: only the name of Freefall lets it through
        line.back(4)  # it begins without a server as well, and says so with the first phrase

    def close(self):
        self.line.close()
        self.near.close()

    # ---- the microphone: called for every tenth of a second, and never waits

    def begin(self, frames):
        self.stream = 0 if self.here() else self.line.begin(b"".join(frames))

    def more(self, frame):
        if self.stream:
            if self.here():
                self.stream = 0
            else:
                self.line.more(self.stream, frame)

    def so_far(self):
        """The words on the way of what is being said."""
        return self.line.so_far(self.stream) if self.stream else ""

    def settle(self):
        """That may have been all: the finished words are to come already. Whether they will."""
        return bool(self.stream and not self.here() and self.line.settle(self.stream))

    # ---- the words

    def ask(self, sound, language=""):
        start, end = self.span
        return self.line.look(self.pcm, start, end, language or self.language, self.rank(), self.hurry)

    def _far(self, pcm, names):
        self.pcm = pcm
        return super().read(pcm, names)

    def _whole(self, pcm, names):
        """With the speech model on this PC."""
        model = self.near.whole()
        model.words, model.asked = self.words, self.asked
        text = model.read(pcm, names)
        self.latin = model.latin
        return text

    def read(self, pcm, names=()):
        self.latin, self.excuse = "", ""
        if self.here() or self.apart:
            return self._secret(pcm, names) if self.asked() and self.here() else self._asleep(pcm, names)
        for last in (False, True):
            try:
                found = self._far(pcm, names)
            except Gone as problem:
                if last or not self.line.back(BACK):
                    return self._alone(pcm, names, str(problem))
            else:
                if self.alone:
                    self.alone = False
                    self.tell(AGAIN)
                return found

    def _secret(self, pcm, names):
        """A password or a code: this PC alone."""
        if self.near.whole():
            return self._whole(pcm, names)
        text, sure = self.near.heard("spell", pcm)
        if sure < windows_ear.LETTERS or not spelled(text):
            self.excuse = UNSURE
            return "", 0.0
        return text, indic_ear.SURE

    def _asleep(self, pcm, names):
        """Only its name wakes it up. What does not sound like that stays here."""
        if self.near.whole():
            return self._whole(pcm, names)
        text, sure = self.near.heard("call", pcm)
        if bare(text) in STOP:
            return (text, indic_ear.SURE) if sure >= windows_ear.ALONE else ("", 0.0)
        if sure < windows_ear.CALLS:
            return "", 0.0
        try:
            return self._far(pcm, names)
        except Gone:
            return (text, indic_ear.SURE) if sure >= windows_ear.ALONE else ("", 0.0)

    def _alone(self, pcm, names, why):
        """The server is away."""
        if self.near.whole():
            if not self.alone:
                self.tell(f"{why} This PC listens by itself." if self.line.refused else AWAY_HERE)
            self.alone = True
            return self._whole(pcm, names)
        text, sure = self.near.heard("call", pcm)
        if not self.alone:
            self.tell(why if why == AWAY else f"{why} Meanwhile I only know my name and “stop”.")
        self.alone, self.excuse = True, " "  # nobody has to be told as well that they were not understood
        return (text, indic_ear.SURE) if sure >= windows_ear.ALONE else ("", 0.0)
