"""The log of what Freefall does, in plain lines, so that mistakes can be found afterwards: what the user said, which window was in front, what the model
answered and how long it thought, what came of every line, and how it ended.

There is one file for each day, in logs/activity. It stays on this PC. Every line goes through `safe` first: a password or a code is never in it, also when
somebody has said one by mistake. Sound, pictures, the text of pages and what is dictated are not in it either. The user can switch it off in the settings,
and delete all of it there.
"""

import re
import threading
import time
from difflib import SequenceMatcher

from ffdrive import spoken, tongues
from ffdrive.cloud import withheld
from ffdrive.cloud_drive import masked

from .common import ROOT

FOLDER = ROOT / "logs" / "activity"
RUNS = ROOT / "logs" / "runs"  # what the task process notes for itself: places, times and kinds, no words
DAYS = 45  # so many files are kept
MOST = 1600  # characters of one line
QUIET = 10.0  # seconds between two notes that something was heard and not understood


HIDDEN = "[kept private]"
# What speaks of a secret, also in the letters of another language. Here it is better to hide too much than too little.
SECRET = re.compile(
    r"pass ?(?:word|code|phrase)|\bpwd\b|\bpin\b|\botp\b|one[- ]time|\bcodes?\b|\bcv[vc]\b|card number|security|\btoken\b|\bkey\b(?=\W+(?:is|:))",
    re.I,
)
FIELD = re.compile(
    r"(\W*(?:type|add|pick|keep)\b(?=[^:]*(?:pass|pin\b|otp|code|cvv|card|secur|secret|token))[^:]*:\s*)\S.*", re.I
)
FIGURES = re.compile(r"(?<![#\w])[^\s\"“”'/:,;()#]*\d[^\s\"“”'/:,;()]*")


# What the AI types: all of it is hidden after a question for a secret, and what looks like a password always
TYPES = re.compile(r"(?m)^(\W*(?:type|add|pick|here)\b[^:\n]*:).*$", re.I)
TYPED = re.compile(r'(\btype ")[^"]*("? where)')
LOOKS = re.compile(
    r"(?<![\w@.#/])(?=[^\s\"“”]*[^\W_][@#$%^&*!][^\W_])(?![\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w@]))(?!https?:)[^\s\"“”,;:/()]{5,}"
)
HUSH = 180.0  # seconds after such a question


def cover(line):
    """One line without what is secret in it."""
    line = LOOKS.sub(HIDDEN, line) if re.match(r"\W*(?:type|add|pick|here)\b", line, re.I) else line
    line = FIELD.sub(lambda m: m[1] + HIDDEN, line)
    if withheld(tongues.secret(line)):
        return HIDDEN
    if SECRET.search(line):
        if tongues.OTHER.search(line):
            return HIDDEN  # who says what about it in another language cannot be told for sure
        line = FIGURES.sub("••••", line)
    return masked(line)


def safe(text, most=MOST):
    """The text as one line, without what nobody may find in a file."""
    out = []
    for line in str(text or "")[: 4 * MOST].splitlines():
        line = " ".join(line.split())[:MOST]
        if line:
            out.append(cover(line))
    line = " / ".join(out)
    return line if len(line) <= most else line[:most] + " …"


def front(question):
    """The window that a question of the task process is about, from its text: the app, and the beginning of its title."""
    found = re.search(r"(?m)^In front: (.{0,140})", str(question or ""))
    return safe(found[1], 140).rstrip(" .,") if found else "nothing that it may see"


class Journal:
    def __init__(self, desk, folder=FOLDER, live=False):
        self.d, self.folder, self.live = desk, folder, live
        self.lock = threading.Lock()
        self.story = []  # what was noted of the running task already
        self.last = "", 0.0  # the phrase that was noted last, and when
        self.quiet = self.hush = 0.0  # the second: until when nothing that is typed is noted
        self.day = ""

    @property
    def on(self):
        """Only the real app writes, not a test. In private mode nothing is noted."""
        s = self.d.s
        return self.live and s.get("activity_log", True) is not False and not s.get("private")

    def begin(self):
        """Freefall has started."""
        from ffdrive import memory

        s, gone = self.d.s, memory.tidy()
        self.live = True
        listener = self.d.listener
        ear = (
            "Sarvam, any language"
            if listener.any_language()
            else tongues.LANGUAGES[tongues.code(s.get("speech"))][0]
            + {"": "", "sarvam": ", Sarvam", "freefall": ", Freefall plan"}.get(listener.far(), ", server")
        )
        provider = s.get("cloud_provider") or "local"
        self.write(
            "START",
            "",
            f"Freefall · {provider} · {(s.get('cloud_models') or {}).get(provider, '')} · ear: {ear} · agent: {s.get('agent', 'codex')}",
        )
        if gone:
            self.write("NOTED", "", "a note about the language of messages is out of the memory: that is a setting now")

    def write(self, kind, text="", about=""):
        """`about`: what Freefall itself puts before the text, such as times and numbers."""
        if not self.on:
            return
        if time.monotonic() < self.hush and kind in ("MODEL", "DID"):
            text = TYPED.sub(rf"\1{HIDDEN}\2", TYPES.sub(rf"\1 {HIDDEN}", str(text or "")))
        now = time.time()
        day, clock = (
            time.strftime("%Y-%m-%d", time.localtime(now)),
            time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now * 10) % 10}",
        )
        try:
            with self.lock:
                self.folder.mkdir(parents=True, exist_ok=True)
                if day != self.day:
                    self.day = day
                    (self.folder / f"{day}.log").touch()
                    for old in sorted(self.folder.glob("*.log"))[:-DAYS]:
                        old.unlink(missing_ok=True)
                with open(self.folder / f"{day}.log", "a", encoding="utf-8") as file:
                    file.write(f"{clock}  {kind:<7} {about}{safe(text)}\n")
        except (OSError, ValueError):
            pass  # no log is worth that something else stops

    # ---- what happens
    def heard(self, text, spoken=True, by=""):
        """`by`: the part of Freefall that took it. Of what is dictated only the number of words is noted."""
        took = getattr(getattr(self.d, "listener", None), "took", 0) if spoken else 0
        late = f"({took} ms) " if isinstance(took, int) and took else ""  # from the last sound to the words
        kind, now = "HEARD" if spoken else "TYPED", time.monotonic()
        if by == "Dictation":
            return self.write(kind, "", f"({len(text.split())} words, for the text that is being written)")
        if text == self.last[0] and now - self.last[1] < 1:
            return  # one part of Freefall has passed it on to the next
        self.last = text, now
        music = (
            spoken and getattr(getattr(getattr(self.d, "listener", None), "mic", None), "cleaning", False) is True
        )  # what is heard then may come from the loudspeaker
        self.write(kind, text, (f"({by}) " if by else "") + ("(with sound) " if music else "") + late)

    def noise(self, what):
        if time.monotonic() - self.quiet > QUIET:
            self.quiet = time.monotonic()
            self.write("NOISE", what)

    def event(self, e):
        """Something from the task process."""
        ev = e.get("ev")
        if ev == "start":
            self.story = []
        elif ev == "progress":
            story = [str(line) for line in e.get("story") or ()]
            # The story may have lost older lines, and its last one may say it in another way by now. Only what is new is noted
            for what, _, _, a, b in SequenceMatcher(None, self.story, story, False).get_opcodes():
                for line in story[a:b] if what in ("insert", "replace") else ():
                    self.write("DID", line[:500])
            self.story = story or self.story
        elif ev == "result":
            if e.get("status") == "asked" and spoken.wants(str(e.get("summary") or "")):
                self.hush = time.monotonic() + HUSH
            self.write(
                "END",
                e.get("summary"),
                f"{e.get('status', '?')} after {(e.get('total_ms') or 0) / 1000:.1f} s, {e.get('calls') or 0} question{'s' * ((e.get('calls') or 0) != 1)}: ",
            )
        elif ev == "failure":
            self.write("ERROR", f"{e.get('failure')} in {e.get('path')}")
        elif ev == "confirm":
            self.write("ASKS", f"{e.get('summary') or ''} {e.get('reason') or ''}")
        elif ev == "noted":
            self.write("NOTED", "something about the user")
        elif ev in ("log", "stderr"):
            self.write("LOG", str(e.get("msg") or "")[:300])

    def answered(self, e, result, error, took):
        """One question to the model, and what came back."""
        use, how = e.get("use") or "act", e.get("effort") or "none"
        self.write(
            "LOOKS",
            "",
            f"{use} · {front(e.get('text')) + ' · ' if use == 'see' else ''}{'with' if e.get('image') else 'without'} a picture · may think: {how}",
        )
        if error:
            return self.write(
                "ERROR",
                str(error)[:200],
                f"the model after {took:.1f} s: {type(error).__name__} {getattr(error, 'code', '')} ",
            )
        text, used = result
        told = ", ".join(
            f"{name} {used[key]}"
            for key, name in (
                ("input", "in"),
                ("cached", "of it read again"),
                ("stored", "stored"),
                ("reasoning", "thought"),
                ("output", "out"),
            )
            if used.get(key)
        )
        self.write("MODEL", text if use not in ("read", "page") else f"{str(text)[:240]} …", f"{took:.1f} s ({told}): ")

    def step(self, step):
        """A step that needs no model, such as scrolling or opening an app."""
        self.write("STEP", f"{step.label}{f'. {step.note}' if step.note else ''}", f"{step.state}, {step.took:.1f} s: ")

    def clear(self):
        """All of it is deleted, also what the task process has noted."""
        with self.lock:
            gone = [*self.folder.glob("*.log"), *RUNS.glob("*.jsonl")]
            for file in gone:
                try:
                    file.unlink()
                except OSError:
                    pass
        return len(gone)
