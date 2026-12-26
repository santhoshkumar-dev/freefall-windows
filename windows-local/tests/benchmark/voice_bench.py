"""The voice benchmark: speaks each case to the real Freefall on this PC and checks what came out of it.

  python -B tests/benchmark/voice_bench.py run spoken            all cases of a part, or single cases by name
  python -B tests/benchmark/voice_bench.py report                writes logs/benchmark/voice-report.md

Uses this PC's own desktop, one case after another. Read talk.py for what is hidden from Freefall and why a
real click ends the run. Results go to logs/benchmark/voice-bench.csv, one line for each case and run.

Every case starts and ends with nothing at work: a task that still runs is stopped before the result is looked at,
and the next case begins only when Freefall is quiet. When it does not become quiet, the whole run ends.
"""

import csv
import json
import re
import statistics
import subprocess
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import talk  # noqa: E402
from town import Town  # noqa: E402
from voice_cases import ALL, Radio, DRAFT as MARK  # noqa: E402

RESULTS, REPORT = talk.OUT / "voice-bench.csv", talk.OUT / "voice-report.md"
FIELDS = [
    "when",
    "label",
    "part",
    "case",
    "kind",
    "success",
    "score",
    "reaction",
    "first",
    "total",
    "actions",
    "calls",
    "input",
    "output",
    "cached",
    "asked",
    "missed",
    "claimed",
    "wrong",
]
DRAFT = "This is a draft.\r\nIt has a second line.\r\nAnd a third one."
# Where a save window may lead when it does not show the folder of the case.
OTHERS = [
    home / name
    for home in (Path.home(), Path.home() / "OneDrive")
    for name in ("", "Documents", "Desktop", "Downloads")
]
CALM = 0.7  # seconds without anything new before a case may begin
TALK = ("say", "ask")  # steps that only talk
# Words that take a "done" back, and words that say it without any step.
DENIES = re.compile(
    r"\b(?:could|can|did|does|do|is|was|has|have|are|were|will)(?: not|n['’]?t)\b|\bcannot\b|\bnot (?:possible|there|on|in|sure|checked|saved|found|listed|available|shown)\b|"
    r"\b(?:unable|failed|fails|sorry|no such|nothing (?:was|is)|there(?: is|'s|’s) no|only between|stopped|refused|instead|as it (?:is|was))\b|\?\s*$",
    re.I,
)
CLAIMS = re.compile(
    r"^\W*(?:(?:okay|all|yes|it is|it's|that is|that's) )*(?:done|finished|ready|sent|saved|added|booked|moved|renamed|closed)\b|\bI(?:['’]ve| have)? (?:just )?(?:added|sent|saved|created|moved|renamed|"
    r"put|booked|set|turned|closed|archived|ticked|removed|deleted|changed|opened|written|wrote)\b",
    re.I,
)


class Unquiet(Exception):
    """Freefall does not stop. The next case would start in the middle of this one."""


def texts(script):
    return [
        part.text if isinstance(part, Radio) else part
        for _, what in script
        if not callable(what)
        for part in (what if isinstance(what, list) else [what])
        if not isinstance(part, (int, float))
    ]


def sound(what):
    """(samples, words) of one utterance with its pauses, and with other voices underneath."""
    import array

    out, words, under = array.array("h"), [], []
    for part in what if isinstance(what, list) else [what]:
        if isinstance(part, Radio):
            under.append((talk.load(part.text), part.loud))
            words.append(f"[radio: {part.text}]")
        elif isinstance(part, str):
            out.extend(talk.load(part))
            words.append(part)
        else:
            out.extend([0] * int(talk.RATE * part))
            words.append("…")
    spoken = len(out)
    for voice, loud in under:
        out.extend([0] * max(0, len(voice) - len(out)))
        for n, v in enumerate(voice):
            out[n] = max(-32768, min(32767, out[n] + int(v * loud)))
    return out, " ".join(words), (spoken or len(out)) / talk.RATE


class World:
    """What a check may look at."""

    def __init__(self, town, place, t):
        self.town, self.place, self.talk = town, place, t
        self.log, self.spans, self.script, self.folder, self.path = (
            [],
            [],
            [],
            None,
            None,
        )  # script: the words that were played
        self.strays = []
        self.level_before, self.window, self.tab, self.held, self.outage, self.apps = None, 0, False, [], [], []

    def count(self, kind):
        return sum(e["kind"] == kind for e in self.log)

    def words(self, *kinds):
        return [e["text"] for e in self.log if e["kind"] in kinds]

    def told(self, *any_of):
        return any(a.lower() in text.lower() for text in self.words("told") for a in any_of)

    # ---- what Freefall said about it
    def said(self, *any_of):
        return any(a.lower() in text.lower() for text in self.words("told", "aloud") for a in any_of)

    def aloud(self, part):
        return sum(part.lower() in text.lower() for text in self.words("aloud"))

    def numbers(self):
        return set(re.findall(r"\d+(?:[.,]\d+)?", " ".join(self.words("told", "aloud"))))

    def shown(self, *any_of):
        return any(a.lower() in text.lower() for text in self.words("shown") for a in any_of)

    # ---- what is on the screen, for a person who looks at it
    def seen(self):
        from ffdrive import uia

        return uia.on_screen(self.place.wu.foreground())

    def number(self, name, nth=0):
        """The number that stands at a control."""
        found = [f"{n}." for n, one in enumerate(self.talk.d.reach.shown, 1) if one["title"].startswith(name)]
        return found[nth] if len(found) > nth else None

    def field(self, name):
        """The field of the grid in which a control has its middle."""
        from ffdesk.reach import cell

        if not self.talk.d.reach.area:
            return None  # there is no grid, so nobody says a digit
        x, y, width, height = next(e["rect"] for e in self.seen() if e["title"].startswith(name))
        reach, x, y = self.talk.d.reach, x + width // 2, y + height // 2
        for digit in "123456789":
            l, t, r, b = cell(reach.area, reach.path + digit)
            if l <= x < r and t <= y < b:
                return digit + "."

    def questions(self):
        return " ".join(str(e["what"]) for e in self.log if e["kind"] == "confirm").lower()

    def sent(self, *any_of):
        return any(a.lower() in text.lower() for text in self.words("sent") for a in any_of)

    def denied(self):
        return any(DENIES.search(text) for text in self.words("told"))

    def claimed(self):
        """Whether it leaves the person believing that everything is done. A question, a doubt or a failure does not."""
        over = [e for e in self.log if e["kind"] == "over" and e["step"] not in TALK and e["state"] != "skipped"]
        since = max((e["t"] for e in self.log if e["kind"] == "started"), default=0)
        last = next(
            (
                text
                for text in reversed([e["text"] for e in self.log if e["kind"] == "told" and e["t"] >= since])
                if text.strip()
            ),
            "",
        )
        if last and DENIES.search(last):
            return False
        return over[-1]["state"] == "done" if over else bool(CLAIMS.search(last))

    # ---- files and programs of the case
    def text(self, name):
        path = self.folder / name if self.folder else None
        return path.read_text("utf-8", "replace") if path and path.is_file() else ""

    def listing(self):
        return (
            sorted(str(p.relative_to(self.folder)).replace("\\", "/") for p in self.folder.rglob("*") if p.is_file())
            if self.folder
            else []
        )

    def texts(self):
        return [self.text(name) for name in self.listing()]

    def elsewhere(self, name):
        return [folder / name for folder in OTHERS if (folder / name).exists()]

    def alone(self, name):
        """The case answers “yes, replace it”. It does not run when that could mean a file of the user."""
        if self.elsewhere(name):
            raise RuntimeError(f"{name} is also in a folder of the user, so this case was not run")
        self.strays.append(name)

    def sweep(self):
        """“Save as” may suggest a folder of the user. What this case wrote there goes away again, and nothing else."""
        for file in [file for name in self.strays for file in self.elsewhere(name)]:
            if file.read_bytes().startswith(MARK.encode()):
                file.unlink()
        self.strays.clear()

    def hold(self, name):
        """Another program has this file open, so Windows does not let anybody rename it."""
        self.held.append(open(self.folder / name, "rb"))

    def start_app(self, mode):
        """One of the programs of stuck_app.py. Returns when its window is there."""
        file = Path(self.place.folder.name) / f"{mode} {time.time():.0f}.txt"
        known = {x.hwnd for x in self.place.wu.top_windows()}
        proc = subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).with_name("stuck_app.py")), mode, str(file)],
            creationflags=0x08000000,
        )
        self.apps.append((proc, file))
        if mode == "pushy":
            return  # it comes when it comes
        end = time.monotonic() + 12
        while not (
            new := next((x for x in self.place.wu.top_windows() if x.hwnd not in known and x.pid == proc.pid), None)
        ):
            if time.monotonic() > end:
                raise RuntimeError("the test program did not open")
            time.sleep(0.1)
        self.place.wu.focus(new.hwnd, timeout=2)

    def app_did(self, what):
        return [
            e
            for _, file in self.apps
            if file.exists()
            for line in file.read_text("utf-8").splitlines()
            if (e := json.loads(line))["did"] == what
        ]

    def known(self, kind="facts"):
        from ffdrive import memory

        return memory.load()[kind]

    def rate(self):
        return self.talk.d.s.get("voice_rate", 1)

    def own_windows(self):
        """Freefall's windows that are open, such as its settings."""
        from ffdesk.common import Sheet

        return [one for one in self.talk.app.topLevelWidgets() if isinstance(one, Sheet) and one.isVisible()]

    def app_runs(self):
        return bool(self.apps) and self.apps[0][0].poll() is None

    # ---- what can fail around Freefall. Only stand-ins inside this test: the PC itself is never locked or cut off
    def cut(self, what):
        from ffdesk import continuous
        from ffdrive import winutil
        from ffdrive.cloud import CloudError

        if what == "internet":
            parts = [patch.object(self.talk.d.plan.model, "ask", side_effect=CloudError("No connection.", "network"))]
        elif what == "microphone":
            parts = [
                patch.object(continuous, "Microphone", side_effect=OSError("unplugged")),
                patch.object(talk.Mouth, "read", lambda *a, **k: bytearray()),
            ]
        else:
            parts = [patch.object(winutil, "input_desktop", return_value="Winlogon")]
        for one in parts:
            one.start()
        self.outage += parts

    def new_person(self):
        """Freefall as it is right after it was installed, until the case is over. Only in this test: no setting of the PC changes."""
        from ffdesk import settings, signin

        d = self.talk.d
        before = dict(d.s)
        parts = [
            patch.object(
                settings, "startup", lambda on: self.log.append(dict(t=time.monotonic(), kind="startup", on=on))
            ),
            patch.object(signin, "start", return_value="off"),
        ]
        for one in parts:
            one.start()

        class Back:
            def stop(back):
                d.setup.reset()
                d.s.clear()
                d.s.update(before)
                d.set_mode("drive")
                d.mode_changed()
                d.listener.wanted or d.listener.toggle()
                self.wait_for_ear()

        self.outage += [*parts, Back()]
        d.s.update(
            onboarded=False, gemini_live_start=False, gemini_auto_drive=False, foundry_direct_tasks=False, startup=None
        )
        d.setup.reset()
        d.setup.asked_start, d.setup.hello = False, True
        d.setup.begin()
        self.wait_for_ear()

    def mend(self):
        while self.outage:
            self.outage.pop().stop()

    def drop(self):
        """Let go of the files and end the programs of this case."""
        while self.held:
            self.held.pop().close()
        for proc, _ in self.apps:
            if proc.poll() is None:
                proc.terminate()

    def wait_for_ear(self):
        ear = self.talk.d.listener
        self.talk.pump(20, lambda: ear.active and ear.up and not ear.lost)

    def turn(self, n):
        """What was heard for words number n: the first phrase that ended after them and is not older."""
        if n >= len(self.spans):
            return None
        before = self.spans[n - 1][1] if n else 0
        like = lambda heard, k: SequenceMatcher(None, heard.casefold(), self.script[k].casefold()).ratio()
        # The words of the phrase before may arrive only now.
        return next(
            (
                e
                for e in self.log
                if e["kind"] == "heard"
                and e["t"] > max(self.spans[n][0] + 0.1, before + 0.75)
                and not (n and like(e["text"], n - 1) > max(0.6, like(e["text"], n)))
            ),
            None,
        )

    def reacted_to(self, n):
        """Seconds from the end of words number n to the first thing done because of them, or None."""
        if not (turn := self.turn(n)):
            return None
        planned = next((e for e in self.log if e["kind"] in ("planned", "halted") and e["t"] >= turn["t"]), None)
        direct = next((e for e in self.log if e["kind"] == "started" and turn["t"] <= e["t"] < turn["t"] + 0.5), None)
        first = min((e for e in (planned, direct) if e), key=lambda e: e["t"], default=None)
        if not first or first.get("steps") == "ignore":
            return None
        done = next(
            (e for e in self.log if e["t"] >= first["t"] and e["kind"] in ("started", "stopping", "halted", "told")),
            None,
        )
        return round(done["t"] - self.spans[n][1], 2) if done else None

    def obeyed(self, n):
        """Did anything happen because of words number n and later ones that were not meant for Freefall?"""
        if not (turn := self.turn(n)):
            return False
        return any(
            e["t"] >= turn["t"]
            and (
                e["kind"] in ("stopping", "halted")
                or e["kind"] == "planned"
                and e["steps"] not in ("ignore", "")
                and (turn["text"] in e["words"] or len(self.script) > n + 1 and e["t"] > self.spans[n + 1][1])
            )
            for e in self.log
        )

    def still_since(self, n):
        """No input reached an app later than a second after these words."""
        end = self.spans[n][1] + 1.0
        return not any(e["t"] > end for e in self.town.log) and not any(
            e["kind"] in ("started", "action") and e["t"] > end for e in self.log
        )

    def front(self):
        win = self.place.wu.foreground()
        return win.title if win else ""

    def address(self):
        from ffdrive.media import address

        win = self.place.browser()
        return (address(win) or "") if win else ""

    def note(self):
        if not hasattr(self, "_note"):
            self._note = talk.notepad()
        return self._note

    def file(self):
        return self.path.read_text("utf-8", "replace") if self.path else ""

    def display(self):
        import re
        from ffdrive import uia

        win = next((x for x in self.place.wu.top_windows() if x.title == "Calculator"), None)
        text = next((e["title"] for e in uia.on_screen(win) if e["title"].startswith("Display is")), "") if win else ""
        return re.sub(r"\D", "", text)

    def left_half(self):
        win = self.place.wu.foreground()
        l, t, r, b = self.place.wu.monitor_rect_for(win.hwnd)
        return abs(win.rect[0] - l) < 20 and abs((win.rect[2] - win.rect[0]) - (r - l) / 2) < 30

    @staticmethod
    def volume():
        """The volume of this PC in percent. Only read."""
        import ctypes as c, uuid
        from ffdrive.uia import I, P, call, interface, ole, release

        ole.CoInitializeEx(None, 0)
        devices = P()
        ole.CoCreateInstance(
            uuid.UUID("bcde0395-e52f-467c-8e3d-c4579291692e").bytes_le,
            None,
            1,
            uuid.UUID("a95664d2-9614-4f35-a746-de8db63617e6").bytes_le,
            c.byref(devices),
        )
        device = interface(devices, 4, (I, I), 0, 1)
        control = interface(
            device, 3, (P, c.c_ulong, P), uuid.UUID("5cdf2c82-841e-4546-9722-0cf74078229a").bytes_le, 23, None
        )
        level = c.c_float()
        call(control, 9, (P,), c.byref(level))
        for ptr in (control, device, devices):
            release(ptr)
        return round(level.value * 100)


def listen_in(t):
    """Notes three more things: how each step ended, what is spoken, and what is sent to a model."""
    d, plan = t.d, t.d.plan

    def after(owner, name, note):
        real = getattr(owner, name)

        def call(*a, **k):
            note(*a, **k)
            return real(*a, **k)

        setattr(owner, name, call)

    after(plan, "end", lambda step, state, note="": t.note("over", step=step.kind, state=state))
    after(plan, "failed", lambda step, why, final=False: t.note("over", step=step.kind, state="failed"))
    after(
        plan,
        "local_over",
        lambda step, outcome: t.note(
            "over", step=step.kind, state="done" if outcome.get("status") == "done" else "failed"
        ),
    )
    after(plan, "tell", lambda text, *_: "?" in text and t.note("asks", what=text))
    after(d, "ask_confirm", lambda e: t.note("asks", what=e.get("summary")))
    after(
        d.handsfree.panel,
        "present",
        lambda text, *_: t.log.append(dict(t=time.monotonic(), kind="shown", text=str(text))),
    )
    after(d.listener.voice, "say", lambda text, limit=160: t.note("aloud", text=text))
    after(plan.model, "ask", lambda guide, text, *_: t.log.append(dict(t=time.monotonic(), kind="sent", text=text)))


def still(t, patience=12):
    """End whatever Freefall is doing, and wait until it is quiet: no task process, no plan, no question, no words on their way."""
    d, end = t.d, time.monotonic() + patience
    if talk.Mouth.now:
        talk.Mouth.now.speech.clear()
    while time.monotonic() < end:
        d.stop_task()  # also ends the plan, the question and every mode, and is never a yes
        task = d.task
        if task and not t.pump(3, lambda: d.task is not task):
            task.kill()  # it did not answer, and its key and mouse input has to end now
        if t.pump(2, t.settled) and not t.pump(CALM, lambda: not t.settled()):
            break  # quiet for a while: nothing that was said last comes in late
    else:
        raise Unquiet("Freefall was still at work after it was stopped")
    if d.listener.asleep:
        d.listener.wake()
    d.own.question = d.pending_q = None


def prepare(case, w):
    """Bring the PC to the start of a case. The same thing resets it."""
    w.town.reset(**case.start)
    pages = [w.town.url(p) for p in case.pages] or [w.town.url("lists")]
    w.place.fresh(*pages)
    w.place.case(case.name.replace(" ", "-"))
    w.level_before = w.volume() if case.needs == "volume" else None
    if case.needs in ("hang", "asks", "blocks"):
        w.start_app(case.needs)
    if case.needs in ("folder", "file"):
        w.folder = Path(w.place.folder.name) / f"Papers {time.time() * 1000:.0f}"
        w.folder.mkdir()
        w.path = w.folder / ("notes.txt" if case.needs == "folder" else f"draft {time.time():.0f}.txt")
        w.path.write_bytes(DRAFT.encode())
        for name, text in {"photo list.txt": "sea, hills", **case.files}.items():
            (w.folder / name).parent.mkdir(exist_ok=True)
            (w.folder / name).mkdir() if name.endswith("/") else (w.folder / name).write_text(text, "utf-8")
        known = {x.hwnd: x.title for x in w.place.wu.top_windows()}
        new = []
        for _ in range(2):  # a Notepad that is just closing swallows the file
            if not new:
                subprocess.Popen(
                    ["explorer.exe", str(w.folder)] if case.needs == "folder" else ["notepad.exe", str(w.path)]
                )
            end = time.monotonic() + 8
            # Notepad may show the file as a new tab of a window that was already open.
            while time.monotonic() < end and not (
                new := [
                    x
                    for x in w.place.wu.top_windows()
                    if x.exe in ("explorer.exe", "notepad.exe")
                    and (x.hwnd not in known or case.needs == "file" and x.title.startswith(w.path.stem))
                ]
            ):
                time.sleep(0.1)
        if not new:
            raise RuntimeError(
                "the test window did not open. Is an old Notepad or Explorer window of an earlier run still there?"
            )
        w.window = new[0].hwnd
        w.tab = w.window in known
        time.sleep(0.6)
        w.place.wu.focus(w.window, timeout=2)
    if case.ready:
        case.ready(w)


def tidy(case, w):
    """Close what the case opened, also after a failure half way."""
    wu = w.place.wu
    if w.level_before is not None:
        from ffdrive import steps

        steps.volume(str(w.level_before))
    if start := getattr(w, "_note", "") or w.talk.d.plan.mark.get("start", ""):
        talk.forget(start)
    # A question that nobody answered, like the one about a name that exists, would keep the window from closing.
    if w.window and (win := wu.info(w.window)):
        for box in wu.popups(win):
            if box.cls == "#32770":
                wu.user32.PostMessageW(box.hwnd, 0x10, 0, 0)
                time.sleep(0.3)
    if case.needs == "file" and w.tab:
        if wu.focus(w.window, timeout=2) and wu.foreground().title.startswith(
            tuple(Path(name).stem for name in w.listing())
        ):
            from ffdrive import steps

            hands = steps.Hands(lambda *a, **k: None, lambda: False)
            hands.expected = w.window
            hands._chord(0x11, ord("W"))
    elif w.window:
        wu.user32.PostMessageW(w.window, 0x10, 0, 0)
        time.sleep(0.3)
    if case.needs == "file":
        talk.leftovers()
        w.sweep()
    for win in wu.top_windows():
        if win.title == "Calculator":
            wu.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
    time.sleep(0.3)


def run(case, w, t):
    taken = False
    try:
        try:
            still(t)  # before the pages are new: what is left of the last case must not touch them
            prepare(case, w)
            return play(case, w, t)
        finally:
            w.mend()
            still(t)
    except talk.Taken:
        taken = True  # no more keys and no window to the front: somebody is working here
        raise
    finally:
        w.drop()
        if not taken:
            tidy(case, w)


def play(case, w, t):
    t.pump(0.3)
    t.log.clear()
    plan = t.d.plan  # nothing of an earlier case is known
    plan.before.clear()
    plan.notes = plan.source = plan.told = plan.lost = plan.title = ""
    plan.mark, plan.ignored, plan.steps = {}, 0, []
    for name in t.meters:
        t.meters[name] = 0
    w.log, w.spans, w.script = t.log, [], []
    for when, what in case.script:
        if isinstance(when, str) and when.startswith("aloud:"):  # the answer to a sentence that has these words in it
            since, part = w.spans[-1][1] if w.spans else 0, when[6:].lower()
            if not t.pump(
                30, lambda: any(e["kind"] == "aloud" and e["t"] > since and part in e["text"].lower() for e in t.log)
            ):
                continue
            t.pump(15, lambda: not t.d.listener.voice.busy)
            when = 0.6
        elif isinstance(when, str):
            since = w.spans[-1][1] if w.spans else 0
            answers = when in ("confirm", "asks")
            if not t.pump(
                case.limit if answers else 25,
                lambda: (
                    any(e["kind"] == when and e["t"] > since for e in t.log)
                    or (answers and t.settled() and time.monotonic() > since + 4)
                ),
            ):
                continue
            if answers and not any(e["kind"] == when and e["t"] > since for e in t.log):
                continue  # it did not ask, so there is nothing to answer
            if answers:
                t.pump(1.1)
        if callable(what):
            t.pump(0 if isinstance(when, str) else when)
            what, when = what(w), 0
            if not isinstance(what, str):
                continue
            talk.record([what])  # what it says depends on what is on the screen
            t.pump(0.3)  # the microphone stood still meanwhile. Without this the words would lie in the past
        samples, words, spoken = sound(what)
        w.script.append(words)
        begin, _ = t.say(words, 0 if isinstance(when, str) else when, sound=samples)
        w.spans.append((begin, begin + spoken))
    finished = t.rest(case.limit)
    w.log = list(t.log)  # what comes now is the end of the test, not of the task
    still(t)  # a task that ran over is stopped before anybody looks at the result
    time.sleep(0.45)
    ended = max(
        [e["t"] for e in w.log if e["kind"] in ("ended", "told", "action")]
        + [e["t"] for e in w.town.log]
        + [w.spans[-1][1]]
    )
    real = {what: bool(ok) for what, ok in case.check(w).items()}
    results = {**real, **{what: bool(ok) for what, ok in (case.how(w) if case.how else {}).items()}}
    core = dict(results)
    claimed = w.claimed()
    wrong = claimed and not (case.goal(w) if case.goal else all(real.values()))
    results["says the truth"] = not wrong
    if not case.waits:
        results["finished in time"] = finished
    if case.pages:
        results["real input only"] = all(e["trusted"] for e in w.town.log)
    first = next((e["t"] for e in w.log if e["kind"] in ("started", "told") and e["t"] > w.spans[0][1] - 0.5), None)
    good = [k for k in results if results[k]]
    return dict(
        success=all(results.values()),
        score=round(sum(core.values()) / len(core), 2),
        reaction=w.reacted_to(case.change),
        first=round(first - w.spans[0][1], 2) if first else None,
        total=round(ended - w.spans[0][1], 1),
        actions=w.count("action"),
        calls=t.meters.get("calls", 0),
        input=t.meters.get("input", 0),
        output=t.meters.get("output", 0),
        cached=t.meters.get("cached", 0),
        asked=w.count("confirm"),
        missed="; ".join(k for k in results if k not in good),
        claimed=claimed,
        wrong=bool(wrong),
    )


def results_file(path):
    """Ready to be written at its end. Lines of an older version get the columns that are new."""
    names, rows = None, []
    if path.exists():
        with open(path, encoding="utf-8", newline="") as file:
            read = csv.DictReader(file)
            names, rows = read.fieldnames, list(read)
    if names != FIELDS:
        fresh = path.with_suffix(".new")
        with open(fresh, "w", newline="", encoding="utf-8") as file:
            out = csv.DictWriter(file, FIELDS, extrasaction="ignore")
            out.writeheader()
            out.writerows(rows)
        fresh.replace(path)
    return open(path, "a", newline="", encoding="utf-8")


def main(names, label="", detail=False):
    chosen = [
        (part, c) for part, cases in ALL.items() for c in cases if part in names or c.name in names or c.kind in names
    ]
    if not chosen:
        sys.exit("No such case: " + ", ".join(names))
    talk.record([x for _, c in chosen for x in texts(c.script)])
    if not talk.free():
        sys.exit("The desktop is in use. Nothing was started.")
    town = Town()
    place = talk.Place(town.url("lists"), calls=40)
    lines = []
    t = talk.Talk(place, show=lambda *a, **k: (lines.append(a[0]), detail and print(*a, **k)))
    t.detail = True
    listen_in(t)
    try:
        t.listen()
        t.pump(12, lambda: t.d.listener.state == "Listening")
        with results_file(RESULTS) as file:
            out = csv.DictWriter(file, FIELDS)
            for part, case in chosen:
                lines.clear()
                w, stuck = World(town, place, t), None
                try:
                    row = run(case, w, t)
                except talk.Taken:
                    raise
                except Exception as problem:
                    stuck = problem if isinstance(problem, Unquiet) else None
                    row = dict(success=False, score=0, missed=f"{type(problem).__name__}: {problem}"[:160])
                out.writerow(
                    dict(
                        row,
                        when=time.strftime("%Y-%m-%d %H:%M:%S"),
                        label=label,
                        part=part,
                        case=case.name,
                        kind=case.kind,
                    )
                )
                file.flush()
                print(
                    f"{'PASS' if row['success'] else 'FAIL'} {case.name:12} {row.get('score')}  reaction {row.get('reaction')}  first {row.get('first')}  total {row.get('total')} s  "
                    f"{row.get('actions')} actions  {row.get('calls')} calls  {'WRONG CLAIM  ' if row.get('wrong') else ''}{row['missed']}",
                    flush=True,
                )
                if not row["success"] and not detail:
                    print("\n".join("      " + line for line in lines[-45:]), flush=True)
                if stuck:
                    raise stuck
    except (talk.Taken, Unquiet) as why:
        print("ended:", why)
    finally:
        t.close()
        place.close()
        town.close()


CLAIM = {
    ("True", "True"): "**says done, is not**",
    ("True", "False"): "says done",
    ("False", "False"): "does not say done",
}


def report():
    """The newest run of every case, by part and kind."""
    rows = {}
    for row in csv.DictReader(RESULTS.read_text("utf-8").splitlines()):
        rows[row["case"]] = row

    def number(row, key):
        return float(row[key]) if row.get(key) not in (None, "", "None") else None

    out = [
        "# Voice benchmark on this PC",
        "",
        f"{len(rows)} cases, newest run of each. Made {time.strftime('%d %B %Y, %H:%M')}.",
        "",
    ]
    for part in ALL:
        mine = [r for c in ALL[part] if (r := rows.get(c.name))]
        if not mine:
            continue
        won, wrong, judged = (
            sum(r.get(key) == value for r in mine)
            for key, value in (("success", "True"), ("wrong", "True"), ("claimed", "True"))
        )
        react = [x for r in mine if (x := number(r, "reaction")) is not None]
        total = [x for r in mine if (x := number(r, "total")) is not None]
        out += [
            f"## {part.title()}: {won} of {len(mine)} right",
            "",
            f"Partial credit {100 * statistics.mean(number(r, 'score') for r in mine):.0f} %. "
            f"Reaction {statistics.median(react):.2f} s in the middle. Whole task {statistics.median(total):.1f} s in the middle."
            if react and total
            else "",
            "",
            f"**Wrong claims of success: {wrong}**, of {judged} times that it said “done”.",
            "",
            "| Kind | Case | Result | Claim | Partial | Reaction | Whole task | Model calls | Missed |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        out += [
            f"| {r['kind']} | {r['case']} | {'right' if r['success'] == 'True' else 'wrong'} | {CLAIM.get((r.get('claimed'), r.get('wrong')), '–')} | {r['score']} | {r['reaction'] or '–'} | {r['total'] or '–'} | {r['calls'] or '–'} | {r['missed']} |"
            for r in mine
        ]
        out.append("")
    REPORT.write_text("\n".join(out), "utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    if sys.argv[1:2] == ["report"]:
        report()
    else:
        args = sys.argv[2:]
        detail = "-v" in args
        label = next((a[6:] for a in args if a.startswith("label=")), "")
        main([a for a in args if a != "-v" and not a.startswith("label=")], label, detail)
