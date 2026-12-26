"""Talks to the real Freefall the way a person does: speech goes in where the microphone would be.

Everything after that is the shipped app: the listener and its Live connection, the plan, the task process,
the real mouse and keyboard on this PC. Nothing here helps Freefall with a task or tells it an answer.

The windows that were open before are hidden from Freefall, and web pages open in a guest profile of their own,
so no personal page, chat or account can be seen or touched. A real click or key press ends the run at once.
"""

import array
import ctypes
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import threading
import time
import wave
from ctypes import wintypes as w
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "logs" / "benchmark"
SPEECH, LEDGER = OUT / "speech", OUT / "ledger-talk.jsonl"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
RATE = 16000

SPEAK = r"""param([string]$list)
Add-Type -AssemblyName System.Speech
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$names = @($voice.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'en-*' } | ForEach-Object { $_.VoiceInfo.Name })
foreach ($line in Get-Content -Encoding utf8 $list) {
  $part = $line.Split('|', 4)
  $voice.SelectVoice($names[[int]$part[1] % $names.Count]); $voice.Rate = [int]$part[2]
  $voice.SetOutputToWaveFile($part[0], $format); $voice.Speak($part[3]); $voice.SetOutputToNull()
}
"""


def record(texts):
    """Speech for every text, with the voices of Windows. Each is made once and kept."""
    SPEECH.mkdir(parents=True, exist_ok=True)
    lines = []
    for text in dict.fromkeys(texts):
        path = place(text)
        if not path.exists():
            mark = int(hashlib.sha1(text.encode()).hexdigest(), 16)
            lines.append(f"{path}|{mark % 7}|{mark // 7 % 3}|{text}")
    if lines:
        script, todo = SPEECH / "speak.ps1", SPEECH / "todo.txt"
        script.write_text(SPEAK, "utf-8-sig")
        todo.write_text("\n".join(lines), "utf-8-sig")
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(todo)],
            check=True,
            timeout=120,
        )
        todo.unlink()


def place(text):
    return SPEECH / (hashlib.sha1(text.encode()).hexdigest()[:16] + ".wav")


def load(text):
    """(samples, where the voice ends) without the silence around it."""
    with wave.open(str(place(text))) as file:
        sound = array.array("h", file.readframes(file.getnframes()))
    loud = [i for i in range(0, len(sound), 80) if max(map(abs, sound[i : i + 80])) > 350]
    return sound[max(0, loud[0] - 800) : loud[-1] + 400]


class Mouth:
    """Stands where the microphone was. Quiet room noise, and speech when there is something to say."""

    now = None

    def __init__(self):
        Mouth.now, self.began, self.given, self.speech = self, time.monotonic(), 0, []
        seed = 7
        self.room = array.array("h")
        for _ in range(RATE):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            self.room.append((seed >> 16) % 9 - 4)

    def say(self, sound, after=0.0):
        """Queue speech. Returns when it starts and ends on the clock."""
        here = max(self.given, self.speech[-1][0] + len(self.speech[-1][1]) if self.speech else 0)
        first = here + int((after + 0.05) * RATE)
        self.speech.append((first, sound))
        return self.began + first / RATE, self.began + (first + len(sound)) / RATE

    def read(self, last=False):
        due = int((time.monotonic() - self.began) * RATE) // 1600 * 1600
        out = array.array("h", (self.room[n % RATE] for n in range(self.given, due)))
        for first, sound in self.speech:
            a, b = max(first, self.given), min(first + len(sound), due)
            if a < b:
                out[a - self.given : b - self.given] = sound[a - first : b - first]
        self.speech = [s for s in self.speech if s[0] + len(s[1]) > due]
        self.given = due
        return bytearray(out.tobytes())

    def close(self):
        pass


class Person(threading.Thread):
    """Notices real clicks and keys, never which ones. The PC belongs to whoever sits in front of it."""

    def __init__(self):
        super().__init__(daemon=True)
        self.here = False
        self.start()

    def run(self):
        user = ctypes.WinDLL("user32")
        call = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, w.WPARAM, w.LPARAM)
        user.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, w.WPARAM, w.LPARAM]
        user.SetWindowsHookExW.restype, user.SetWindowsHookExW.argtypes = (
            ctypes.c_void_p,
            [ctypes.c_int, call, ctypes.c_void_p, w.DWORD],
        )

        def watch(messages, place, injected):
            def seen(code, message, data):
                if (
                    code >= 0
                    and message in messages
                    and not ctypes.c_uint32.from_address(data + place).value & injected
                ):
                    self.here = True
                return user.CallNextHookEx(None, code, message, data)

            return call(seen)

        self.keep = watch((0x201, 0x204, 0x20A), 12, 3), watch((0x100, 0x104), 8, 0x10)
        user.SetWindowsHookExW(14, self.keep[0], None, 0)
        user.SetWindowsHookExW(13, self.keep[1], None, 0)
        message = w.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            pass


def idle():
    """Seconds since the last input on this PC."""

    class Last(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]

    last = Last(8, 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
    return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000


def free(quiet=12, wait=45):
    """True once the desktop is unlocked and nobody has touched it for a while."""
    from ffdrive import winutil

    end = time.monotonic() + wait
    while time.monotonic() < end:
        if winutil.input_desktop() == "Default" and idle() >= quiet:
            return True
        time.sleep(0.5)
    return False


class Taken(Exception):
    """Somebody is using the PC."""


def leftovers():
    """Close Notepad windows of earlier tests. One with any other tab in it stays as it is: it belongs to the person."""
    from ffdrive import uia, winutil

    for win in winutil.windows_of("notepad.exe"):
        tabs = [e["title"] for e in uia.on_screen(win) if e["kind"] == 50019]  # TabItem
        if tabs and all(re.match(r"draft \d{10}\.txt\. Unmodified", tab) for tab in tabs):
            winutil.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
            time.sleep(0.5)


class Place:
    """Where the tests happen: a guest browser of its own, with every window of the person out of sight."""

    def __init__(self, url="about:blank", calls=12):
        from ffdrive import bench, winutil

        self.wu, self.calls = winutil, calls
        leftovers()
        self.hidden = [x.hwnd for x in winutil.top_windows()]
        winutil.HIDDEN.update(self.hidden)
        self.folder = tempfile.TemporaryDirectory(prefix="fftalk-", ignore_cleanup_errors=True)
        self.args = [
            f"--user-data-dir={self.folder.name}\\edge",
            "--guest",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-sync",
        ]
        self.config = Path(self.folder.name) / "active.json"
        if not LEDGER.exists():
            bench.Ledger.create(LEDGER, 0, "spoken tests with the person's own Foundry model")
        self.start(url)

    def start(self, url="about:blank"):
        self.edge = subprocess.Popen([EDGE, *self.args, "--window-position=140,40", "--window-size=1380,900", url])
        self.case("start")
        end = time.monotonic() + 15
        while not (win := self.browser()) and time.monotonic() < end:
            time.sleep(0.1)
        if not win:
            raise RuntimeError("the test browser did not open")
        time.sleep(1.2)
        self.wu.focus(win.hwnd, timeout=2)

    def alive(self):
        """The browser ends when its last window is closed, also by a mistake in a case. The next case gets a new one."""
        if self.edge.poll() is not None:
            name = json.loads(self.config.read_text("utf-8"))["case"]
            self.start()
            self.case(name)

    def case(self, name):
        """What the task process may use from now on."""
        provider = json.loads((ROOT / "desk-settings.json").read_text("utf-8-sig")).get("cloud_provider", "gemini")
        self.config.write_text(
            json.dumps(
                dict(
                    lane="product",
                    ledger=str(LEDGER),
                    run=f"{name}-{time.time():.0f}",
                    case=name,
                    seed=0,
                    repeat=0,
                    session="talk",
                    max_calls=self.calls,
                    provider=provider,
                    pids=[self.edge.pid],
                    titles=["Edge"],
                    hidden=self.hidden,
                    edge_args=self.args,
                )
            ),
            "utf-8",
        )

    def browser(self):
        return next((x for x in self.wu.windows_of("msedge.exe") if x.pid == self.edge.pid), None)

    def fresh(self, *urls):
        """A new browser window with these pages, the first one in front. The one before is closed."""
        self.alive()
        old = [x for x in self.wu.windows_of("msedge.exe") if x.pid == self.edge.pid]
        subprocess.run(
            [EDGE, *self.args, "--new-window", "--window-position=140,40", "--window-size=1380,900", *urls], timeout=20
        )
        end = time.monotonic() + 8
        while not (
            new := [
                x
                for x in self.wu.windows_of("msedge.exe")
                if x.pid == self.edge.pid and x.hwnd not in {o.hwnd for o in old}
            ]
        ):
            if time.monotonic() > end:
                raise RuntimeError("the test pages did not open")
            time.sleep(0.05)
        for win in old:
            self.wu.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
        steady, end = 0, time.monotonic() + 6
        while steady < 6 and time.monotonic() < end:  # Windows picks another window when one closes
            front = self.wu.user32.GetForegroundWindow() == new[0].hwnd
            steady = steady + 1 if front else 0
            front or self.wu.focus(new[0].hwnd, timeout=1)
            time.sleep(0.1)

    def show(self, *urls):
        """Open pages in the test browser, as the person would have had them open."""
        self.alive()
        for url in urls:
            subprocess.run([EDGE, *self.args, url], timeout=20)
            time.sleep(1.0)
        if win := self.browser():
            self.wu.focus(win.hwnd, timeout=2)

    def close(self):
        """Close what the tests opened. The person's windows were never touched."""
        for win in self.wu.top_windows():
            if win.pid == self.edge.pid or win.title == "Calculator" or win.exe == "mspaint.exe":
                self.wu.user32.PostMessageW(win.hwnd, 0x10, 0, 0)
        try:
            self.edge.wait(6)
        except subprocess.TimeoutExpired:
            self.edge.terminate()
        self.wu.HIDDEN.clear()
        self.folder.cleanup()


class Talk:
    """One Freefall with a voice in front of it."""

    def __init__(self, place, show=print, dry=False):
        """`dry`: nothing touches the desktop and nothing is shown. Each task only reports that it is done."""
        from unittest.mock import patch

        ui = runpy.run_path(str(ROOT / "FreefallDesk.pyw"))
        from PySide6.QtWidgets import QApplication, QSystemTrayIcon
        from ffdesk import continuous

        self.app = QApplication.instance() or QApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.guard = ui["Guard"](self.app)
        self.app.installEventFilter(self.guard)
        theme = ui["Theme"]()
        ui["Desk"].save = lambda desk: None  # the settings of this PC are used, never changed
        from ffdrive import memory

        memory.FOLDER = (
            Path(place.folder.name) if hasattr(place, "folder") else Path(tempfile.mkdtemp(prefix="fftalk-"))
        )  # nor what the person had it remember
        memory.FILE, memory.WORDS = memory.FOLDER / "memory.json", memory.FOLDER / "words.txt"
        from ffdrive import vault

        vault.PATH = memory.FOLDER / "logins.bin"  # nor the logins, here and in the task processes
        os.environ["FFBENCH_LOGINS"] = str(vault.PATH)
        self.d = d = ui["Desk"](theme, QSystemTrayIcon(ui["icon"](theme)))
        d.set_mode("drive")
        d.mode_changed()
        self.place, self.show, self.log, self.began = place, show, [], time.monotonic()
        self.dry, self.detail = dry, False
        self.person = type("Nobody", (), dict(here=False)) if dry else Person()
        if dry:
            from PySide6.QtCore import QTimer

            for owner, name in ((d.pill, "show"), (d.handsfree.panel, "present")):
                patch.object(owner, name).start()

            def pretend(text, mode, **k):
                class Task:
                    stdin = property(lambda own: own)

                    def write(own, line):
                        '"stop"' in line and QTimer.singleShot(20, own.end)

                    def flush(own):
                        pass

                    def poll(own):
                        return None if d.task is own else 0

                    def kill(own):
                        own.end()

                    def end(own, status="stopped"):
                        if d.task is own:
                            d.on_event(dict(ev="result", status=status, summary="Done.", generation=d.generation))
                            d.on_task_done(0)

                d.task, d.task_kind, d.outcome, d.escaped, d.taken = Task(), mode, None, False, False
                QTimer.singleShot(400, lambda task=d.task: task.end("done"))

            d.run_host = pretend
        patch.object(continuous, "Microphone", Mouth).start()
        if not dry:
            d.keep_spare = True  # as in the app: the next task process is loaded ahead of time
            d.ready_host()
        self.watch(dry)
        self.meters = dict(calls=0)
        from PySide6.QtCore import QTimer

        self.pumped = time.monotonic()
        self.nested = QTimer(d, interval=1000, timeout=self.unblock)
        self.nested.start()

    # ---- what happened, with times
    def note(self, kind, **fields):
        self.log.append(dict(t=time.monotonic(), kind=kind, **fields))
        if self.show:
            self.show(
                f"{time.monotonic() - self.began:7.2f}  {kind:8} "
                + "  ".join(str(v)[:150].replace("\n", " / ") for v in fields.values()),
                flush=True,
            )

    def watch(self, dry=False):
        d, plan, voice = self.d, self.d.plan, self.d.listener.voice

        def before(owner, name, note):
            real = getattr(owner, name)

            def call(*a, **k):
                note(*a, **k)
                return real(*a, **k)

            setattr(owner, name, call)

        self.hearing = []  # (time, event) of the listener, to see where a phrase got lost
        before(
            d.listener,
            "handle",
            lambda e: (
                e["event"] in ("usage", "partial")
                or self.hearing.append((time.monotonic(), e["event"], e.get("text", "")))
            ),
        )
        before(d.listener, "status", lambda text: self.hearing.append((time.monotonic(), "status", text)))
        before(plan, "hear", lambda text, spoken=False: self.note("heard", text=text))
        before(plan, "tell", lambda text, *_: self.note("told", text=text))
        before(
            plan,
            "apply",
            lambda reply, words, problem="": self.note(
                "planned",
                words=words,
                steps=" | ".join(
                    [name for name in ("drop", "first", "wait", "ignore") if getattr(reply, name)]
                    + [f"{s.kind} {s.arg}" for s in reply.steps]
                ),
            ),
        )
        before(plan, "end", lambda step, state, note="": self.note("ended", step=step.label, state=state, note=note))
        before(plan, "failed", lambda step, why, final=False: self.note("failed", step=step.label, why=why))
        before(
            d,
            "run_host",
            lambda text, mode, **k: self.note("started", what=text or f"{k['step']['kind']} {k['step']['arg']}"),
        )
        real = d.run_host

        def run_host(*a, **k):
            # Only the task process knows it is a test. It may use the test windows and nothing else.
            if dry:
                return real(*a, **k)
            os.environ["FFBENCH_CONFIG"] = str(self.place.config)
            try:
                return real(*a, **k)
            finally:
                del os.environ["FFBENCH_CONFIG"]

        d.run_host = run_host
        before(d, "stop_task", lambda *a, **k: self.note("stopping"))
        before(plan, "stop", lambda: self.note("halted"))
        before(d, "ask_confirm", lambda e: self.note("confirm", what=e.get("summary")))
        before(d, "record_cloud_usage", self.count)
        asked = plan.model.ask

        def ask(guide, text, use="plan", *more):
            began, first = time.monotonic(), []
            if self.detail and len(more) > 3 and more[3]:
                hear = more[3]
                more = (
                    *more[:3],
                    lambda said: (first or first.append(time.monotonic() - began), hear(said)),
                    *more[4:],
                )
            answer = asked(guide, text, use, *more)
            if self.detail:
                self.log.append(dict(t=time.monotonic(), kind="model", took=time.monotonic() - began))
                self.show(
                    f"{time.monotonic() - self.began:7.2f}  model    {time.monotonic() - began:.2f} s, first words after {first[0] if first else 0:.2f} s, {answer[1]}",
                    flush=True,
                )
            if use == "act":
                self.log.append(dict(t=time.monotonic(), kind="orders", text=answer[0], asked=text))
                if self.detail:
                    self.show(
                        f"{time.monotonic() - self.began:7.2f}  orders   "
                        + answer[0].strip().replace("\n", " / ")[:300],
                        flush=True,
                    )
            return answer

        plan.model.ask = ask
        voice.start = voice.hush = lambda: None
        voice.say = lambda text, limit=160: None  # quiet: what it would say is noted as "told"
        d.bus.line.connect(self.event)

    def count(self, meters):
        for name, value in meters.items():
            self.meters[name] = self.meters.get(name, 0) + value
        self.meters["calls"] += bool(meters.get("input"))

    def event(self, e):
        if e.get("generation") != self.d.generation:
            return
        if e.get("ev") == "action":
            self.note("action", line=e.get("line"), status=e.get("status"))
        elif e.get("ev") == "result":
            self.note("result", status=e.get("status"), summary=e.get("summary"))
        elif e.get("ev") == "log":
            self.note("log", msg=e.get("msg"))
        elif e.get("ev") == "trace" and self.detail:
            self.note(
                "trace", what=" ".join(f"{k}={v}" for k, v in e.items() if k not in ("ev", "t", "generation", "seq"))
            )
        elif e.get("ev") == "ask" and self.detail:
            self.note(
                "asks",
                what=f"{e.get('use')} {len(e.get('text') or '')} letters, picture {'yes' if e.get('image') else 'no'}, {e.get('effort')}",
            )
        elif e.get("ev") == "failure":
            self.note("failure", what=e.get("failure"), path=e.get("path"))

    # ---- what a person does
    def unblock(self):
        """A window of Freefall that waits for an answer runs in here, and the script of the case stands still. Not for ever, and not
        when a person is at the PC."""
        if self.person.here or time.monotonic() - self.pumped > 45:
            if window := self.app.activeModalWidget():
                self.note("stuck", window=window.windowTitle())
                window.done(0)

    def pump(self, seconds=0.0, until=None):
        end = time.monotonic() + seconds
        while True:
            self.pumped = time.monotonic()
            self.app.processEvents()
            if self.person.here:
                self.d.emergency_stop()
                raise Taken("somebody is using the PC")
            if until and until():
                return True
            if time.monotonic() >= end:
                return until is None
            time.sleep(0.004)

    def listen(self):
        """Turn the microphone on, as with Ctrl+Alt+J."""
        self.d.listener.toggle()
        if not self.d.listener.active:
            raise RuntimeError("Listening did not start: " + str(self.d.result))

    def say(self, text, after=0.0, wait=True, sound=None):
        """Speak. Returns (start, end) on the clock."""
        if sound is None:
            record([text])
        span = Mouth.now.say(sound or load(text), after)
        self.note("say", text=text)
        if wait:
            self.pump(span[1] - time.monotonic())
        return span

    def settled(self):
        """Nothing is running, planned, or still being heard."""
        plan, ear = self.d.plan, self.d.listener
        return (
            plan.over
            and not plan.busy
            and not self.d.task
            and not ear.talking
            and not ear.writing
            and "onnecting" not in ear.state
            and not (ear.sound and ear.active)
        )

    def rest(self, seconds=60, quiet=1.2):
        """Wait until Freefall has finished. False when it has not after `seconds`."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if not self.pump(end - time.monotonic(), self.settled):
                return False
            since = time.monotonic()
            self.pump(quiet, lambda: not self.settled())
            if self.settled() and time.monotonic() - since >= quiet - 0.05:
                return True
        return False

    def close(self):
        self.d.listener.end()
        self.d.plan.halt()
        if self.d.task:
            self.d.stop_task()
            self.pump(2, lambda: not self.d.task)
        self.d.keep_spare = False
        if self.d.spare:
            self.d.spare.kill()
        self.d.pill.hide()
        if agent := getattr(self.d.plan, "agent", None):
            agent.close()
        self.d.overlay.shutdown()
        self.pump(0.1)


def notepad():
    """The text of the note in front, or of the Notepad window used last."""
    from ffdrive import steps, uia, winutil

    win = winutil.foreground()
    if not win or win.exe != "notepad.exe":
        win = winutil.last_used(winutil.windows_of("notepad.exe"))
        if not win or not winutil.focus(win.hwnd, timeout=2):
            return ""
        time.sleep(0.2)
    now = uia.focused_text(winutil.info(win.hwnd))
    return steps.plain(now[1]) if now else ""


def forget(start):
    """Remove the note that a test wrote: only a page that begins with exactly this text."""
    from ffdrive import steps, uia, winutil

    if not start or not notepad().startswith(steps.plain(start)[:40]):
        return False
    win = winutil.foreground()
    hands = steps.Hands(lambda *a, **k: None, lambda: False)
    hands.expected = win.hwnd
    hands._chord(0x11, ord("A"))
    time.sleep(0.1)
    winutil.key_tap(0x2E)
    time.sleep(0.2)
    now = uia.focused_text(winutil.info(win.hwnd))
    if now and not now[1].strip():
        hands._chord(0x11, ord("W"))  # an empty page closes without a question
        time.sleep(0.3)
        return True
    return False
