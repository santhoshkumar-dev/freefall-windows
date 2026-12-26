"""Sarvam AI as the ear: English and 22 languages of India, over a live connection. It is paid by the second of sound that is sent, so only the sound of somebody who talks is.

It has the same handles as `far_ear.Line`, so everything that `far_ear.Far` keeps on this PC stays here with it as well: passwords, codes, and what is said while Freefall sleeps.
While somebody talks it sends words on the way. The finished words, with English in Latin letters, come about 0.15 s after they have stopped (measured 2026-12-26).
A PC with the Freefall plan has no key for it: `Gateway` goes through our own gateway (server/gate/gate.py), which takes the seconds from the credits of the account.
"""

from __future__ import annotations

import json
import queue
import threading
from urllib.parse import urlencode

from .far_ear import AWAY, Gone, small

NAME = (
    "sarvam"  # what stands in the settings instead of the address of a server. For the Freefall plan it is office.NAME
)
BASE = "https://api.sarvam.ai"  # its key is kept under this name
WAY = "wss://api.sarvam.ai/speech-to-text-realtime/ws?"
KNOWN = set("en hi bn kn ml mr or pa ta te gu ur ne kok ks sd sa sat mni brx mai doi as".split())
STILL = 25.0  # seconds after which it is told that somebody is still there: it hangs up after 60
SLOW = 5.0  # seconds for the finished words
TRIES = (
    0.3,
    8.0,
    60.0,
)  # seconds between two attempts to connect: the first, the longest, and when the key is not accepted
MOST = 50  # hints that it takes, of up to 64 letters
REFUSED = "Sarvam does not accept the key of this PC, or its credits are used up."
USED_UP = "Your credits are used up. Somebody can add some in the settings, on the page Plan."
UNKNOWN = "This PC is not connected to your account any more. Somebody can connect it again in the settings, on the page Plan."


def language(code):
    """ "auto": it finds out by itself what is spoken, in every phrase anew. That is even better for who mixes languages: told that all is Tamil it wrote “stop” in Tamil letters,
    and 18 of 20 short English commands were right instead of 20 (2026-12-26). The dialects of Hindi that it does not know are Hindi to it."""
    return code if code == "auto" else (code if code in KNOWN else "hi") + "-IN"


class Phrase:
    def __init__(self, turn):
        self.turn, self.sound, self.words, self.whole, self.over = turn, bytearray(), "", None, False


class Line:
    settles = (
        True  # its finished words are better than those on the way: local_ear.py asks once more when a phrase is over
    )
    HEAD, SIGN = "api-subscription-key", ""  # how it is told the key
    REFUSALS = dict.fromkeys((401, 402, 403, 1003), REFUSED)  # what it says no with, and what that means

    def __init__(self, key, code, hints=lambda: (), way=WAY):
        self.key, self.way, self.hints = key, way, hints
        self.asked = dict(
            language_code=language(code),
            model="saaras:v4",
            mode="codemix",
            stream_type="fast",
            endpointing="manual",
            encoding="mulaw",
            sample_rate=16000,
        )
        self.news, self.out = threading.Condition(), queue.SimpleQueue()
        self.socket, self.round, self.over, self.refused, self.refusal = None, 0, False, False, REFUSED
        self.number, self.turns, self.phrases, self.last = 0, 0, {}, None
        self.seconds = 0.0  # of sound that was sent, and that somebody pays for
        small(bytes(3200))  # the first time takes longer, and it is not to be the first word
        for work in (self._run, self._write):
            threading.Thread(target=work, daemon=True).start()

    # ---- the network

    def _run(self):
        from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
        from websockets.sync.client import connect

        wait = TRIES[0]
        while not self.over:
            hints = [one[:64] for one in dict.fromkeys(self.hints())][:MOST]
            line = None
            try:
                line = connect(
                    self.way
                    + urlencode(self.asked | (dict(keyterms=json.dumps(hints, ensure_ascii=False)) if hints else {})),
                    additional_headers={self.HEAD: self.SIGN + self.key},
                    user_agent_header="Freefall/1",
                    compression=None,
                    open_timeout=8,
                    close_timeout=1,
                )
                if json.loads(line.recv(timeout=8)).get("event") != "session.begin":
                    raise ValueError
                with self.news:
                    self.socket, self.refused, self.turns, self.last = line, False, 0, None
                    self.round += 1
                    self.phrases.clear()
                    self.news.notify_all()
                wait = TRIES[0]
                for message in line:
                    self._heard(json.loads(message))
            except (OSError, ValueError, WebSocketException) as problem:
                code = (
                    problem.response.status_code
                    if isinstance(problem, InvalidStatus)
                    else getattr(getattr(problem, "rcvd", None), "code", 0)
                    if isinstance(problem, ConnectionClosed)
                    else 0
                )
                self.refused, self.refusal = code in self.REFUSALS, self.REFUSALS.get(code, REFUSED)
            if line:
                line.close()
            with self.news:
                self.socket = None
                self.round += 1
                self.phrases.clear()
                self.last = None
                self.news.notify_all()
                self.news.wait_for(lambda: self.over, TRIES[2] if self.refused else wait)
            wait = min(TRIES[1], wait * 2)

    def _heard(self, told):
        with self.news:
            phrase = next((one for one in self.phrases.values() if one.turn == told.get("utterance_idx", -1)), None)
            if phrase and told["event"] == "transcript.partial":
                phrase.words = told.get("text") or phrase.words
            elif phrase and told["event"] == "transcript.final":
                phrase.whole = told.get("text") or ""
            self.news.notify_all()

    def _write(self):
        from websockets.exceptions import WebSocketException

        while True:
            try:
                item = self.out.get(timeout=STILL)
            except queue.Empty:
                item = self.round, '{"event": "ping"}'
            if item is None:
                return
            line = self.socket
            if line and item[0] == self.round:
                try:
                    line.send(item[1])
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

    def _end(self, phrase):
        if phrase and not phrase.over:
            phrase.over = True
            self._put('{"event": "speech_end"}')

    def _new(self):
        self._end(self.last)
        self.number += 1
        self.last = self.phrases[self.number] = Phrase(self.turns)
        self.turns += 1
        while len(self.phrases) > 3:
            del self.phrases[next(iter(self.phrases))]
        self._put('{"event": "speech_start"}')
        return self.number

    def _add(self, phrase, pcm):
        phrase.sound += pcm
        self.seconds += len(pcm) / 32000
        for at in range(0, len(pcm), 6400):  # it takes no more than half a second at once
            self._put(small(pcm[at : at + 6400]))

    def begin(self, pcm):
        """Somebody has begun to talk: what follows goes there at once. Its number, or 0 when there is no connection."""
        with self.news:
            if not self.up:
                return 0
            before = self.last
            number = self._new()
            if before and before.over and before.sound and pcm.startswith(bytes(before.sound)):
                self.last.words = before.words  # they went on after a pause: what is known of it is still true
            self._add(self.last, pcm)
            return number

    def so_far(self, number):
        with self.news:
            return phrase.words if (phrase := self.phrases.get(number)) else ""

    def settle(self, number):
        """Let the finished words of this phrase come. What is said after that is a new one."""
        with self.news:
            phrase = self.phrases.get(number)
            if not phrase or phrase.over:
                return False
            self._end(phrase)
            return True

    def spent(self):
        """The seconds that were sent since it was asked the last time."""
        with self.news:
            seconds, self.seconds = self.seconds, 0.0
            return seconds

    def more(self, number, pcm):
        with self.news:
            phrase = self.phrases.get(number)
            if phrase and not phrase.over:
                self._add(phrase, pcm)

    def look(self, pcm, start, end, language, rank, hurry=lambda: False):
        """The words of a phrase: those on the way while it goes on (`rank` 1 and 2), the finished ones when it is over."""
        if start:
            return ""  # it takes a long phrase in one piece
        with self.news:
            if not self.up:
                raise Gone(self.refusal if self.refused else AWAY)
            phrase = next(
                (
                    one
                    for one in reversed(self.phrases.values())
                    if one.sound[: len(pcm)] == pcm or not one.over and one.sound and pcm[: len(one.sound)] == one.sound
                ),
                None,
            )
            if phrase and not phrase.over:
                if len(phrase.sound) < len(pcm):
                    self._add(phrase, pcm[len(phrase.sound) :])
                if rank:
                    return phrase.words
            elif not phrase:  # it was kept here until now, such as a call while Freefall sleeps
                self._new()
                phrase = self.last
                self._add(phrase, pcm)
            self._end(phrase)
            turn = self.round
            self.news.wait_for(lambda: phrase.whole is not None or self.round != turn or self.over, SLOW)
            if phrase.whole is None and self.round != turn:
                raise Gone(self.refusal if self.refused else AWAY)
            return phrase.words if phrase.whole is None else phrase.whole


class Gateway(Line):
    """The same service with the credits of an account, and with the key that this PC got when it was connected to it."""

    HEAD, SIGN = "Authorization", "Bearer "
    REFUSALS = {401: UNKNOWN, 4401: UNKNOWN, 402: USED_UP, 4402: USED_UP}
