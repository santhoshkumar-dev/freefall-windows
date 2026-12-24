"""The ear on this PC: finds each phrase and writes it down with Whisper. No sound leaves the computer.

The parent owns the microphone and every desktop action. A phrase is read at the first short pause, so its
words are usually ready when it is over, and "stop" is passed on at once. Nothing heard is kept or logged.
"""
from __future__ import annotations

import array
import ctypes as c
import json
import re
import struct
import sys
import threading
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ffdrive.mind import HOLD, QUIET, STOP, bare, quick

FRAME = 3200        # 100 ms of 16 kHz mono PCM
LOOK = 2            # frames of quiet after which the words are read, in case that was all
SURE = 3            # frames that end a phrase which is a complete, known command
PAUSE = 5           # frames that end any other phrase
WAIT = 12           # frames that end a sentence which is clearly not finished: "open Notepad and"
LEAD = 5            # frames kept from before the voice was noticed
SHORTEST = 2        # voiced frames. Anything less is a click or a cough
LONGEST = 270       # 27 s. Whisper reads 30 at a time; a longer phrase goes on as the next one
PEEK = 10           # frames between two looks at the words while somebody talks on
LATE = 25.0         # seconds after which a phrase is too old to act on
FAR = .2            # a phrase this much quieter than the user is a radio, or somebody across the room
FADES = 20.0        # seconds of silence after which it counts all the same: maybe the loud one was the helper
ROOM = 620          # characters of names that Whisper looks at. Of more it would forget the first ones
AT_ONCE = STOP | HOLD | QUIET
INVENTED = {"thank you", "thanks for watching", "thank you for watching", "thank you very much", "you", "bye", "beep", "the end", "music"}
PLAIN = ("Freefall, open Edge. Open Notepad and note these things. Search YouTube. Research on Wikipedia. "
         "WhatsApp, Gmail, Calculator, File Explorer, Settings.")


# ---- sound and text

def loudness(frame):
    """How loud a frame is (root mean square)."""
    sound = array.array("h", frame)
    return (sum(v * v for v in sound) / max(1, len(sound))) ** .5


def once(text, seconds):
    """Whisper repeats a short phrase while silence follows it: "Go back. Go back. Go". Said once, it is written once.

    Somebody who really says it twice takes twice as long."""
    words = text.split()
    key = [re.sub(r"\W", "", word).casefold() for word in words]
    if sum(map(len, key)) < 17 * seconds:
        return text
    for n in range(1, len(words)):
        if words[n - 1][-1] in ".!?," and all(word == key[i % n] or (i == len(key) - 1 and key[i % n].startswith(word)) for i, word in enumerate(key)):
            return " ".join(words[:n])
    return text


def unfinished(text):
    """The sentence cannot end here, so a pause is only a pause."""
    text = text.strip()
    if text[-1:] in ".!?" and not text.endswith("..."):
        return False
    return text.endswith((",", "...", "…", "-", ":")) or bool(re.search(
        r"\b(?:and|then|also|the|a|an|to|of|with|for|or|but|about|from|my|your|into|because|that|is|are|called|named|saying)$", text, re.I))


def meant(text, sure):
    """False for what Whisper writes when it hears a noise. A number is a code, or something on the screen."""
    if not re.search(r"[^\W\d_]", text):
        digits = len(re.findall(r"\d", text))
        return sure >= .35 if digits > 3 else sure >= .5 and digits > 0
    return sure >= .35 and bare(text) not in INVENTED


def frames_of(seconds):
    """How long a pause ends a phrase, as the user set it: half a second to four. 0 or nothing: as it is."""
    try:
        return min(40, max(5, round(float(seconds) * 10))) if float(seconds) > 0 else PAUSE
    except ValueError:
        return PAUSE


def own_words(path, limit=60):
    """The user's own words, the newest last. Read again for every phrase, so a new one counts at once."""
    try:
        return [word for line in Path(path).read_text("utf-8").splitlines() if (word := line.strip())][-limit:] if path else []
    except (OSError, ValueError):
        return []


def hints(names, words):
    """What Whisper reads before it listens. The names come last and in a sentence, where they help most: "Kaveen Anna", not "Kavi Nana"."""
    own = ""
    for word in reversed(words):
        if len(own) + len(word) > ROOM * .4:
            break
        own = f"{word}, {own}" if own else f"{word}."
    text = PLAIN
    for name in names:
        if len(text) + len(name) + len(own) + 8 > ROOM:
            break
        text += f" Open {name}."
    return f"{text} {own}".strip().replace("\0", "").encode("utf-8", "ignore")


FRAME_OF_WINDOW = {"minimize", "maximize", "restore", "close", "back", "refresh", "app bar", "tab bar", "new tab", "close tab", "search tabs"}


def names_of(entries, limit=25):
    """Names a person might say, from the controls of a window: chats, links, tabs and buttons."""
    found = []
    for entry in entries:
        name = re.split(r"[,|(\[]|\s\d|\s[-–·•]\s|:\s", entry["title"].strip())[0].strip()
        if 2 < len(name) <= 32 and len(name.split()) <= 4 and not re.search(r"\d{2}|[/\\@=<>{}]", name) and re.search(r"[^\W\d_]{2}", name) and name not in found \
                and name.lower() not in FRAME_OF_WINDOW \
                and not re.fullmatch(r"(?i)pin|otp|code|password", name.split()[0]):
            found.append(name)
    return found[:limit]


def on_screen(own):
    """The names in the window in front, for Whisper's spelling. They stay in this process."""
    from ffdrive import names, window_actions as WA
    try:
        win = next(iter(WA.app_windows(own)), None)
        if not names.usable(win, own):
            return []
        return names_of(e for e in names.visible(win) if e["kind"] in names.PRESSABLE | {names.TEXT})
    except (OSError, ValueError):
        return []


# ---- phrases

class Phrase:
    def __init__(self, frames):
        self.frames, self.voiced, self.quiet = frames, 1, 0
        self.ended, self.done, self.began = 0.0, False, time.monotonic()
        self.seen, self.looked = 0, len(frames)     # voiced frames covered by `text`, frames at the last look
        self.text, self.sure, self.names = "", 0.0, ()
        self.levels = []

    @property
    def level(self):
        """The loudness of the voice in it, whatever pauses it has."""
        return sorted(self.levels)[int(len(self.levels) * .7)] if self.levels else 0.0


class Ear:
    """`feed` takes the sound in one thread, `work` writes the words down in another."""

    def __init__(self, detector, notify, names=lambda: (), pause=PAUSE):
        self.detector, self.notify, self.names, self.pause = detector, notify, names, pause
        self.lead, self.todo = deque(maxlen=LEAD), deque()
        self.now, self.busy, self.over = None, False, False
        self.usual = deque(maxlen=7)        # how loud the user has been: (when, level)
        self.news = threading.Condition()

    def feed(self, frame):
        with self.news:
            now = self.now if self.now and not self.now.done else None
            voice = self.detector.speech(frame, bool(now))
            if not now:
                self.now = None
                self.lead.append(frame)
                if not voice:
                    return
                self.now = now = Phrase(list(self.lead))
                self.lead.clear()
                self.todo.append(now)
                self.notify("hearing")
                threading.Thread(target=self.learn, args=(now,), daemon=True).start()
            else:
                now.frames.append(frame)
                now.voiced += bool(voice)
                now.quiet = 0 if voice else now.quiet + 1
                known = now.seen == now.voiced
                if (now.quiet >= (SURE if known and quick(now.text) else self.pause + WAIT - PAUSE if known and unfinished(now.text) else self.pause)
                        or len(now.frames) >= LONGEST):
                    self.now, now.ended = None, time.monotonic()
                    self.detector.reset()
                    self.notify("quiet")
                    if now.voiced < SHORTEST:
                        self.drop(now)
                    elif known:
                        self.finish(now)
            if voice:
                now.levels.append(loudness(frame))
            self.news.notify_all()

    def faint(self, phrase):
        """Much quieter than the user was a moment ago. Their name for Freefall and "stop" count from any distance."""
        now = time.monotonic()
        known = sorted(level for at, level in self.usual if now - at < 180)
        fades = 1 - (now - self.usual[-1][0]) / FADES if known else 0
        return fades > 0 and phrase.level < FAR * fades * known[len(known) // 2] and bare(phrase.text) not in AT_ONCE \
            and not re.search(r"\bfree ?fall\b", phrase.text, re.I)

    def learn(self, phrase):
        phrase.names = self.names()

    def job(self):
        """The next phrase to read: a finished one first, then the one that is being said."""
        for phrase in self.todo:
            if phrase.ended:
                return phrase
            if phrase.voiced > phrase.seen and phrase.voiced >= SHORTEST and (
                    phrase.quiet >= LOOK or len(phrase.frames) - phrase.looked >= PEEK):
                return phrase
        return None

    def work(self, write):
        """`write(pcm, names)` -> (words, how sure). Runs until `close`."""
        while True:
            with self.news:
                while not (phrase := self.job()):
                    if self.over:
                        return
                    self.news.wait()
                self.busy = True
                if phrase.ended and time.monotonic() - phrase.ended > LATE:
                    self.notify("notice", text="That was too long ago. Please say it again.")
                    self.drop(phrase)
                    self.busy = False
                    continue
                pcm, seen, voiced = b"".join(phrase.frames), phrase.voiced, phrase.voiced * .1
                phrase.looked = len(phrase.frames)
            text, sure = write(pcm, phrase.names)
            with self.news:
                phrase.text, phrase.sure, phrase.seen = once(" ".join(text.split()), voiced), sure, seen
                if phrase.ended:
                    if seen == phrase.voiced:
                        self.finish(phrase)
                elif seen == phrase.voiced and phrase.quiet >= LOOK and bare(phrase.text) in AT_ONCE:
                    self.finish(phrase)         # "stop": now
                    self.notify("quiet")
                elif meant(phrase.text, sure) and not self.faint(phrase):
                    self.notify("partial", text=phrase.text)
                self.busy = False
                self.news.notify_all()

    def finish(self, phrase):
        phrase.done = True
        self.todo.remove(phrase)
        if meant(phrase.text, phrase.sure) and self.faint(phrase):
            self.notify("nothing")
            self.notify("faint")
        elif meant(phrase.text, phrase.sure):
            self.usual.append((time.monotonic(), phrase.level))
            self.notify("final", text=phrase.text)
        else:
            self.notify("nothing")

    def drop(self, phrase):
        phrase.done = True
        self.todo.remove(phrase)
        self.notify("nothing")

    def rest(self, timeout=3.0):
        """Wait until there is nothing to read."""
        end = time.monotonic() + timeout
        with self.news:
            while (self.busy or self.job()) and time.monotonic() < end:
                self.news.wait(.05)

    def close(self):
        """The microphone is off: what was being said is forgotten."""
        with self.news:
            self.over = True
            if self.now and not self.now.ended and self.now in self.todo:
                self.todo.remove(self.now)
            self.news.notify_all()


# ---- whisper

class Whisper:
    """whisper.cpp, called directly: the server that comes with it cannot limit how long an answer gets.

    The fields of its settings are found by their place, so an unknown build is refused instead of guessed at."""
    SIZES = (512, 768, 1024)        # how much sound the model looks at, in steps of 20 ms
    KNOWN = ((8, "i", 16384), (32, "f", .01), (36, "f", .01), (128, "f", .2), (132, "f", 2.4), (136, "f", -1.0), (140, "f", .6))

    class Setup(c.Structure):
        _fields_ = [("raw", c.c_uint64 * 6)]

    class Full(c.Structure):
        _fields_ = [("raw", c.c_uint64 * 38)]

    def __init__(self, small=False):
        from ffdesk import silero
        fast = ROOT / "whisper-vulkan", ROOT / "models/ggml-large-v3-turbo-q5_0.bin"
        plain = ROOT / "whisper/Release", ROOT / "models/ggml-base.bin"
        self.fast = not small and all(path.exists() for path in fast)
        silero.FOLDER, model = fast if self.fast else plain
        if not (silero.FOLDER / "whisper.dll").exists() or not model.exists():
            raise OSError("The speech model is missing. Somebody has to run the set-up.")
        self.words = ""                         # the file with the user's own words
        lib = self.lib = silero.runtime()       # one copy of the library also finds the pauses
        lib.whisper_context_default_params_by_ref.restype = c.POINTER(self.Setup)
        lib.whisper_full_default_params_by_ref.argtypes, lib.whisper_full_default_params_by_ref.restype = [c.c_int], c.POINTER(self.Full)
        lib.whisper_init_from_file_with_params.argtypes, lib.whisper_init_from_file_with_params.restype = [c.c_char_p, self.Setup], c.c_void_p
        lib.whisper_full.argtypes, lib.whisper_full.restype = [c.c_void_p, self.Full, c.POINTER(c.c_float), c.c_int], c.c_int
        lib.whisper_full_n_segments.argtypes = [c.c_void_p]
        lib.whisper_full_get_segment_text.argtypes, lib.whisper_full_get_segment_text.restype = [c.c_void_p, c.c_int], c.c_char_p
        lib.whisper_full_n_tokens.argtypes = [c.c_void_p, c.c_int]
        lib.whisper_full_get_token_p.argtypes, lib.whisper_full_get_token_p.restype = [c.c_void_p, c.c_int, c.c_int], c.c_float
        self.normal = lib.whisper_full_default_params_by_ref(0)[0]
        raw = bytes(self.normal)
        if any(abs(struct.unpack_from("<" + kind, raw, at)[0] - value) > 1e-3 for at, kind, value in self.KNOWN):
            raise OSError("This whisper.dll is not the one Freefall knows")
        self.context = lib.whisper_init_from_file_with_params(str(model).encode(), lib.whisper_context_default_params_by_ref()[0])
        if not self.context:
            raise OSError("The speech model could not be loaded")
        for size in self.SIZES[:3 if self.fast else 1]:     # the graphics card prepares itself for each size once
            self.read(bytes(size * 640 - 32000))

    def read(self, pcm, names=()):
        """(words, how sure it is from 0 to 1) for one phrase."""
        sound = array.array("h", pcm[:len(pcm) // 2 * 2])
        need = len(sound) // 320 + 30
        size = next((s for s in self.SIZES if s >= need), 0)        # 0: all of its 30 seconds
        setup = self.Full.from_buffer_copy(self.normal)
        raw = (c.c_char * c.sizeof(setup)).from_buffer(setup)
        told = c.create_string_buffer(hints(names, own_words(self.words)))

        def put(at, kind, *values):
            struct.pack_into("<" + kind, raw, at, *values)
        put(4, "i", 6)                                      # threads
        put(20, "????", False, True, True, True)            # no translation, no memory of earlier phrases, no times, one pass
        put(24, "????", False, False, False, False)         # print nothing
        put(48, "i", int(6 + len(sound) / 16000 * 6))       # the most words that fit into this sound
        put(56, "i", size)
        put(72, "Q", c.addressof(told))
        put(114, "?", True)                                 # no [music]
        put(128, "f", 0.0)                                  # no second try
        put(140, "f", .45)
        put(144, "i", 1)
        floats = (c.c_float * len(sound))(*[v / 32768 for v in sound])
        if self.lib.whisper_full(self.context, setup, floats, len(sound)):
            raise OSError("The speech model stopped working")
        parts = range(self.lib.whisper_full_n_segments(self.context))
        text = "".join((self.lib.whisper_full_get_segment_text(self.context, n) or b"").decode("utf-8", "replace") for n in parts)
        chances = [self.lib.whisper_full_get_token_p(self.context, n, k) for n in parts for k in range(self.lib.whisper_full_n_tokens(self.context, n))]
        return text.strip(), sum(chances) / len(chances) if chances else 0.0


def main():
    own = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    options = dict(zip(sys.argv[2:], sys.argv[3:]))
    talking = threading.Lock()
    out = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False)

    def emit(event, **fields):
        with talking:
            print(json.dumps(dict(event=event, **fields)), file=out, flush=True)
    try:
        whisper = Whisper("--small" in sys.argv)
        whisper.words = options.get("--words", "")
        from ffdesk.silero import Silero
        ear = Ear(Silero(), emit, (lambda: on_screen(own)) if own else lambda: (), frames_of(options.get("--pause", "")))
    except (OSError, AttributeError) as problem:
        emit("error", why="local", text=str(problem)[:200])
        return
    failed = []

    def work():
        try:
            ear.work(whisper.read)
        except Exception as problem:        # whatever it is: listening on without understanding a word is worse
            failed.append(1)
            emit("error", why="local", text=str(problem)[:200] if isinstance(problem, OSError) else f"The ear stopped working ({type(problem).__name__}).")
    writer = threading.Thread(target=work, daemon=True)
    writer.start()
    emit("ready", fast=whisper.fast)
    while len(frame := sys.stdin.buffer.read(FRAME)) == FRAME and not failed:
        ear.feed(frame)
    ear.close()
    writer.join(2)


if __name__ == "__main__":
    main()
