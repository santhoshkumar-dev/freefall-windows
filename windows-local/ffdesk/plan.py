"""The plan: what the user asked for, as steps that run one after another and change when they say more.

Words come in through `hear`. Fixed commands become steps at once; everything else goes to the planning
model as text, which answers with a few steps. Input to other apps always goes through the same task
process, checks and emergency stop as a typed request.
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from collections import deque
from http.client import HTTPSConnection
from queue import Empty, Queue

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from ffdrive import called, chessboard, intent, listed, memory, mind, reading, research, styles, tongues
from ffdrive.cloud import PROVIDERS, Client, CloudError, Kept, withheld
from ffdrive.intent import read_only
from ffdrive.mind import AGAIN, GO, HOLD, QUIET, REFUSED, SKIP, STOP, Step, agreed, bare, refused
from ffdrive.openline import OpenLine
from . import codex
from .watch import record


# After a run of phrases that were not for Freefall, only something that sounds like a request is looked at.
class Either:
    """A request in English, or in another language."""

    def __init__(self, *ways):
        self.ways = ways

    def search(self, text):
        return next((found for way in self.ways if (found := way.search(text))), None)


REQUEST = Either(
    tongues.WANTS,
    re.compile(
        r"\b(?:freefall|free fall)\b|^(?:open|close|click|go|search|find|look|play|pause|type|write|note|add|read|research|"
        r"tell|show|switch|scroll|press|start|make|create|send|reply|turn|set|undo|copy|paste|what|who|how|when|where|why|can you|"
        r"could you|please|i want|i need|take|put|move|save|download|summari[sz]e|explain|compare|now|then|also|and|no|actually)\b",
        re.I,
    ),
)
# Words that take something back. Without one of them an answer to a side question leaves the work alone.
BEFORE = re.compile(
    r"\bbefore (?:that|this|you|doing)\b|^(?:oh |ok(?:ay)? |but |and |wait )*first\b(?! of)|\bfirst[.!]?$", re.I
)
CANCEL = re.compile(r"\b(?:stop|cancel|forget|never ?mind|instead|leave|don['’]?t|drop|wrong|enough|rather)\b", re.I)
CHANGE = re.compile(
    r"\b(?:no|not|stop|cancel|forget|never ?mind|instead|leave|don['’]?t|actually|drop|wait|sorry|wrong|enough|rather)\b",
    re.I,
)
OTHER = re.compile(
    r"(?:the (?:one|other|first|second|third|\w+ one)\b|the (?:last|next)$|to (?!do\b|be\b)\w|for (?!sure\b|now\b|example\b|instance\b|real\b|certain\b)\w|i mean(?:t)?\b|(?:someone|somebody) else\b|another\b|other\b|wrong\b|(?:not|its not|thats not) (?:that|this|him|her|them|to|the)\b)"
)
WHAT = re.compile(r"\b(?:what|who|whom|which|read|repeat|again|say)\b")
NAMED = re.compile(
    r"\W*(?:(?:please|now|and|then) )*(?:click|press|tap|select|choose|hit|push)\b", re.I
)  # “click Save”: with one Save on the screen nobody has to think
# “Clear the screen” is about what Freefall has drawn on it, when there is something
WIPE = re.compile(
    r"(?:clear|erase|remove|wipe|hide|delete|take away|clean)(?: up| off)? (?:(?:all|the|your|these|those|my|everything|of) )*(?:screen|drawings?|sketch(?:es)?|annotations?|overlay|what you (?:drew|wrote|have drawn|have written)|everything you (?:drew|wrote)|everything (?:from|on) the screen)(?: (?:from|on) the screen)?$"
)
OUTSIDE = {"note", "add", "type", "press"}  # typing steps with their own small task
INSTANT = {"volume", "media"}
PATIENCE = 4.0  # seconds a step waits for the user to finish talking
REST = 25.0  # seconds to wait for the rest of an unfinished request
SOURCES = ("wiki", "web", "read")
# What the user hears when a question to the model failed. They cannot read a status code, and most of it passes.
TROUBLE = {
    "dns": "There is no internet at the moment.",
    "network": "There is no internet at the moment.",
    "timeout": "The answer took too long.",
    "overloaded": "The model is too busy at the moment.",
    "rate_limit": "The model needs a short break.",
    "empty_answer": "I got no answer to that.",
    "bad_json": "The internet connection answered with something else. Maybe this Wi-Fi wants you to sign in first.",
    "http_error": "The model did not accept that.",
    "tls": "The connection was not safe, so I stopped it.",
}


def trouble(error):
    """A failed question in plain words, and what still works."""
    text = TROUBLE.get(getattr(error, "code", ""), str(error))
    return text + (
        " Say “try again” in a moment. Simple commands, like open or scroll, still work."
        if isinstance(error, CloudError) and error.code in TROUBLE
        else ""
    )


LATE = {
    "none": 2.5,
    "low": 4.0,
    "medium": 9.0,
    "brief": 7.0,
    "high": 18.0,
}  # with the setting "second_request": when a slow answer is asked for once more
HANGS = {
    "none": 6.0,
    "low": 9.0,
    "medium": 16.0,
    "brief": 10.0,
    "high": 28.0,
}  # without it: only when not one word has come by then. That is hardly ever


def quick(s):
    """Whether the model may write programs that run at the speed of the screen (ffdrive/reflex.py)."""
    return bool(s.get("reflexes", True) and reading.able())


class Model:
    """The planning model on lines that stay open: for planning, for reading long texts, and for working in an app."""

    def __init__(self, desk):
        self.d = desk
        self.lines = {use: [] for use in ("plan", "read", "act")}
        self.sent = 0  # requests that are not in the usage yet: also those that failed cost something
        self.unread = 0.0  # until when the model for reading is left alone after a failure
        self.plain = False  # this deployment does not know the computer tool

    def wired(self, use):
        """Whether these questions go over the open line, where the answer comes word by word."""
        return use == "act" and self.settings()[0] in ("foundry", "openai") and self.d.s.get("open_line", True)

    def line(self, use):
        """A connection that waits for no other answer. One that is just being opened will do."""
        kind = OpenLine if self.wired(use) else Kept
        free = next(
            (
                line
                for line in self.lines[use]
                if type(line) is kind and not line.taken and (line.opening or not line.lock.locked())
            ),
            None,
        )
        if not free:
            limit = 12 if use == "plan" else 30  # somebody is waiting for it in silence

            def connect(host):
                return HTTPSConnection(host, timeout=limit)

            self.lines[use].append(free := OpenLine(connect, limit) if kind is OpenLine else Kept(connect))
        return free

    def settings(self):
        s = self.d.s
        provider = s.get("cloud_provider")
        return provider, s.get("cloud_models", {}).get(provider), s.get("cloud_endpoints", {}).get(provider, "")

    def warm(self, use="plan", look=True):
        """Connect while the user is still talking. `look`: nobody else reads the window in front meanwhile. Two at once take half as long again."""
        provider, _, custom = self.settings()
        eyes = use == "plan" and self.d.plan.eyes

        def wake():
            """A browser lists its buttons and names only from the first question on."""
            from ffdrive import names

            try:
                if names.usable(win := front_window(os.getpid()), os.getpid()):
                    names.visible(win)
            except (OSError, ValueError):
                pass

        if use == "plan" and look:
            threading.Thread(target=wake, daemon=True).start()

        def work():
            try:
                from ffdrive.cloud import endpoint

                key, line = "", self.line("act" if eyes else use)
                if provider == "foundry":
                    from ffdrive.foundry import token

                    key = token()
                if key and isinstance(line, OpenLine):
                    line.open(endpoint(provider, custom), {"Authorization": f"Bearer {key}"})
                else:
                    line.open(endpoint(provider, custom))
                if key:
                    from ffdrive.foundry import renew

                    renew()
            except (CloudError, OSError):
                pass  # the request itself will report it

        threading.Thread(target=work, daemon=True).start()

    def read(self, guide, text, effort=""):
        """A long page is read by somebody who sees nothing else. A cheaper model does that as well as the big one: 38 of 38 right for a tenth of the price."""
        reader = str(self.d.s.get("reader") or "")
        if (
            reader
            and self.settings()[0] == "foundry"
            and reader != self.settings()[1]
            and time.monotonic() > self.unread
        ):
            try:
                return self.counted(self.question(guide, text, "read", None, effort, model=reader))
            except CloudError as error:
                if error.code in ("network", "dns"):
                    raise
                self.unread = time.monotonic() + 600  # the usual one does it for a while
        return self.ask(guide, text, "read", **(dict(effort=effort) if effort else {}))

    def ask(self, guide, text, use="plan", jpeg=None, effort="", hands=False, part=None, history=()):
        """One question to the model, asked once more when that can help. Runs in a worker thread. -> (answer, usage)
        `hands`: it sees the screen and acts on it, so it may use its own computer tool as well. `part` is told the answer so far.
        `history`: what was said before in this conversation."""
        try:
            return self.counted(self.question(guide, text, use, jpeg, effort, hands, part, history))
        except CloudError as error:
            if error.http in (400, 404) and error.code != "provider_blocked" and self.tool(hands):
                self.plain = True  # it goes on without that tool, until Freefall is started again
            elif error.http == 401 and self.settings()[0] == "foundry":
                from ffdrive.foundry import forget

                forget()
            elif error.code == "empty_answer":
                effort = "low"  # it thought until its space was used up
            elif error.code in ("overloaded", "rate_limit") or (error.http or 0) >= 500:
                if (error.retry or 1) > 20:
                    raise
                time.sleep(error.retry or 1)
            else:
                raise
        return self.counted(self.question(guide, text, use, jpeg, effort, hands, part, history))

    def counted(self, result):
        sent, self.sent = self.sent, 0
        return result[0], {**result[1], "requests": sent}

    def tool(self, hands):
        """Whether the model gets its own computer tool beside the lines."""
        return (
            hands
            and not self.plain
            and self.settings()[0] in ("foundry", "openai")
            and self.d.s.get("computer_tool", True)
        )

    def question(self, guide, text, use, jpeg, effort, hands=False, part=None, history=(), model=""):
        provider, usual, custom = self.settings()
        model = model or usual
        computer, wired = self.tool(hands), self.wired(use)
        if computer:
            guide += listed.TOOL
        # In long lists of controls a little thought is worth its 0.3 s: 43 of 45 answers right instead of 39.
        effort = effort or {"act": "low"}.get(use, "none")
        answers, first = Queue(), []  # `first`: the line that began to answer. What it says counts

        def once(line):
            def hear(said):
                if not first:
                    first.append(line)
                if part and said and first[0] is line:
                    part(said)

            how = {"computer": True} if computer else {"respond": True} if wired else {}
            line.hear = hear  # whoever writes word by word tells it here
            try:
                answers.put(
                    (
                        line,
                        Client(provider, custom, transport=line).generate(
                            model,
                            guide,
                            text,
                            jpeg=jpeg,
                            effort=effort,
                            **how,
                            **(dict(history=history) if history else {}),
                        ),
                        None,
                    )
                )
            except Exception as error:  # the last one is raised below
                answers.put((line, None, error))
            finally:
                line.taken = False

        # One request for one question: a second one beside a slow first one is billed as well. It goes out when the first one hangs, or earlier with the setting.
        asked, waiting, spare = 0, 0, None
        late = (LATE if self.d.s.get("second_request") else HANGS)[effort] + len(text) / 8000 + bool(jpeg)
        if custom.startswith("http:"):
            late = (
                3600.0  # a model at home takes its time, and a second question beside the first would only slow it down
            )
        while True:
            if not asked or asked < 2 and not first:
                self.sent += 1
                free = self.line(use)
                free.taken = True
                threading.Thread(target=once, args=(free,), daemon=True).start()
                asked, waiting = asked + 1, waiting + 1
            try:
                line, answer, error = answers.get(timeout=late if asked < 2 and not first else None)
            except Empty:
                continue
            waiting -= 1
            if not error and first and first[0] is not line and waiting:
                spare = answer  # the other one is being written already, and the task got ready for it
                continue
            if not error or spare and not waiting:
                return answer or spare
            if not waiting:
                raise error


def front_window(own):
    """The window the user works in, never Freefall's own."""
    from ffdrive import window_actions as WA

    return next(iter(WA.app_windows(own)), None)


def surroundings(own):
    """What is in front and what else is open: app names and known sites, never a title or a page."""
    from ffdrive import window_actions as WA, winutil as wu
    from ffdrive.media import address
    from urllib.parse import urlsplit

    names = {
        "msedge.exe": "Edge",
        "chrome.exe": "Chrome",
        "explorer.exe": "File Explorer",
        "code.exe": "VS Code",
        "olk.exe": "Outlook",
    }

    def name(win):
        if win.exe == "applicationframehost.exe":
            return (
                win.title
                if win.title in ("Calculator", "Settings", "Clock", "Photos", "Mail", "Calendar")
                else "a Windows app"
            )
        if win.exe == "msedge.exe":
            raw = address(win) or ""
            site = urlsplit(raw if "://" in raw else "https://" + raw).hostname if raw else ""
            return f"Edge ({site})" if site and "." in site else "Edge"
        if spoken := WA.EXE_NAMES.get(win.exe):
            return names.get(win.exe) or {
                "chatgpt": "ChatGPT",
                "whatsapp": "WhatsApp",
                "powerpoint": "PowerPoint",
                "vlc": "VLC",
                "obs": "OBS",
            }.get(spoken[0], spoken[0].title())
        return names.get(win.exe) or win.exe.removesuffix(".exe").replace("_", " ").title()

    windows = [w for w in WA.app_windows(own) if not wu.protected_reason(w)][:7]
    seen = list(dict.fromkeys(name(w) for w in windows))
    return (seen[0] if seen else "", seen[1:6])


# Countries that have a time of their own. Windows in English is often left at “United States”, wherever it runs, and then the clock knows better where somebody lives
ZONES = {
    "India": "IN",
    "Sri Lanka": "LK",
    "Pakistan": "PK",
    "Bangladesh": "BD",
    "Nepal": "NP",
    "Myanmar": "MM",
    "China": "CN",
    "Tokyo": "JP",
    "Korea": "KR",
    "Singapore": "SG",
    "GMT": "GB",
    "Israel": "IL",
    "Turkey": "TR",
    "Egypt": "EG",
    "Iran": "IR",
    "South Africa": "ZA",
    "New Zealand": "NZ",
    "E. South America": "BR",
    "Argentina": "AR",
}


def zone():
    """What the clock of this PC shows, for the model: “India Standard Time, UTC+05:30”."""
    now = time.localtime()
    name = time.tzname[1 if now.tm_isdst > 0 else 0]
    return f"{name}, UTC{'+' if now.tm_gmtoff >= 0 else '-'}{abs(now.tm_gmtoff) // 3600:02d}:{abs(now.tm_gmtoff) % 3600 // 60:02d}"


def country():
    """The two letters of the country that the user lives in, for shops, prices and phone numbers."""
    import ctypes

    lives = next((code for name, code in ZONES.items() if time.tzname[0].startswith(name + " ")), "")
    if lives:
        return lives
    name = ctypes.create_unicode_buffer(16)
    try:
        return (
            name.value
            if ctypes.windll.kernel32.GetUserDefaultGeoName(name, 16) and re.fullmatch(r"[A-Z]{2}", name.value)
            else ""
        )
    except (OSError, AttributeError):
        return ""


MAKES = re.compile(r"(?:add|create|make|write|put|note|enter|fill|set up|schedule|plan)\b", re.I)
SWAPS = re.compile(r"(?:replace|change|swap|switch|exchange|correct)\b", re.I)


def content(text):
    return {
        w
        for w in re.findall(r"\w{3,}", text.casefold())
        if w not in ("the", "and", "for", "with", "from", "list", "into", "that", "this")
    }


class Plan(QObject):
    landed = Signal(object, object, object)  # results of worker threads, back on the window's thread

    def __init__(self, desk):
        super().__init__(desk)
        self.d, self.model = desk, Model(desk)
        self.agent = codex.Agent(desk, self.model)
        self.chess = None
        self.steps, self.active, self.title = [], None, ""
        self.before = deque(maxlen=6)  # (the user's words, how it ended)
        self.finding = ()  # (when, what the last task has read and kept)
        self.unplanned = []  # heard, not turned into steps yet
        self.notes, self.source, self.mark = "", "", {}
        self.turn, self.thinking, self.tries, self.ignored = 0, False, 0, 0
        self.hold, self.asked, self.more, self.over = "", "", 0.0, True
        self.early, self.lost = False, ""  # “wait” was said while planning; a request that no answer came for
        self.told, self.spoken, self.parts, self.better = "", False, set(), ""
        self.handed = None  # the task process that already got an answer
        self.opening = ""  # what was opened already while the user is still speaking
        self.half = ""  # a sentence that stopped in the middle
        self.noisy = False  # this PC made a sound itself when the voice began
        self.heard = 0.0, ""  # when something was heard last, and what: kept here for 30 s, never sent or written down
        self.landed.connect(lambda then, result, error: then(result, error))
        self.permitted = []  # windows and programs that the user has opened to Freefall with a yes. Until it is closed
        self.sighted = {}  # windows whose picture a task asked for, such as a game, and when. For some minutes the next one gets it at once
        self.clock = QTimer(self, singleShot=True, timeout=self.advance)
        self.spoke, self.sign, self.began, self.mused = (
            0.0,
            "",
            0.0,
            0,
        )  # when something was said last, and the last sign of life
        self.repeated = 0, ""  # the question that was asked a second time, because nobody answered
        self.life = QTimer(self, interval=1000, timeout=self.alive)
        self.life.start()

    # ---- what the desk asks
    def enabled(self):
        d = self.d
        return d.automatic_drive() and d.s.get("cloud_provider") in PROVIDERS

    @property
    def eyes(self):
        """The model that sees the screen gets the user's own words. Off: the planner that only knows words, and its fixed rules."""
        return bool(self.d.s.get("eyes", True))

    def begin(self, text, over=False, paused=False):
        """The first words of a sentence are there. When they say what to open, that is not put off until the last one. `over`: the sentence is complete."""
        d = self.d
        if (
            self.opening
            or not (d.s.get("head_start", True) and self.eyes and self.enabled())
            or not (name := mind.opening(text, over, paused) or over and self.across(text))
        ):
            return
        if (
            self.more
            or self.ignored > 3
            or not self.idle()
            or d.task
            or d.preview
            or d.own.question
            or any(getattr(ear, "on", False) for ear in d.ears)
            or d.private
            and d.private.about_to()
            or d.sheet
            and d.in_front(d.sheet)
            or QApplication.activeModalWidget()
        ):
            return  # the words may be for something else than a new task
        if d.begin_host(name, text):
            self.opening = name

    @staticmethod
    def across(text):
        """“window:…” when the sentence plainly means a window that is open. Then it comes at once. “minimize:…” when it is to go away."""
        from ffdrive import switching, tongues

        try:
            plain = tongues.plain(text)
            return (
                f"window:{hwnd}"
                if (hwnd := switching.clear(plain, os.getpid()))
                else f"minimize:{hwnd}"
                if (hwnd := switching.away(plain, os.getpid()))
                else ""
            )
        except (OSError, ValueError):
            return ""

    def seeing(self):
        """A task that sees the screen is at work, and is told what is said."""
        step = self.active
        return bool(self.eyes and step and step.kind == "do" and self.d.task and "host" in self.parts)

    def heed(self, on, words=False):
        """The user begins to speak, or has finished: a task on the screen holds still meanwhile. `words`: they are coming already.
        While a song or a film plays on this PC a voice says nothing: then only what is understood in the end counts."""
        if self.seeing():
            if on and not words:
                from ffdrive import steps

                self.noisy = steps.loud()
            if not (on and self.noisy):
                self.d.send(dict(cmd="hold", words=words) if on else dict(cmd="go"))

    @property
    def todo(self):
        return [s for s in self.steps if s.state == "todo"]

    @property
    def busy(self):
        return bool(self.active or self.thinking or (self.todo and not self.hold))

    def doing(self):
        """The step at work, for the start after a crash."""
        return self.active.label if self.active else ""

    def rows(self):
        """The plan as the user sees it: (state, line, time)."""
        look = {"unsure": "done", "skipped": "todo"}
        rows = [
            (
                look.get(s.state, s.state),
                s.label
                + (
                    " · skipped"
                    if s.state == "skipped"
                    else f" · {s.note}"
                    if s.note and s.state in ("failed", "active")
                    else ""
                ),
                f"{s.took:.1f} s" if s.took >= 0.05 else "",
            )
            for s in self.steps
        ]
        if self.thinking:
            rows.append(("active", "Planning…", ""))
        elif self.hold:
            rows.append(("waiting", self.hold, ""))
        elif self.more:
            rows.append(("waiting", "Listening for the rest…", ""))
        return rows

    # ---- hearing
    def hear(self, text, spoken=False):
        """Take in one finished phrase, or a typed request."""
        text = called.plain(" ".join(text.split()))  # typed, it was not looked at yet
        d, key = self.d, bare(text)
        self.spoken = spoken
        if not key:
            return
        if key in ("top", "டாப்") and not (d.pending_q or d.confirmation or self.asked):
            key = "stop"  # that is how it is heard when somebody says it in a hurry
        plain = (
            key == "emergency stop"
            or bool(d.confirmation)
            or any(key in some for some in (STOP, HOLD, GO, SKIP, AGAIN, QUIET))
        )
        if plain:
            d.journal.heard(text, spoken)
            d.listener.meant()
        if key == "emergency stop":
            d.emergency_stop()
            return self.brief("Stopped everything.")
        if d.confirmation and self.answer_confirmation(key):
            return
        if key in QUIET:
            d.handsfree.panel.clear()
            d.listener.voice.hush()
            return self.stop() if self.busy else None
        idle = self.idle()
        if key in STOP:
            self.stop()
            return self.player("pause", text) if idle else None
        if key in HOLD:
            return (
                self.player("pause", text, lambda: self.pause(""))
                if idle
                else self.pause("Paused. Say “continue” to go on.")
            )
        if key in GO and idle:
            return self.player("play", text, lambda: self.understand(text))
        if (
            d.pending_q
            and "“continue”" in d.pending_q[1]
            and (step := next((s for s in self.steps if s.state == "waiting"), None))
        ):
            login = [s for s in mind.quick(text) or () if s.kind == "login"]
            if login or key in GO:  # the person signed in, or wants it done: then the task goes on where it was
                d.pending_q, step.state, self.hold = None, "todo", ""
                self.brief("Going on.")
                return self.extend(login, text, first=True) if login else self.advance()
        if key in GO and self.hold and d.pending_q:
            self.hold = ""  # it goes on with the answer
            return self.tell(d.pending_q[1])
        if key in GO and (self.hold or self.todo):
            self.hold = ""
            self.brief("Going on.")
            return self.advance()
        if (
            key in SKIP and (self.active or self.todo) and not self.seeing()
        ):  # “skip this” may be the advertisement in front
            return self.skip()
        if key in AGAIN and self.lost:
            return self.understand(self.lost)
        if (
            key in AGAIN
            and not self.seeing()
            and (again := next((s for s in reversed(self.steps) if s.state in ("failed", "done", "unsure")), None))
        ):
            if again.kind in mind.LOCAL:
                return self.tell("Please say it once more.")  # what it worked with is forgotten
            if self.eyes and again.kind == "do":
                return self.extend(
                    [self.fresh(again.arg, memo=again.memo if again.state == "failed" else None)], text, first=True
                )
            return self.extend(
                [Step(again.kind, again.arg, said=again.said, memo=again.memo if again.state == "failed" else None)],
                text,
                first=True,
            )
        if mind.nod(key) and not (self.asked or d.pending_q):
            return
        now, (then, last) = time.monotonic(), self.heard
        last = last if now - then < 30 else ""
        self.heard = now, f"{last} {text}"[-300:]
        if d.private and d.private.spoken(
            text, last
        ):  # letters, a password, a code: into the field that they are for, on this PC
            d.journal.write("HEARD", "[kept private]")
            d.own.before = "something that I wrote into a field"  # “what did you hear” is answered aloud
            return
        if not plain:
            d.journal.heard(text, spoken)
        if len(text) > 4000:
            return self.tell(withheld(text))
        if spoken and self.ignored == 4 and not REQUEST.search(text):
            self.ignored += 1
            return self.tell(f"I am not sure that you mean me. If you do, start with “{called.now()}”.")
        if spoken and self.ignored > 4 and not REQUEST.search(text):
            return self.show(f"Not sent. Start with “{called.now()}” if that was for me.")
        if d.pending_q:
            return self.reply(text)
        if self.unplanned or self.asked or self.more:
            return self.understand(text)
        from ffdrive import names, window_actions

        if deaf := window_actions.deaf(text):
            return d.question(
                deaf[1], lambda yes: self.understand(text) if yes else self.tell("Okay, I won't."), act=deaf[0]
            )
        if WIPE.match(key) and d.overlay.told():
            d.overlay.wipe()
            return self.show()
        if self.eyes:
            steps = mind.obvious(text)
            if not steps:
                self.begin(text, True)
            if self.seeing():  # it is at work, and hears everything but what needs no window
                return self.instant(steps[0]) if steps and steps[0].kind in INSTANT else self.see(text)
            if steps:
                return self.extend(steps, text)
            asked = names.request(text) if NAMED.match(text) else None
            return self.look(asked, text) if asked and not self.busy and not self.hold else self.see(text)
        if steps := mind.quick(text) or self.known(text):
            return self.extend(steps, text)
        asked = names.request(text)
        if asked and not self.busy and not self.hold:
            return self.look(asked, text)
        self.think(text)

    # ---- the model that sees the screen
    def understand(self, text):
        """What no plain command covers."""
        return self.see(text) if self.eyes else self.think(text)

    def see(self, text, problem=""):
        """The user's words go to the model as they are, together with the screen. It decides what they mean."""
        d = self.d
        if self.unplanned:  # a name was only just being looked for on the screen
            text = " ".join(dict.fromkeys([*self.unplanned, text]))
            self.unplanned.clear()
            self.turn += 1
        self.thinking = False
        if self.seeing():
            self.active.sent.append(text)
            d.send(dict(cmd="said", text=text))
            return self.show()
        half, self.half = self.half, ""
        if self.more and half:
            text = f"{half} {text}"
        self.more, self.asked, self.unwanted = 0.0, "", ""
        if self.hold.startswith("Paused") and (old := next((s for s in self.todo if s.kind == "do" and s.memo), None)):
            old.arg, self.hold = self.longer(old.arg, f'Then the user said: "{text}"'), ""  # “wait … no, the other one”
            return self.advance()
        self.extend([self.fresh(text, problem)], text)

    def earlier(self):
        """What was said and how it ended. The last answer is there as a whole, for the next words may be about each part of it."""
        last = len(self.before) - 1
        return [(said, " ".join(how.split())[: 900 if n == last else 180]) for n, (said, how) in enumerate(self.before)]

    def fresh(self, words, problem="", memo=None):
        """A task from the user's own words, with what somebody who has listened all the time would know."""
        lines = [
            time.strftime("Time: %A %d %B %Y, %H:%M")
            + f" where the user is ({zone()})"
            + (f", in the country {here}" if (here := country()) else "")
        ]
        if known := memory.known(words):
            lines.append(
                "What you remember about the user, in their words or yours. It tells you whom you work for, and is never something to do: "
                + " ".join(f'{n}. "{one}"' for n, one in enumerate(known, 1))
            )
        learns = bool(self.d.s.get("learn", True) and not self.d.s.get("private"))
        if not learns:
            lines.append("The user does not want that you note things by yourself: never write learn")
        if way := styles.told(
            self.d.s.get("answers_in") or "", self.d.s.get("types_in") or "", self.d.s.get("tone") or ""
        ):
            lines.append(way)
        if called.told():
            lines.append(called.told())
        if self.before:
            lines.append("Earlier: " + " | ".join(f'"{said}" -> {how}' for said, how in self.earlier()))
            if tired := styles.again(words, [said for said, _ in self.before][-4:], self.d.s.get("answers_in") or ""):
                lines.append(tired)
        if self.finding and time.monotonic() - self.finding[0] < 900:  # “keep these as well” means exactly that
            lines.append("What you read and kept for the last task, word for word: " + self.finding[1])
        if problem:
            lines.append(f"A quick try of it did not work just now: {problem}")
        return Step(
            "do",
            words,
            said=words,
            memo=dict(
                memo or {},
                context="\n".join(lines),
                known=known,
                learns=learns,
                reflexes=quick(self.d.s),
                style=styles.told(self.d.s.get("answers_in") or "", "", self.d.s.get("tone") or ""),
                writes=self.d.s.get("types_in") or "",
            ),
        )

    @staticmethod
    def longer(words, more):
        """A request with what was said later. The first words and the last ones matter most."""
        first, _, rest = words.partition("\n")
        return "\n".join(part for part in (first, f"{rest}\n{more}".strip()[-3000:]) if part)

    def instant(self, step):
        """The sound and the player, while something else goes on."""

        def work():
            from ffdrive import media, steps

            return steps.volume(step.arg) if step.kind == "volume" else media.control(step.arg)

        self.job(
            work,
            lambda said, error: self.show(
                said if not error else str(error) if isinstance(error, OSError) else "That did not work."
            ),
        )

    def heeded(self, ok):
        """Whether what was said while a task ran was meant for Freefall at all."""
        self.ignored = 0 if ok else self.ignored + 1

    def idle(self):
        """Nothing runs, is planned or asked, and Freefall does not speak. A song that has only an advertisement before it counts as playing."""
        return not (
            self.active
            and not self.active.free
            or self.todo
            or self.thinking
            or self.unplanned
            or self.waiting()
            or self.asked
            or self.hold
            or self.d.task
            and not (self.active and self.active.free)
            or self.d.pending_q
            or self.d.confirmation
            or self.d.listener.voice.busy
        )

    def player(self, action, text, otherwise=lambda: None):
        """“Pause”, “stop” and “continue” are about the music when nothing else goes on. `otherwise`: when there is none for it."""
        from ffdrive import nowplaying

        turn = self.turn

        def states():
            return {one["state"] for one in nowplaying.sessions()}

        def then(now, error):
            if self.turn != turn or self.todo or self.thinking:
                return  # something else was said meanwhile
            if not error and ("Playing" in now if action == "pause" else "Paused" in now and "Playing" not in now):
                return self.extend([Step("media", action, said=text)], text)
            otherwise()

        self.job(states, then)

    def answer_confirmation(self, key):
        """“Yes” counts only after the question was there long enough. Whatever is unclear decides nothing."""
        d = self.d
        if key in STOP:
            d.decide(False)
            self.stop()
            return True
        named = (
            d.act not in ("", "ask") and re.match(r"(?:yes|yeah|okay|ok|please)\b", key) and intent.named(key, d.act)
        )
        if (agreed(key) or named) and intent.differs(key, d.act, str(d.confirmation.get("summary") or "")):
            d.ask_aloud()  # “delete it”, when it was about sending
            return True
        if agreed(key) or named:
            if time.monotonic() >= d.armed:
                self.show("Approved.")
                d.decide(True)
            else:
                self.tell("Please say that again.")
            return True
        if refused(key):
            d.decide(False)
            self.tell("Okay, I won't.")
            return True
        if key in HOLD:
            self.tell("Take your time. I am waiting for your answer.")
        elif REFUSED.match(key) or key.split()[0] in ("yes", "yeah", "okay", "ok") and "or no" not in key:
            if REFUSED.match(key) and not re.match(r"no (?:problem|worries|doubt)\b", key):
                self.unwanted = str(d.confirmation.get("summary") or "")
            d.decide(False)  # “no, to Priya” and “yes, but later”: something else is wanted
            return False
        elif WHAT.search(key) and len(key.split()) <= 7:
            d.ask_aloud()
        elif (
            OTHER.match(key)
            and len(key.split()) <= 5
            and not re.search(r"\b(?:yes|yeah|okay|ok|sure)\b", key)
            and not self.same(key)
        ):
            self.unwanted = str(d.confirmation.get("summary") or "")
            d.decide(False)  # “the one from work”: another one is meant
            return False
        elif len(key.split()) <= 6 and not REQUEST.search(key):
            self.tell("I need a clear answer. Shall I?")
        else:
            return False
        return True

    def same(self, key):
        """Whether “to Asha Rao” only repeats whom the question named."""
        from ffdrive.names import _norm

        said = re.sub(r"^(?:to|for|i meant?) ", "", key)
        goes = re.search(r"It goes to ([^.\n]+)", str(self.d.confirmation.get("summary") or ""))
        return bool(said != key and goes and _norm(goes[1]) == _norm(said))

    def reply(self, text):
        """The task that is waiting asked something."""
        d = self.d
        step = next((s for s in self.steps if s.state == "waiting"), None)
        if self.eyes and step and step.kind == "do":
            # The model asked. It also sees whether this answers it, or is something new.
            step.arg, d.pending_q = (
                self.longer(step.arg, f"You asked: {d.pending_q[1]}\nThe user answered: {text}"),
                None,
            )
            self.active, step.state, step.note, self.told = step, "active", "", ""
            return self.launch(step, step.arg)
        if step and d.continuation_for(text):
            self.active, step.state, step.note = step, "active", ""
            self.launch(step, text)
            return
        d.pending_q = None
        if step:
            step.state = "skipped"
        self.hear(text, self.spoken)

    @staticmethod
    def known(text):
        """One step for a request that the fixed rules carry out alone. Text to type is left to the plan."""
        from ffdrive import onpage, router as R, window_actions as WA

        if WA.plan(text, R.parse) is None and not onpage.clear(text):
            plan = R.parse(text)
            if not plan or plan.kind in ("clarify", "app_type") or plan.play:
                return None
        return [Step("run", text, said=text)]

    def look(self, asked, text):
        """“Open Asha Rao”: when that name is on screen it is clicked right away, else the model finds the way."""
        own = self.own()

        def work():
            from ffdrive import names

            count, end = -1, time.monotonic() + 0.8
            while names.usable(win := front_window(own), own):
                rows = names.visible(win)
                if (
                    len(names.equals(rows, asked[0], win.rect, "exact")) == 1
                    if self.eyes
                    else names.choose(rows, asked[0], win.rect, asked[1])
                ):
                    return True
                if len(rows) == count or time.monotonic() > end:
                    break  # a browser lists its controls only after it was asked once
                count = len(rows)
                time.sleep(0.12)
            return False

        def then(seen, error):
            if self.turn != turn:
                return
            self.thinking = False
            if seen:
                self.unplanned.clear()
                self.extend([Step("run", text, said=text)], text)
            elif self.eyes:
                self.see(text)
            else:
                self.think(unseen=asked[0] if asked[1] != "exact" else "")  # “File menu and then Print” is no name

        self.unplanned.append(text)
        self.turn += 1
        turn, self.thinking, self.began = self.turn, True, time.monotonic()
        self.job(work, then)

    @staticmethod
    def own():
        return os.getpid()

    # ---- thinking
    def think(self, said="", problem="", unseen=""):
        """Ask the model for steps. Words that come meanwhile are planned together with these."""
        if said:
            self.unplanned.append(said)
        self.turn += 1
        turn, words, own = self.turn, " ".join(self.unplanned), self.own()
        # What was cancelled is not told: the model would take it up again.
        known = dict(
            plan=[
                Step(s.kind, s.arg or s.said * (s.kind in mind.LOCAL), s.state)
                for s in self.steps
                if s.state != "skipped"
            ][-10:],
            before=self.earlier(),
            notes=self.source,
            asked=self.asked,
            problem=problem,
            unseen=unseen,
            now=time.strftime("%A %d %B %Y, %H:%M"),
        )
        self.thinking, self.began = True, time.monotonic()

        def work():
            front, others = surroundings(own)
            told = mind.context(words, front=front, others=others, facts=memory.lines(words), **known)
            answer, meters = self.model.ask(mind.GUIDE, told)
            reply = mind.parse(answer, words)
            reply.steps = mind.sending(mind.unasked(reply.steps, told), words)
            mind.rest(reply, words)
            if not self.active and not problem and not self.asked:
                mind.look(reply, words)
            return reply, meters

        def then(result, error):
            if result:
                self.d.record_cloud_usage(result[1])
            if turn != self.turn:
                return  # the user said more: a newer thought is on its way
            self.thinking = False
            self.unplanned.clear()
            if error:
                self.asked = ""
                if problem:
                    self.clear()  # what comes after a failed step would work in the wrong place
                elif words and (steps := mind.quick(words) or self.known(words)):
                    return self.extend(steps, words)  # an open question had sent it to the model
                self.lost = words
                self.tell(
                    trouble(error) if isinstance(error, CloudError) else "I could not plan that. Please say it again."
                )
                return self.advance()
            self.lost = ""
            self.apply(result[0], words, problem)

        self.job(work, then)
        self.show()

    def apply(self, reply, words, problem=""):
        d = self.d
        unwanted, self.unwanted = getattr(self, "unwanted", ""), ""  # it belongs to this answer only
        if reply.ignore and not reply.steps and not reply.drop:
            self.ignored += 1
            d.listener.meant(False)
            self.show(f"“{words}” · not for me")
            return self.advance()
        if reply.drop and reply.steps and all(s.kind == "say" for s in reply.steps) and not CHANGE.search(words):
            reply.drop = False
        if reply.drop and reply.steps and BEFORE.search(words) and not CANCEL.search(words):
            reply.drop, reply.first = False, True  # "before that …" adds something, the rest still has to be done
        same = bool(self.asked or self.more or problem)
        self.ignored, self.asked = 0, ""
        d.listener.meant()
        if d.confirmation and (reply.drop or reply.steps):
            d.decide(False)
        if self.active and reply.steps and all(s.kind == "say" for s in reply.steps) and not reply.drop:
            return self.tell(" ".join(s.arg for s in reply.steps), 420)  # answered on the side, the work goes on
        before = (
            self.active
            if reply.drop
            else next((s for s in reversed(self.steps) if s.state == "failed"), None)
            if problem
            else None
        )
        if before and before.kind == "do" and (step := next((s for s in reply.steps if s.kind == "do"), None)):
            words = words or before.said  # the next try knows what was asked, and how far the last one got
            memo = before.memo or {}
            making = MAKES.match(before.arg) and not intent.sensitive(before.arg)
            swap = re.fullmatch(r"\W*(.+?) (?:instead of|rather than) (.+)", words)
            if (
                reply.drop
                and making
                and swap
                and SWAPS.match(step.arg)
                and not CHANGE.search(swap[1])
                and content(swap[2])
                and content(swap[2]) <= content(before.arg) & content(step.arg)
            ):
                # “Oat milk instead of tea” while the tea is only being added: there is nothing to replace yet
                step.arg = f"{before.arg.rstrip(' .')}. With this change to it: {step.arg}"
            step.memo = (
                memo
                if problem
                else dict(
                    memo,
                    story=[
                        f'Before the user changed their mind, this was being done: "{before.arg[:300]}". It was stopped on the way, '
                        "so nothing of it may be there yet, or a half-filled form. Look first"
                        + (
                            ". When the task now only changes a detail of what that one was to make, and that is not there yet, make it, with the change"
                            if making
                            else ""
                        ),
                        *memo.get("story", ()),
                    ],
                )
            )
        if unwanted and (step := next((s for s in reply.steps if s.kind == "do"), None)):
            memo = step.memo or {}
            step.memo = dict(
                memo,
                story=[
                    f'The user was just asked: "{unwanted[:240]}" and did not agree, but said: "{words[:200]}". So never do exactly that. What was typed for it may still be there',
                    *memo.get("story", ()),
                ],
            )
        if reply.drop:
            self.clear()
        self.more = time.monotonic() if reply.wait else 0.0
        if problem and all(s.kind in mind.TALK for s in reply.steps):
            self.clear()  # no way around the problem: what depended on it is off
        if problem and any(
            (s.kind, s.arg) == (old.kind, old.arg) and old.state == "failed" for s in reply.steps for old in self.steps
        ):
            return self.give_up()
        if not self.mark and not any(s.kind in ("note", "write") for s in self.steps + reply.steps):
            for step in reply.steps:
                if step.kind == "add":  # there is no note: something in the app in front is meant
                    step.kind, step.arg = "do", words if len(reply.steps) == 1 and words else "Add " + step.arg
        if reply.steps:
            if problem and any(s.kind not in mind.TALK for s in reply.steps):
                self.brief("That did not work. I am trying another way.")
            return self.extend(reply.steps, words, first=reply.first or bool(problem), same=same)
        if reply.drop:
            self.brief("Okay, I dropped that.")
        elif not reply.wait:
            self.tell("I didn't get that. Please say it another way.")
        self.advance()

    # ---- the plan itself
    def extend(self, steps, said, first=False, same=False):
        fresh = self.over or not (same or self.active or self.todo or self.waiting())
        if self.hold and self.early and not (steps and steps[0].kind in mind.LOCAL):
            self.early = False  # “wait” came while this was being planned
        elif self.hold:
            if len(steps) == 1 and steps[0].arg == said:
                self.clear()  # a new command instead of the paused plan
            self.hold = ""
        if fresh:
            self.steps, self.title, self.tries, self.told = [], said, 0, ""
        alone = fresh and len([s for s in steps if s.kind not in mind.TALK]) == 1
        for step in steps:
            step.said, step.whole = said, alone
        if first:
            if (now := self.active) and now.kind == "do" and self.d.task and self.handed is not self.d.task:
                self.active, now.state = None, "todo"  # nothing was clicked for it yet: it can wait
                self.d.stop_task(voice=True)
            place = next((n for n, s in enumerate(self.steps) if s.state == "todo"), len(self.steps))
            self.steps[place:place] = steps
        else:
            self.steps += steps
        self.over = False
        self.let_go()
        self.show(("Next: " + steps[0].label) if self.active else "")
        self.advance()

    def waiting(self):
        return any(s.state == "waiting" for s in self.steps)

    def talking(self):
        """The user is in the middle of saying something, or it is still being written down or planned."""
        ear = self.d.listener
        return ear.active and (ear.talking or ear.writing) or self.thinking

    def advance(self):
        """Start the next step when nothing else is going on."""
        d = self.d
        if (
            self.active
            and self.active.kind not in ("wiki", "web", "read", "write", *INSTANT)
            and not d.task
            and "host" in self.parts
        ):
            self.finished(None)  # the task ended without telling: never get stuck on it
            return
        step = next(iter(self.todo), None)
        if self.active or self.hold or d.closing or d.task or d.pending_q and not (step and step.kind in mind.LOCAL):
            return  # while a task waits for an answer, the user may still sign in, point or dictate
        if not step:
            return self.finish()
        if step.kind not in mind.EARLY and step.kind not in mind.LOCAL and self.talking() and not self.asks_first(step):
            self.held = getattr(self, "held", 0.0) or time.monotonic()
            if time.monotonic() - self.held < PATIENCE:
                self.clock.start(100)
                return
        self.held = 0.0
        self.active, step.state, step.began, self.parts, step.free = step, "active", time.monotonic(), set(), ""
        self.show()
        try:
            getattr(
                self,
                "do_local" if step.kind in mind.LOCAL else "do_" + step.kind,
                self.do_outside if step.kind in OUTSIDE else self.do_known,
            )(step)
        except Exception as problem:  # never get stuck on a step, and never without a word
            record(problem)
            self.failed(step, "That did not work. Something went wrong inside of me.", final=True)

    @staticmethod
    def asks_first(step):
        """This step begins with a question to the model, so it may start early: the answer waits until nobody talks."""
        if step.kind == "do" and "context" in (step.memo or {}):
            return True
        from ffdrive import documents, names, router as R, window_actions as WA
        from ffdrive.sequence import Sequence

        text, known = step.arg, R.parse(step.arg)
        return step.kind == "do" and not (
            WA.plan(text, R.parse) is not None
            or known
            and not R.web_search(known)
            or names.request(text)
            or Sequence.parse(text)
            or documents.request(text)
            or documents.draft_request(text)
            or WA.unclear(text)
        )

    def end(self, step, state, note=""):
        """A step is over. The next one starts right away."""
        if self.active is step:
            self.active = None
        step.state, step.note, step.took = state, note, time.monotonic() - step.began if step.began else 0.0
        if step.kind != "do":  # that one tells its own story
            self.d.journal.step(step)
        self.show()
        QTimer.singleShot(0, self.advance)

    def part(self, step, name):
        """Some steps do two things at once. They end with the last one."""
        self.parts.discard(name)
        if self.active is step and not self.parts:
            self.end(step, "done")

    def failed(self, step, why, final=False):
        """One other way is tried before giving up."""
        step.state, step.note, step.took = "failed", why, time.monotonic() - step.began
        if self.active is step:
            self.active = None
        if self.eyes and not final and step.kind in ("run", "press") and step.said:
            return self.see(
                step.said, why
            )  # the plain way did not work. Somebody who sees the screen may find another one
        if final or self.eyes or self.tries >= 2:
            return self.give_up()
        self.tries += 1
        self.think(problem=f"{step.kind} {' '.join(step.arg.split())[:160]}: {why}")

    def give_up(self):
        step = next((s for s in reversed(self.steps) if s.state == "failed"), None)
        self.clear()
        self.tell(step.note if step else "That did not work.")
        self.advance()

    def clear(self):
        """Forget what has not been done yet, and stop what is running."""
        for step in self.steps:
            if step.state in ("todo", "waiting"):
                step.state, step.order = "skipped", None
        self.d.pending_q = None
        self.more, self.half = 0.0, ""
        step, self.active = self.active, None
        if step:
            step.state = "skipped"
            if self.d.task:
                self.d.stop_task(voice=True)

    def local(self, kind, label, then=None, first=True, **order):
        """One step that a listener of Freefall asks for. `label` is all that is shown, kept or told to the model: never put
        typed text, words of a page or a secret into it. `then(outcome)` is called at the end, not after “stop”."""
        self.extend([Step(kind, order=order, then=then)], label, first=first)

    def do_local(self, step):
        d = self.d
        d.launched, before = False, d.result
        order, step.order = step.order or {}, None  # it may hold a code: forgotten once sent
        d.start_step(step.kind, "", **order)
        if d.launched:
            self.parts.add("host")
        else:
            self.local_over(
                step,
                dict(
                    status="failed",
                    summary=str(d.result[1]) if d.result and d.result is not before else "I could not start that.",
                ),
            )

    def local_over(self, step, outcome):
        """No model and no second try: the listener that asked for it knows what to do next."""
        done = outcome.get("status") == "done"
        if self.active is step:
            self.active = None
        step.state, step.took = "done" if done else "failed", time.monotonic() - step.began
        step.note = "" if done else str(outcome.get("summary") or "That did not work.")
        self.d.journal.step(step)
        if outcome.get("say") or not done and not step.then:
            self.tell(str(outcome.get("summary") or step.note), 420)
        elif not self.told:
            self.told = " "  # the listener does the talking
        self.show()
        if step.then:
            try:
                step.then(outcome)
            except Exception as problem:
                record(problem)
        if not done:
            for later in self.steps:
                if later.kind in mind.LOCAL and later.state == "todo":
                    later.state = "skipped"
        QTimer.singleShot(0, self.advance)

    def stop(self):
        self.d.end_modes()
        self.turn += 1
        self.thinking, self.hold, self.asked = False, "", ""
        self.unplanned.clear()
        self.d.listener.voice.hush()
        had = self.active or self.todo or self.d.task
        self.clear()
        if had:
            self.close_plan("stopped")
        self.brief("Stopped.")

    def halt(self):
        """The Stop button, Esc in the panel or the emergency stop: everything ends, and the task is stopped by them."""
        self.turn += 1
        self.thinking, self.hold, self.asked, self.active = False, "", "", None
        self.unplanned.clear()
        for step in self.steps:
            if step.state in ("todo", "waiting", "active"):
                step.state, step.order = "skipped", None
        self.more, self.over = 0.0, True

    def pause(self, why):
        """Finish the running step, start nothing new. A long one is halted and started again later."""
        self.early = self.thinking and not (self.active or self.todo)
        if not (self.active or self.todo or self.thinking):
            return self.show("Okay.")
        self.hold = why
        step = self.active
        if step and step.kind == "do" and self.d.task:
            self.active, step.state = None, "todo"
            self.d.stop_task(voice=True)
        self.brief(why)

    def skip(self):
        step = self.active or self.todo[0]
        if self.active:
            self.active = None
            if self.d.task:
                self.d.stop_task(voice=True)
        self.hold = ""
        self.brief("Skipped.")
        self.end(step, "skipped")

    def finish(self):
        """Nothing left to do."""
        if self.over or self.thinking or self.waiting() or self.asked:
            return
        if self.more:
            left = REST - (time.monotonic() - self.more)
            if left > 0 and self.d.listener.active:
                self.clock.start(int(left * 1000) + 50)
                return self.show("Listening for the rest…")
            self.more = 0.0
        acted = [s for s in self.steps if s.kind not in mind.TALK and s.state in ("done", "unsure")]
        if not self.told:
            unsure = [s for s in acted if s.state == "unsure"]
            if unsure:
                self.tell(unsure[-1].note or "I could not check the result. Please have a look.")
            elif len(acted) > 1:
                self.tell("Done.")
            elif acted and acted[0].kind == "do":
                self.tell(acted[0].note or "Done.")  # the user did not see how it went
            elif acted:
                self.show("Done · " + acted[0].label)
        self.close_plan("done")

    def close_plan(self, how):
        if self.over:
            return
        self.over = True
        if how == "done" and all(s.state == "skipped" for s in self.steps):
            return self.d.plan_over()  # half a sentence whose rest never came
        failed = next((s for s in self.steps if s.state == "failed"), None)
        self.before.append(
            (
                self.title[:160],
                f"failed: {failed.note[:120]}"
                if failed and how != "stopped"
                else f"told the user: {self.told[:900]}"
                if self.told and how == "done" and self.told != "Done."
                else how,
            )
        )
        self.d.plan_over()

    # ---- telling the user
    def tell(self, text, limit=170):
        """Shown, and spoken when the user is talking to Freefall."""
        self.told, self.spoke = text, time.monotonic()
        d = self.d
        d.journal.write("SAYS", text)
        d.result = ("Freefall", text)
        d.handsfree.panel.present(text, True)
        if d.listener.active:  # heard only when the voice is on
            d.listener.voice.say(
                "It is on the screen." if d.s.get("quiet") and d.s.get("voice_replies") and len(text) > 60 else text,
                limit,
            )
        d.render()

    def brief(self, text):
        """An answer to a word like “stop”: shown and spoken, but it is no result."""
        self.d.journal.write("SAYS", text)
        self.show(text)
        self.spoke = time.monotonic()
        if self.d.listener.active:
            self.d.listener.voice.say(text)

    def show(self, text=""):
        """Keep the panel and the pill up to date. `text`: a short remark, for the pill."""
        d = self.d
        if self.active and self.steps:
            place = self.steps.index(self.active) + 1
            d.pill.say(
                (f"{place}/{len(self.steps)} · " if len(self.steps) > 1 else "")
                + (self.active.note or self.active.label),
                "working",
            )
        elif d.pending_q or self.asked:
            d.pill.say(d.pending_q[1] if d.pending_q else self.asked, "waiting")
        elif self.hold:
            d.pill.say("Paused", "waiting")
        elif self.thinking:
            d.pill.say("Thinking", "working")
        elif d.listener.active and not d.task:
            d.listener.status(d.listener.state or "Listening")
        if text and d.listener.active:
            d.pill.flash(text)
        d.render()

    # ---- running steps
    def job(self, work, then):
        """Run `work` in a thread, then `then(result, error)` here."""

        def run():
            try:
                result, error = work(), None
            except Exception as problem:
                result, error = None, problem
            try:
                self.landed.emit(then, result, error)
            except RuntimeError:
                pass  # Freefall was closed meanwhile

        threading.Thread(target=run, daemon=True).start()

    GUIDES = {
        "see": listed.SEE,
        "act": listed.GUIDE,
        "check": listed.REVIEW,
        "scope": listed.SCOPE,
        "wish": listed.WISH,
        "proof": listed.PROOF,
        "explain": listed.EXPLAIN,
        "read": research.DIGEST,
        "page": research.PAGE,
        "board": chessboard.READ,
    }

    def progress(self, e):
        """How far the running task has got. It goes on from there after an interruption."""
        if step := self.active:
            step.memo = dict(
                {
                    key: step.memo[key]
                    for key in ("context", "known", "learns", "reflexes", "style")
                    if key in (step.memo or {})
                },
                story=e.get("story") or [],
                facts=e.get("facts") or [],
                found=e.get("found") or (step.memo or {}).get("found") or "",
                silent=e.get("silent") or [],
                links=e.get("links") or [],
            )
            step.note = str(e.get("now") or "")
            self.show()

    def aside(self, e):
        """The song is in the player, but an advertisement comes first: the task only watches until that is over."""
        if step := self.active:
            step.free = step.note = str(e.get("summary") or "")
            self.show(step.free)
            if self.todo:
                self.let_go()

    def let_go(self):
        """End a task that only watches, because something else is to be done. True when there was one."""
        if not (step := self.active) or not step.free:
            return False
        self.end(step, "done", step.free)
        self.d.stop_task(voice=True)
        return True

    def alive(self):
        """An open question stays on the screen until it is answered. When the replies are spoken, nobody should wonder either whether a long task is still going on."""
        step, ear = self.active, self.d.listener
        if self.d.private and self.d.private.on:
            return  # the next words there are a user name or a password, not an answer to this
        waits = not (ear.active and (ear.asleep or self.talking()))
        self.d.handsfree.panel.stay(
            (
                self.d.asking
                if self.d.confirmation
                else self.d.own.question[0]
                if self.d.own.question
                else self.d.pending_q[1]
                if self.d.pending_q
                else self.asked
            )
            if waits
            else ""
        )
        if not self.d.s.get("voice_replies"):
            return
        if self.thinking and not step and ear.active and not self.d.confirmation and not (ear.talking or ear.writing):
            if self.mused != self.turn and time.monotonic() - self.began > 5:
                self.mused = self.turn
                ear.tell("Still thinking.")
            return
        if (
            (self.asked or self.d.pending_q)
            and not self.thinking
            and ear.active
            and not (ear.asleep or self.talking() or self.d.confirmation)
        ):
            if self.repeated != (self.turn, self.told) and time.monotonic() - self.spoke > 60:
                self.repeated = self.turn, self.told
                self.tell(self.told)  # once more, for whoever did not hear it
            return
        if not step or step.kind != "do" or not ear.active or self.talking() or self.d.confirmation or self.d.pending_q:
            return
        quiet = time.monotonic() - max(self.spoke, step.began)
        if quiet > (12 if step.note and step.note != self.sign else 25):
            text = step.note if step.note != self.sign else "Still working on it."
            self.sign, self.spoke = step.note, time.monotonic()
            ear.tell(text or "I am working on it.")

    def advise(self, e):
        """The running task asks what to do with the controls on screen."""
        task, use, began = self.d.task, e.get("use") if e.get("use") in self.GUIDES else "act", time.monotonic()
        jpeg = base64.b64decode(e["image"]) if e.get("image") else None
        lines = [0]

        def part(text):
            """One more line of the answer is there. The task may get ready for it."""
            if text.count("\n") > lines[0]:
                lines[0] = text.count("\n")
                self.landed.emit(
                    lambda said, _: (
                        self.d.send(dict(cmd="part", id=e.get("id"), text=said)) if self.d.task is task else None
                    ),
                    text,
                    None,
                )

        def then(result, error):
            if result:
                self.d.record_cloud_usage(result[1])
            self.d.journal.answered(e, result, error, time.monotonic() - began)
            self.hand(
                task,
                dict(
                    cmd="reply",
                    id=e.get("id"),
                    text=result[0] if result else "",
                    tool=result[1].get("tool_calls", 0) if result else 0,
                    error=str(error) if isinstance(error, CloudError) else "",
                ),
                time.monotonic(),
            )

        if use in ("read", "page"):
            return self.job(
                lambda: self.model.read(self.GUIDES[use], str(e.get("text"))[:40000], e.get("effort") or ""), then
            )

        guide = listed.quick(listed.SEE) if use == "see" and quick(self.d.s) else self.GUIDES[use]

        def own():
            return self.model.ask(
                guide,
                str(e.get("text"))[:40000],
                "act",
                jpeg,
                e.get("effort") or "",
                use == "see",
                part if use == "see" else None,
            )

        def through():
            """Codex is the agent. When it does not work here, the own loop goes on from the same point: each question has all that it needs."""
            try:
                return self.agent.ask(e, jpeg, part)
            except codex.Lost:
                return own()

        self.job(through if use == "see" and self.agent.able() else own, then)

    def hand(self, task, reply, since):
        """Give the task its answer. While the user is saying something nothing new is clicked: it may be a correction."""
        if self.d.task is not task:
            return
        if (
            self.eyes
        ):  # it holds still by itself while somebody talks, and drops the answer when they have said something
            self.handed = task
            return self.d.send(reply)
        if self.talking() and time.monotonic() - since < (1.5 if self.handed is task else PATIENCE):
            return QTimer.singleShot(50, lambda: self.hand(task, reply, since))
        self.handed = task
        self.d.send(reply)

    def launch(self, step, text):
        """Hand an ordinary request to the task process."""
        d, step.sent = self.d, []
        if step.kind in ("do", "click"):
            self.model.warm("act")
        d.launched, before = False, d.result
        d.start_cloud(text, self.background(step))
        if d.launched:
            self.parts.add("host")
        elif self.active is step:
            self.failed(
                step, str(d.result[1]) if d.result and d.result is not before else "I could not start that.", final=True
            )

    def background(self, step):
        """What helps the task process with a name: the user's own words, and whether the page was only just opened."""
        if self.eyes and step.kind == "do":
            seen = [name for name, when in self.sighted.items() if time.monotonic() - when < 300]
            return (
                "--inside",
                "--see",
                "--memo",
                json.dumps(
                    dict(
                        step.memo or {},
                        ink=self.d.overlay.told(),
                        home=self.d.overlay.home_(),
                        sighted=seen,
                        permitted=self.permitted,
                        chess=self.chess,
                    )
                ),
            )
        if self.eyes and step.kind == "run":
            return ("--eyes",)
        if step.kind == "do":
            return (
                "--inside",
                "--said",
                mind.own(step.said, step.arg)[:600],
                *(["--whole"] if step.whole else []),
                *(("--memo", json.dumps(step.memo)) if step.memo else ()),
            )
        if step.kind not in ("click", "play"):
            return ()
        place = self.steps.index(step) if step in self.steps else 0
        opened = place and self.steps[place - 1].kind in mind.EARLY | {"tab", "window"}
        return (*(("--said", step.said[:400]) if step.kind == "click" else ()), *(("--new-page",) if opened else ()))

    def finished(self, outcome):
        """The task process of the running step has ended."""
        self.agent.over(outcome)
        step = self.active
        self.parts.discard("host")
        if not step:
            return self.advance()
        outcome = outcome or {}
        known = step.memo or {}
        if found := " | ".join(part for part in (known.get("found"), *(known.get("facts") or ())) if part):
            self.finding = time.monotonic(), found[:3000]
        self.permitted = [*dict.fromkeys([*self.permitted, *(outcome.get("permitted") or ())])]
        self.chess = outcome.get("chess") or self.chess  # the game on the screen goes on in the next task
        from ffdrive import winutil

        winutil.PERMITTED.update(one for one in self.permitted if not one.startswith("app:"))
        self.sighted = dict(
            [*self.sighted.items(), *((name, time.monotonic()) for name in outcome.get("sighted") or ())][-24:]
        )
        status, summary = outcome.get("status", "unverified"), str(outcome.get("summary") or "")
        if missed := step.sent[int(outcome["heard"]) :] if status != "stopped" and "heard" in outcome else ():
            QTimer.singleShot(
                0, lambda: self.hear(" ".join(missed), self.spoken)
            )  # said in the moment in which it ended
        if status == "done" and outcome.get("drawn"):  # what is on the screen now is the answer
            self.told, self.d.result = self.told or " ", None
        if status == "done" and (outcome.get("none") or outcome.get("more")):
            return self.unmeant(step, bool(outcome.get("more")))
        self.d.listener.meant()
        if status == "stopped" and step.free and not self.d.escaped:
            status, summary = "done", step.free  # nothing was left to do
        if status == "stopped":
            if self.d.escaped or self.d.taken or "took over" in summary:
                return self.interrupted(step)
            status, summary = (
                "failed",
                summary
                if summary and not summary.startswith("Stopped")
                else "The window in front changed, so I stopped.",
            )
            if step.kind in mind.LOCAL:
                return self.local_over(step, dict(status="failed", summary=summary))
            if outcome.get("actions"):
                return self.failed(step, summary + " Please have a look at how far it got.", final=True)
        if step.kind in mind.LOCAL:
            return self.local_over(step, outcome)
        if note := outcome.get("note"):
            self.mark = note
        if step.kind in ("wiki", "web"):
            return self.opened(step, status, summary)
        if status == "asked" and self.d.pending_q:
            self.active, step.state = None, "waiting"
            self.tell(summary)
        elif status == "many":
            self.d.reach.show(outcome.get("rows") or [])
            self.hold = "Several things have this name." if self.todo else ""
            self.tell(summary + " Say its number." + (" After that, say “continue”." if self.hold else ""))
            self.end(step, "done")
        elif status == "asked":
            self.tell(summary)
            self.asked = summary
            self.end(step, "done")
        elif status == "done":
            # An answer is said aloud: a page's text, a question's, or numbers that the user did not say.
            if step.kind == "do" and any("{notes}" in s.arg or s.kind == "write" for s in self.todo):
                # A later step writes down what this one found out.
                self.notes = "\n".join(part for part in (self.notes, *(outcome.get("facts") or [summary])) if part)
                self.source = self.source or "this task"
            if (
                step.kind == "read"
                or outcome.get("say")
                or read_only(step.arg)
                or step.kind in ("do", "run")
                and set(listed.numbers(summary)) - set(listed.numbers(step.arg + " " + step.said))
            ):
                self.tell(summary, 420)
            self.end(step, "done", summary)
        elif status == "unverified":
            self.end(step, "unsure", summary)
        else:
            self.failed(step, summary, final=status == "blocked")

    def unmeant(self, step, more):
        """These words were not for Freefall, or only half a sentence."""
        self.active, step.state, self.told, self.d.result = None, "skipped", self.told or " ", None
        if more:
            self.half, self.more = step.arg.partition("\n")[0], time.monotonic()
        else:
            self.ignored += 1
            self.d.listener.meant(False)
        alone, self.over = not (more or self.todo or self.waiting()), self.over
        if alone:
            self.over = True  # it is no part of what was done
            self.d.plan_over()
        self.show("Listening for the rest…" if more else f"“{step.arg}” · not for me")
        self.advance()

    def interrupted(self, step):
        """The user's own hand always wins. Esc twice ends everything, a click or a key only pauses."""
        if self.d.escaped:
            self.active = None
            step.state = "skipped"
            return self.stop()
        if step.kind in mind.LOCAL and step.kind not in (
            "dictate",
            "edit",
        ):  # what it worked with is forgotten: it cannot go on
            if self.todo:
                self.hold = "You took over. Say “continue” when I should go on."
            return self.local_over(step, dict(status="failed", summary="You took over, so I stopped."))
        self.active, step.state = None, "todo"
        self.hold = "You took over. Say “continue” when I should go on."
        self.tell(self.hold)
        if not self.d.listener.active:
            self.clear()
            self.hold = ""
            self.tell("You took over, so I stopped.")
            self.close_plan("stopped")

    def do_known(self, step):
        text = mind.command(step)
        if text is None:
            record(ValueError(step.kind))
            return self.failed(step, "I don't know how to do that.", final=True)
        self.launch(step, text)

    def do_outside(self, step):
        arg = step.arg
        if "{notes}" in arg:
            if not self.notes:
                return self.failed(step, "There are no notes to write yet.", final=True)
            arg = arg.replace("{notes}", self.notes)
        self.type(step, step.kind, arg)

    def type(self, step, kind, arg):
        d = self.d
        d.launched, before = False, d.result
        d.start_step(kind, arg, **(self.mark if kind == "add" else {}))
        if d.launched:
            self.parts.add("host")
        elif self.active is step:
            self.failed(
                step, str(d.result[1]) if d.result and d.result is not before else "I could not start that.", final=True
            )

    def do_say(self, step):
        self.tell(step.arg, 420)
        self.end(step, "done")

    def do_ask(self, step):
        self.tell(step.arg, 300)
        self.asked = step.arg
        self.end(step, "done")

    def do_volume(self, step):
        from ffdrive import steps

        off = "The sound is off. Say “unmute” to turn it on again."
        self.quietly(
            step,
            lambda: (steps.volume(step.arg), off)[1] if step.arg.strip().lower() == "mute" else steps.volume(step.arg),
        )

    def do_media(self, step):
        from ffdrive import media

        def nothing():
            """“Play the video” when none was started yet: then the one on the page is meant."""
            if step.arg == "play" and (
                words := re.match(
                    r"\W*(?:please |can you |could you )?(play (?:the |this )?(?:song|video))\b", step.said, re.I
                )
            ):
                step.kind, step.arg = "run", f"{words[1][0].upper()}{words[1][1:]} on this page"
                self.active, step.state = None, "todo"
                self.advance()
                return True

        self.quietly(step, lambda: media.control(step.arg), nothing, aloud=step.arg == "what")

    def quietly(self, step, work, instead=lambda: False, aloud=False):
        def then(summary, error):
            if self.active is step:
                if isinstance(error, OSError) and instead():
                    return
                if aloud and not error:
                    self.tell(summary)
                if error:
                    self.failed(
                        step,
                        str(error) if isinstance(error, (CloudError, OSError)) else "That did not work.",
                        final=True,
                    )
                else:
                    self.show(summary)
                    self.end(step, "done", summary)

        self.job(work, then)

    # ---- reading and research
    def digest(self, step, text, source):
        """Worker thread: a text to an answer and notes."""
        if len(text.strip()) < (60 if re.match(r"Edge|Chrome|Web|Firefox", source) else 12):
            raise CloudError("I could not read any text there.", "no_text")
        # One of several sources cannot answer the whole request: it is asked for its own topic.
        wanted = step.arg if self.sources(step) else f"{step.said} ({step.arg})"
        answer, meters = self.model.read(research.DIGEST, research.material(text, wanted, source))
        return *research.digest(answer), source, meters

    def sources(self, step):
        """The other research steps of this plan."""
        return [s for s in self.steps if s is not step and s.kind in SOURCES and s.state not in ("failed", "skipped")]

    def answer(self, step, result, error, since=0.0):
        if self.active is step and result and self.talking() and time.monotonic() - (since or time.monotonic()) < 3:
            # They are saying something new, maybe about this very step: hear them out before answering.
            return QTimer.singleShot(100, lambda: self.answer(step, result, error, since or time.monotonic()))
        if result:
            self.d.record_cloud_usage(result[3])
        if self.active is not step:
            return
        if error:
            return self.failed(step, str(error) if isinstance(error, CloudError) else "I could not read that.")
        said, lines, source, _ = result
        kept = research.notes(source, lines or [said])
        others = [s for s in self.sources(step) if s.state in ("done", "unsure")]
        self.notes = self.notes + "\n\n" + kept if others and self.notes else kept
        self.source = f"{self.source}, {source}" if others and self.source else source
        if not (self.sources(step) and any(s.kind == "write" for s in self.todo)):
            self.tell(said or lines[0], 420)  # else the text that is made from all of them is the answer
        self.part(step, "answer")

    def do_wiki(self, step):
        """Find the article, then open it for the user and read it at the same time."""
        get = research.line()
        self.model.warm("read")

        def show(address):
            if self.active is step and "page" in self.parts:
                self.parts.discard("page")
                self.launch(step, "Open " + address)

        def found(page, error):
            if self.active is not step:
                return
            if error:
                return self.failed(step, str(error) if isinstance(error, CloudError) else "Wikipedia did not answer.")
            step.note = page["title"]
            if "page" not in self.parts and not page["named"]:
                # The quick way led to a list of matches instead of the article.
                if "host" in self.parts:
                    self.better = "Open " + page["url"]
                else:
                    self.launch(step, "Open " + page["url"])
            show(page["url"])
            self.job(
                lambda: self.digest(step, page["text"], page["title"] + " (Wikipedia)"),
                lambda result, problem: self.answer(step, result, problem),
            )

        self.parts, self.better = {"answer", "page"}, ""
        self.job(lambda: research.article(step.arg, get), found)
        QTimer.singleShot(700, lambda: show(research.link(step.arg)))  # a slow answer does not hold up the page

    def do_web(self, step):
        self.model.warm("read")
        self.parts = {"answer"}
        self.launch(step, "Search google for " + step.arg.rstrip("?"))

    def opened(self, step, status, summary):
        """The page of a research step is open, or could not be opened."""
        if step.kind == "wiki":
            if self.better:
                better, self.better = self.better, ""
                return self.launch(step, better)
            if self.parts:
                return  # still reading
            return self.end(step, "done" if status in ("done", "unverified") else "unsure", summary)
        if status not in ("done", "unverified"):
            return self.failed(step, summary)
        self.read(step, "Web search")

    def do_read(self, step):
        self.model.warm("read")
        self.parts = {"answer"}
        self.read(step, "")

    def read(self, step, source):
        """The text of the window in front, from the app itself."""
        own = self.own()

        def work():
            from ffdrive import uia, winutil as wu

            win = front_window(own)
            if not win or wu.protected_reason(win):
                raise CloudError("I can't read that window.", "protected")
            text, end = "", time.monotonic() + (4 if source else 1.5)
            while time.monotonic() < end:
                try:
                    now = uia.text(win)
                except (OSError, ValueError):
                    now = ""
                if len(now) > 200 and len(now) <= len(text) * 1.02:
                    break  # the page has stopped growing
                text = max(text, now, key=len)
                time.sleep(0.35)
            name = source or surroundings(own)[0]
            return self.digest(step, research.safe(text), name)

        self.job(work, lambda result, error: self.unread(step, result, error))

    def unread(self, step, result, error):
        if step.kind == "read" and getattr(error, "code", "") == "no_text" and self.active is step:
            # Pictures, PDFs and some apps have no text to hand over: look at the window instead.
            self.parts = set()
            return self.launch(
                step, f"Look at the window in front. Do not click or type anything. Answer: {step.said or step.arg}"
            )
        self.answer(step, result, error)

    def do_write(self, step):
        """A text of the model's own, made from the kept notes, as a new note."""
        self.model.warm("read")

        def then(result, error):
            if result:
                self.d.record_cloud_usage(result[1])
            if self.active is not step:
                return
            if error:
                return self.failed(step, str(error) if isinstance(error, CloudError) else "I could not write that.")
            self.type(step, "note", result[0])

        self.job(
            lambda: self.model.ask(
                research.COMPOSE,
                f'Task: {step.arg}\nThe user said: "{step.said}"\n--- notes ---\n{self.notes}\n--- end of notes ---',
                "read",
            ),
            then,
        )
