"""Short spoken replies with the voice built into Windows. Offline: nothing leaves this PC."""

import ctypes
import re
import time
import uuid
from collections import deque
from difflib import SequenceMatcher

from PySide6.QtCore import QTimer

ASYNC, PURGE, PLAIN = 1, 2, 16
VOICE, IVOICE = "96749377-3391-11d2-9ee3-00c04f797396", "6c44df74-72b9-4992-a1ec-ef996e0422d4"
SPEAK, SET_RATE, SET_VOLUME, WAIT = 20, 28, 30, 32  # places in ISpVoice


def short(text, limit=160):
    """The first sentence or two, without links, so a reply never turns into a reading."""
    text = " ".join(re.sub(r"https?://\S+", "", text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(mark) for mark in (". ", "? ", "! "))
    return cut[: end + 1] if end > 20 else cut.rsplit(" ", 1)[0]


_KEY = (
    r"(?<!zip )(?<!post )(?<!postal )(?<!area )(?<!country )(?<!error )(?<!promo )\b(?:codes?|pin|otp|tan|passcode|password|passwort|kennwort|cvv|cvc|"
    r"mot de passe|contraseña)\b"
)
_NUMBER = r"\d(?:[ -]?\d){3,}"
_SECRET = re.compile(
    rf"(?P<a>{_KEY}\D{{0,24}}){_NUMBER}|{_NUMBER}(?P<b>\D{{0,24}}{_KEY})|(?<!\d)\d(?:[ -]?\d){{12,18}}(?!\d)", re.I
)


def aloud(text):
    """What may be heard by everybody in the room: codes and card numbers stay on the screen."""
    return _SECRET.sub(lambda m: (m["a"] or "") + "on the screen" + (m["b"] or ""), text)


def words(text):
    return re.findall(r"[^\W_]+", text.casefold().replace("'", "").replace("’", ""))


def without_echo(heard, said):
    """What the user said, when the microphone also heard Freefall talk. "" when it was only Freefall."""
    spoken = words(said)
    marks = [m for m in re.finditer(r"[^\W_]+(?:['’][^\W_]+)*", heard)]
    mine = [words(m[0])[0] for m in marks]
    if not spoken or not mine:
        return heard
    match = SequenceMatcher(None, mine, spoken, autojunk=False)
    echo = set()
    for block in match.get_matching_blocks():
        # One word in common proves nothing, unless it is all that was heard.
        if block.size >= 2 or (block.size and len(mine) <= 2 and len(spoken) > 0):
            echo.update(range(block.a, block.a + block.size))
    if len(echo) < min(2, len(mine)):
        return heard
    # A misheard word in the middle of the echo is echo too.
    inside = range(min(echo), max(echo) + 1)
    if len(echo) >= 0.6 * len(inside):
        echo.update(inside)
    left = [n for n in range(len(mine)) if n not in echo]
    if len(left) <= max(1, 0.15 * len(mine)) and not (
        len(left) == 1 and mine[left[0]] in ("stop", "wait", "cancel", "no", "yes")
    ):
        return ""
    # The longest run of the user's own words, with its punctuation.
    runs, start = [], left[0]
    for a, b in zip(left, left[1:] + [None]):
        if b != a + 1:
            runs.append((start, a))
            start = b
    first, last = max(runs, key=lambda r: r[1] - r[0])
    end = marks[last + 1].start() if last + 1 < len(marks) else len(heard)
    return heard[marks[first].start() : end].strip()


def interrupts(heard, said):
    """Whether the words of a phrase so far show that somebody talks into what Freefall says. Its own voice may be misheard, and the last word cut off."""
    own = {word[:3] for word in words(said)}
    left = [word for word in words(without_echo(heard, said)) if word[:3] not in own]
    return len(left) > 1 or any(word in ("stop", "wait", "cancel", "pause", "no", "yes") for word in left)


class Spoken:
    """Talks without blocking. `said` keeps the last replies, so their echo is never taken for a command."""

    rate, volume = 1, 100  # -10 to 10, and 0 to 100
    on = False  # off: nothing is ever heard. What would be said is only kept for “say that again”

    def __init__(self, parent=None):
        self.voice = None
        self.said = deque(maxlen=6)
        self.last = self.rest = ""  # the last text in full, and what was left out of it
        self.until = self.ended = 0.0
        self.clock = QTimer(parent, interval=100, timeout=self.look)

    def look(self):
        if not self.busy:
            self.ended = time.monotonic()
            self.clock.stop()

    def _call(self, place, types, *values):
        table = ctypes.cast(self.voice, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[place])(self.voice, *values)

    def start(self):
        if self.voice or not self.on:
            return
        ctypes.windll.ole32.CoInitializeEx(None, 2)
        made = ctypes.c_void_p()
        if (
            ctypes.windll.ole32.CoCreateInstance(
                uuid.UUID(VOICE).bytes_le, None, 23, uuid.UUID(IVOICE).bytes_le, ctypes.byref(made)
            )
            == 0
        ):
            self.voice = made
            self.tune()

    def tune(self):
        """Use another `rate` or `volume` from the next sentence on."""
        if self.voice:
            self._call(SET_RATE, (ctypes.c_long,), self.rate)
            self._call(SET_VOLUME, (ctypes.c_ushort,), self.volume)

    @property
    def busy(self):
        """True while Freefall is talking."""
        try:
            return bool(self.voice) and self.until > 0 and self._call(WAIT, (ctypes.c_ulong,), 0) != 0
        except OSError:
            return False

    def say(self, text, limit=160):
        """Say it now. Something newer always replaces what is being said."""
        if not self.on:
            self.last, self.rest = text, ""  # whoever says it shows all of it
            return
        self.last = aloud(text)
        text = short(self.last, limit)
        whole = short(self.last, len(self.last) + 1)
        self.rest = whole[len(text) :].strip() if len(text) < len(whole) else ""
        if not text:
            return
        if len(self.rest) > 40:
            text += " There is more. Say “read on”."
        self.start()
        if self.voice:
            try:
                began = (
                    self._call(
                        SPEAK, (ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p), text, ASYNC | PURGE | PLAIN, None
                    )
                    >= 0
                )
            except OSError:
                began = False
            if not began:  # no loudspeaker: the text is shown, and nothing heard is an echo of it
                self.voice, self.until = None, 0.0
                return
            self.said.append((time.monotonic(), text))
            self.until = time.monotonic()
            self.clock.start()

    def echo(self):
        """Everything said lately enough to be in the microphone's last phrase."""
        now = time.monotonic()
        return " ".join(text for at, text in self.said if now - at < 45)

    def hush(self):
        """Stop talking, keep the voice."""
        if self.voice and self.until:
            try:
                self._call(SPEAK, (ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_void_p), "", ASYNC | PURGE | PLAIN, None)
            except OSError:
                pass
            if self.clock.isActive():
                self.ended = time.monotonic()
                self.clock.stop()
        self.until = 0.0

    def stop(self):
        self.hush()
        voice, self.voice = self.voice, None
        if voice:
            table = ctypes.cast(voice, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(voice)
