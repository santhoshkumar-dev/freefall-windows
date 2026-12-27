"""The ear on this PC: finds each phrase and writes it down with Indic-Transcribe-Flex (indic_ear.py), English and 26 languages of India alike. No sound leaves the computer,
unless the speech model is to run on a server: far_ear.py says what goes there then, and what never does.

The parent owns the microphone and every desktop action. A phrase is read at the first short pause, so its
words are usually ready when it is over, and "stop" is passed on at once. Nothing heard is kept or logged.
"""

from __future__ import annotations

import array
import json
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ffdrive.mind import FOLLOW, HOLD, QUIET, STOP, after_opening, bare, obvious, quick, tidy
from ffdrive import called, indic_ear, tongues
from ffdrive.likeness import own_words

FRAME = 3200  # 100 ms of 16 kHz mono PCM
LOOK = 2  # frames of quiet after which the words are read, in case that was all
SURE = 3  # frames that end a phrase which is a complete, known command
ENOUGH = 4  # frames that end a sentence whose finished words are there, and which can end there
PAUSE = 5  # frames that end any other phrase
WAIT = 12  # frames that end a sentence which is clearly not finished: "open Notepad and"
LEAD = 5  # frames kept from before the voice was noticed
SHORTEST = 2  # voiced frames. Anything less is a click or a cough
LONG = 200  # 20 s, after which a phrase ends where somebody breathes, and goes on as the next one
LONGEST = 400  # 40 s, after which it ends anywhere
PEEK = 5  # frames between two looks at the words while somebody talks on, or
EASE = 30  # so many for each second that the last look took: the end of the phrase must not wait for one
HURRY = 3, 12  # the same two numbers while somebody says what to open: that is opened before they have finished
LATE = 25.0  # seconds after which a phrase is too old to act on
FAR = 0.2  # a phrase this much quieter than the user is a radio, or somebody across the room
FADES = 20.0  # seconds of silence after which it counts all the same: maybe the loud one was the helper
BEAT = 4.0  # seconds between two signs of life while the model loads
ONCE_MORE = 0.3  # seconds after which a page is asked for its names again: the first time it has none ready
ASKED = 4  # so many times for each phrase
KNOWN = 3  # voiced frames after which it can be told how loud a voice is
AHEAD = 2  # so many times in one phrase the finished words are asked for before it is over. Each time somebody goes on after that, the whole phrase is sent, and paid for, again
SOON = 80  # frames, 8 s: a longer phrase is asked for only when it is over
QUIETER = 0.25  # a phrase this much quieter than those of the user is not sent to a server
AT_ONCE = STOP | HOLD | QUIET


# ---- sound and text


def loudness(frame):
    """How loud a frame is (root mean square)."""
    sound = array.array("h", frame)
    return (sum(v * v for v in sound) / max(1, len(sound))) ** 0.5


# In Tamil the verb stands at the end. A word that only leads to it says that more comes, however long somebody thinks: “Asha-க்கு”, “desktop-இல்”, “அதுக்கு வந்து”, “happy birthday அப்படின்னு”.
_HANGS = re.compile(
    r"\S\s*(?:க்கு|ட்டு|ந்து|த்து|ச்சு|ஞ்சு|ன்னு|னு|ஐ|ஐயும்|இல்|இலிருந்து|லேருந்து|ோட|உடைய|ஓட|ஆக|கூட|ஒரு|இந்த|அந்த|எந்த|என்னோட|போய்|பண்ணி|மாதிரி|பத்தி|உள்ள|வந்தா|னா|ண்டு)[\s.,!?]*$"
)
_ENDS = re.compile(r"(?:காட்டு|கூட்டு|ஓட்டு|மாட்டு|நிறுத்து|மாத்து|ஏத்து|சேர்த்து விடு|ஒத்து|கேட்டு சொல்லு)[\s.,!?]*$")


def unfinished(text):
    """The sentence cannot end here, so a pause is only a pause."""
    text = text.strip()
    if tongues.GOES_ON.search(text) or _HANGS.search(text) and not _ENDS.search(text):
        return True
    if text[-1:] in ".!?" and not text.endswith("..."):
        return False
    return text.endswith((",", "...", "…", "-", ":")) or bool(
        re.search(
            r"\b(?:and|then|also|the|a|an|to|of|with|for|or|but|about|from|my|your|into|because|that|is|are|called|named|saying)$"
            r"|\b(?:and|then) (?:play|open|type|write|say|send|search|click|press|put|add)$",
            text,
            re.I,
        )
    )


_MAY_GO_ON = re.compile(r"\b(?:clos|shut|quit|exit|start|launch|open(?!.*\btab\b))", re.I)


def brisk(text):
    """A whole command that means the same on every screen. What closes or opens something is none: “close this” may go on with “tab”, and “open Notepad” with what to do there."""
    return bool(quick(text) or not _MAY_GO_ON.search(text) and obvious(text))


TYPES = re.compile(r"\W*(?:(?:please|and|then|now)\W+)*(?:type|(?:start|begin) (?:the )?dictat\w+)\b", re.I)
WRITES = 600.0  # seconds after the last phrase in which dictation is taken to be still on


def hurries(phrase):
    """They begin with "open …": what that is should be known as soon as possible. And what is to be typed appears while they say it."""
    if tongues.OTHER.search(phrase.text):
        return True  # what they want comes last there: “Notepad open பண்ணி …”
    if TYPES.match(phrase.text) or TYPES.match(after_opening(phrase.text)):
        return True
    return len(phrase.frames) < 40 and bool(
        re.match(r"(?:opens?|launch|start|go to|switch to|bring up)\b(?!.*\b(?:and|then)\b)", tidy(phrase.text), re.I)
    )


def meant(text, sure):
    """False for what is written when it was only a noise. A number is a code, or something on the screen."""
    if not re.search(r"[^\W\d_]", text):
        digits = len(re.findall(r"\d", text))
        return sure >= 0.35 if digits > 3 else sure >= 0.5 and digits > 0
    return sure >= 0.35


def frames_of(seconds):
    """How long a pause ends a phrase, as the user set it: half a second to four. 0 or nothing: as it is."""
    try:
        return min(40, max(5, round(float(seconds) * 10))) if float(seconds) > 0 else PAUSE
    except ValueError:
        return PAUSE


ROWS = {50007, 50024, 50029}  # a line of a list, of a tree, of a table
FRAME_OF_WINDOW = {
    "minimize",
    "maximize",
    "restore",
    "close",
    "back",
    "refresh",
    "app bar",
    "tab bar",
    "new tab",
    "close tab",
    "search tabs",
    "play",
    "pause",
}


def names_of(entries, limit=400):
    """Names a person might say, from the controls of a window: chats, links, songs, tabs and buttons."""
    found = []
    for entry in entries:
        title = entry["title"].strip()
        song = re.fullmatch(r"play (.+) by (.+)", title, re.I)
        for part in song.groups() if song else [re.sub(r"^play (?!all\b)", "", title, flags=re.I)]:
            name = re.split(r"[,|(\[]|\s\d|\s[-–·•]\s|:\s", re.sub(r"^\d+\w*\s+", "", part))[0].strip()
            if entry["kind"] in ROWS:  # "Meena Iyer can you call me back": the name comes first
                name = " ".join(name.split()[:9])[:60]
            if (
                2 < len(name) <= 60
                and len(name.split()) <= 9
                and not re.search(r"\d{2}|[/\\@=<>{}]", name)
                and re.search(r"[^\W\d_]{2}", name)
                and name not in found
                and name.lower() not in FRAME_OF_WINDOW
                and not re.fullmatch(r"(?i)pin|otp|code|password", name.split()[0])
            ):
                found.append(name)
    return found[:limit]


def names_on(rows, area):
    """The names in a window. What can be played comes first, under the name that the page has for it alone."""
    from ffdrive import names, onpage

    songs = (
        [dict(title=one["title"], kind=names.TEXT) for one in onpage.items(rows, area)]
        if any(e.get("value") for e in rows)
        else []
    )
    return names_of([*songs, *(e for e in rows if e["kind"] in names.PRESSABLE | {names.TEXT})])


def on_screen(own):
    """The names in the window in front, for their spelling. They stay on this PC."""
    from ffdrive import launcher as L, names, uia, window_actions as WA, winutil as wu

    try:
        win = next(iter(WA.app_windows(own)), None)
        if not names.usable(win, own) or wu.user32.IsHungAppWindow(win.hwnd):
            return []
        return names_on(uia.on_screen(win, states=win.exe in L.BROWSER_EXES), win.rect)
    except (OSError, ValueError):
        return []


# ---- phrases


class Phrase:
    def __init__(self, frames):
        self.frames, self.voiced, self.quiet = frames, 1, 0
        self.ended, self.done, self.began = 0.0, False, time.monotonic()
        self.seen, self.looked = (
            0,
            len(frames),
        )  # voiced frames covered by `text` once somebody paused, frames at the last look
        self.text, self.sure, self.names, self.latin = "", 0.0, (), ""
        self.levels = []
        self.sent = self.apart = False  # to the server; and that it stays here, because it is too quiet
        self.settled = self.told = (
            0  # frames in it when the server was told that this may be all, 0 when they go on; how often it was told that
        )
        self.whole = False  # `text` is what the server makes of all of it, not the words on the way
        self.spoke = self.began  # when the voice was there last

    @property
    def hangs(self):
        """The sentence cannot end here. The finished words have a full stop in any case, so that says nothing."""
        return unfinished(self.text.rstrip(" .") if self.whole else self.text)

    @property
    def level(self):
        """The loudness of the voice in it, whatever pauses it has."""
        return sorted(self.levels)[int(len(self.levels) * 0.7)] if self.levels else 0.0


class Ear:
    """`feed` takes the sound in one thread, `work` writes the words down in another."""

    def __init__(self, detector, notify, names=lambda: (), pause=PAUSE, far=None):
        self.detector, self.notify, self.names, self.pause = detector, notify, names, pause
        self.far, self.rank = (
            far,
            0,
        )  # far_ear.py: it gets the sound at once, and learns whether a phrase is over (0), pauses (1) or goes on (2)
        self.owned = lambda: (
            False
        )  # whether the last phrase was meant for Freefall: then it was the user, and that is how loud they are
        self.user, self.last = deque(maxlen=9), 0.0
        self.lead, self.todo = deque(maxlen=LEAD), deque()
        self.now, self.busy, self.over, self.took = None, False, False, 0.0
        self.writes = 0.0  # until when every word is written down, as far as can be told from here
        self.usual = deque(maxlen=7)  # how loud the user has been: (when, level)
        self.latin = lambda: ""  # the last phrase in English letters, when a secret was asked for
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
                if voice:
                    now.spoke = time.monotonic()
                if self.far and now.sent:
                    if voice and now.settled:  # they go on: all of it once more, as one sentence
                        now.settled, now.whole = 0, False
                        self.far.begin(now.frames)
                    elif not now.settled:
                        self.far.more(frame)
                now.quiet = 0 if voice else now.quiet + 1
                self.settle(now)
                known = now.seen == now.voiced
                if (
                    now.quiet >= self.rests(now)
                    or len(now.frames) >= LONG
                    and now.quiet >= LOOK
                    or len(now.frames) >= LONGEST
                ):
                    self.now, now.ended = None, time.monotonic()
                    self.detector.reset()
                    self.notify("quiet")
                    if now.voiced < SHORTEST:
                        self.drop(now)
                    elif known and (
                        now.whole
                        or not getattr(self.far, "settles", False)
                        or quick(now.text)
                        or bare(now.text) in AT_ONCE
                    ):
                        self.finish(now)
            if voice:
                now.levels.append(loudness(frame))
            if (
                self.far and not now.sent and now.voiced >= KNOWN
            ):  # all of it until now goes there at once: nothing gets lost by waiting for this
                now.sent, now.apart = True, self.apart(now)
                if not now.apart:
                    self.far.begin(now.frames)
            self.news.notify_all()

    def settle(self, phrase):
        """Somebody pauses, and that may have been all: the server is told so at once, as it takes a moment for the finished words. Those on the way lag behind, and lack the end."""
        if (
            not getattr(self.far, "settles", False)
            or not phrase.sent
            or phrase.apart
            or phrase.settled
            or not phrase.quiet
            or phrase.told >= AHEAD
            or len(phrase.frames) > SOON
            or self.pause != PAUSE
            or time.monotonic() < self.writes
        ):
            return
        so_far = self.far.so_far()
        if bare(so_far) in AT_ONCE or phrase.quiet < LOOK and not brisk(so_far):
            return  # “stop” is read right now, and waits for nothing
        if self.far.settle():
            phrase.settled, phrase.told = len(phrase.frames), phrase.told + 1
            if phrase.quiet >= LOOK and meant(so_far, indic_ear.SURE) and not self.faint(phrase):
                self.notify("partial", text=so_far, paused=True)  # enough to open an app that was named

    def rests(self, phrase):
        """After how many quiet frames this phrase is over."""
        if phrase.seen != phrase.voiced or phrase.settled and not phrase.whole:
            return self.pause  # its last words are not there yet
        if brisk(phrase.text):
            return LOOK if phrase.whole else SURE
        if phrase.hangs:
            return self.pause + WAIT - PAUSE
        return ENOUGH if phrase.whole else self.pause

    def apart(self, phrase):
        """Much quieter than the user usually is: a television, or somebody across the room. Nobody pays for that. Its name still gets through, from any distance."""
        if self.owned() and self.last:
            self.user.append(self.last)
        return len(self.user) >= 3 and phrase.level < QUIETER * sorted(self.user)[len(self.user) // 2]

    def faint(self, phrase):
        """Much quieter than the user was a moment ago. Their name for Freefall and "stop" count from any distance."""
        now = time.monotonic()
        known = sorted(level for at, level in self.usual if now - at < 180)
        fades = 1 - (now - self.usual[-1][0]) / FADES if known else 0
        return (
            fades > 0
            and phrase.level < FAR * fades * known[len(known) // 2]
            and bare(phrase.text) not in AT_ONCE
            and not called.there(phrase.text)
        )

    def learn(self, phrase):
        for n in range(ASKED):
            time.sleep(ONCE_MORE * n)
            if phrase.done:
                return
            if len(names := self.names()) > len(phrase.names):
                phrase.names = names

    def job(self):
        """The next phrase to read: a finished one first, then the one that is being said."""
        for phrase in self.todo:
            if phrase.ended:
                return phrase
            peek, ease = HURRY if time.monotonic() < self.writes or hurries(phrase) else (PEEK, EASE)
            if (
                phrase.voiced > phrase.seen
                and phrase.voiced >= SHORTEST
                and (
                    phrase.quiet >= LOOK
                    or phrase.settled
                    or len(phrase.frames) - phrase.looked >= max(peek, self.took * ease)
                )
            ):
                return phrase
        return None

    def pressing(self):
        """Something waits that counts more than a glance at half a sentence."""
        return any(phrase.ended or phrase.voiced > phrase.seen and phrase.quiet >= LOOK for phrase in list(self.todo))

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
                pcm = b"".join(phrase.frames[: phrase.settled or None])  # what the server has got of it
                seen, paused = phrase.voiced, phrase.quiet >= LOOK or bool(phrase.settled or phrase.ended)
                asked = phrase.settled and phrase.told
                names = phrase.names if paused else ()  # half a sentence is only shown
                if self.far:
                    self.far.apart = phrase.apart
                phrase.looked, self.rank = len(phrase.frames), 0 if phrase.ended else 1 if paused else 2
            since = time.monotonic()
            text, sure = write(pcm, names)
            self.took = time.monotonic() - since
            with self.news:
                phrase.text, phrase.sure, phrase.seen, phrase.latin = (
                    " ".join(text.split()),
                    sure,
                    seen if paused else phrase.seen,
                    self.latin(),
                )
                phrase.whole = bool(asked and phrase.settled and phrase.told == asked)
                if phrase.ended:
                    if phrase.seen == phrase.voiced:
                        self.finish(phrase)
                elif (
                    seen == phrase.voiced
                    and phrase.quiet >= LOOK
                    and (bare(phrase.text) in AT_ONCE or phrase.whole and phrase.quiet >= self.rests(phrase))
                ):
                    self.finish(phrase)  # "stop": now
                    self.notify("quiet")
                elif meant(phrase.text, sure) and not self.faint(phrase):
                    self.notify("partial", text=phrase.text, paused=paused)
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
            self.last = phrase.level
            if (
                re.search(r"\b(?:stop|end|finish|quit) (?:the )?dictat", tongues.plain(phrase.text), re.I)
                or bare(phrase.text) in STOP
            ):
                self.writes = 0.0
            elif (
                time.monotonic() < self.writes
                or FOLLOW.match(tongues.plain(after_opening(phrase.text) or phrase.text))
                or re.search(r"\b(?:start|begin) (?:the )?dictat", tongues.plain(phrase.text), re.I)
            ):
                self.writes = time.monotonic() + WRITES
            self.notify(
                "final",
                text=phrase.text,
                ms=round((time.monotonic() - phrase.spoke) * 1000),
                **(dict(letters=phrase.latin) if phrase.latin else {}),
            )
        elif why := self.far and self.far.excuse:
            self.notify("nothing", told=True)
            if why.strip():
                self.notify("notice", text=why)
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
                self.news.wait(0.05)

    def close(self):
        """The microphone is off: what was being said is forgotten."""
        with self.news:
            self.over = True
            if self.now and not self.now.ended and self.now in self.todo:
                self.todo.remove(self.now)
            self.news.notify_all()


def flag(name):
    """A sign that the window gives without a word: while it is up, somebody is asked for a password or a code."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenEventW.restype, kernel.OpenEventW.argtypes = (
        wintypes.HANDLE,
        [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR],
    )
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = kernel.OpenEventW(0x00100000, False, name) if name else None
    return (lambda: kernel.WaitForSingleObject(handle, 0) == 0) if handle else lambda: False


def distant(options, spoken, emit):
    """The ear on a server, when the window names one and this PC has a key for it. Else None: this PC listens by itself."""
    if not (server := options.get("--server", "")):
        return None
    from ffdrive import far_ear
    from ffdrive import office, sarvam_ear
    from ffdrive.cloud import CloudError, credential
    from ffdrive.memory import FOLDER

    paid, plan = server == sarvam_ear.NAME, server == office.NAME
    try:
        key = (
            office.key()
            if plan
            else credential(sarvam_ear.NAME, sarvam_ear.BASE)
            if paid
            else credential("ear", server)
        )
    except CloudError:
        key = None
    if not key or key == "none":
        if indic_ear.there():
            return None
        raise OSError(
            "This PC is not connected to your account. Somebody can do that in the settings, on the page Plan."
            if plan
            else "This PC has no key for Sarvam."
            if paid
            else "This PC has no key for the speech server."
        )
    kept = FOLDER / "ear.json"  # the shorter way to it, found the last time
    try:
        known = json.loads(kept.read_text("utf-8")).get(server, "")
    except (OSError, ValueError, AttributeError):
        known = ""

    def keep(address):
        try:
            FOLDER.mkdir(parents=True, exist_ok=True)
            kept.write_text(json.dumps({server: address}), "utf-8")
        except OSError:
            pass

    if paid or plan:
        said = (
            "auto" if "--auto" in sys.argv else spoken,
            # Only the user's own words are hints. Never a name of Freefall: the service then hears it in every short command that is not clear. With music
            # under it “pause it” became “Freefall.”, and “pause” became “Nova.” (2026-12-27). It knows both names without that: 28 of 28 calls.
            lambda: [*reversed(own_words(options.get("--words", "")))],
        )
        line = (
            sarvam_ear.Gateway(key, *said, office.gate().replace("http", "ws", 1) + "/speech?")
            if plan
            else sarvam_ear.Line(key, *said)
        )
    else:
        line = far_ear.Line(server, key, known, keep)
    return far_ear.Far(
        line, far_ear.Near(spoken), spoken, flag(options.get("--here", "")), lambda text: emit("notice", text=text)
    )


def main():
    own = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    options = dict(zip(sys.argv[2:], sys.argv[3:]))
    talking = threading.Lock()
    out = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False)

    def emit(event, **fields):
        with talking:
            print(json.dumps(dict(event=event, **fields)), file=out, flush=True)

    loaded = threading.Event()

    def beat():
        while not loaded.wait(BEAT):
            emit("loading")

    beating = threading.Thread(target=beat, daemon=True)
    beating.start()
    try:
        spoken, slow = (
            tongues.code(options.get("--language", "en")),
            "--processor" in sys.argv,
        )  # each language works together with English
        called.use(
            options.get("--called", "")
        )  # first: the recogniser of Windows is told what to listen for when it starts
        far = distant(options, spoken, emit)
        model = far or indic_ear.Indic(slow, spoken)  # one ear for all of them
        model.words = options.get("--words", "")
        model.asked = flag(options.get("--asked", ""))
        from ffdesk.silero import Silero

        brisk("scroll down")  # what that needs is loaded now, and not while somebody speaks
        mine = [called.name] if called.name else []  # it is spelled like that, however it was heard
        ear = Ear(
            Silero(),
            emit,
            (lambda: [*mine, *on_screen(own)]) if own else lambda: (),
            frames_of(options.get("--pause", "")),
            far,
        )
        if far:
            far.rank, far.hurry, ear.owned = lambda: ear.rank, ear.pressing, flag(options.get("--own", ""))
        ear.latin = lambda: getattr(model, "latin", "")
    except (OSError, AttributeError) as problem:
        emit("error", why="local", text=str(problem)[:200])
        return
    finally:
        loaded.set()
        beating.join()
    failed, spent = [], getattr(getattr(far, "line", None), "spent", lambda: 0)

    def read(*phrase):
        found = model.read(*phrase)
        if ear.rank < 2 and (seconds := spent()):
            emit("usage", meters=dict(speech=round(seconds, 2)))
        return found

    def work():
        try:
            ear.work(read)
        except Exception as problem:  # whatever it is: listening on without understanding a word is worse
            failed.append(1)
            emit(
                "error",
                why="local",
                text=str(problem)[:200]
                if isinstance(problem, OSError)
                else f"The ear stopped working ({type(problem).__name__}).",
            )

    writer = threading.Thread(target=work, daemon=True)
    writer.start()
    emit("ready")
    while len(frame := sys.stdin.buffer.read(FRAME)) == FRAME and not failed:
        ear.feed(frame)
    ear.close()
    writer.join(2)
    model.close()


if __name__ == "__main__":
    main()
