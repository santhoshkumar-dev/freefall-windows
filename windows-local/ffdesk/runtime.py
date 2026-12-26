"""What runs behind Freefall: its settings, the process that does a task, and what may go to the provider."""

from __future__ import annotations

import ctypes
import json
import os
import queue
import subprocess as sp
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "app/brain/python/Lib/site-packages"))
os.chdir(ROOT)
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

BRAIN_PY = ROOT / "app" / "brain" / "python" / "python.exe"
SETTINGS_FILE = ROOT / "desk-settings.json"
NOWIN = sp.CREATE_NO_WINDOW
user32 = ctypes.windll.user32

DEFAULTS = {
    "cloud_mode": "Cloud",
    "cloud_provider": "openai",
    "cloud_models": {},  # who thinks, see plans.py. It gets nothing before the user has agreed
    "look": "system",  # of the windows: "light", "dark", or as Windows is
    "mode": "drive",
    "takeover": "pause",
    "strict": True,
    "redact_typing": False,
    "activity_log": True,
    "max_turns": 14,
    "seconds": 240,
    "router": True,
    "voice_replies": False,  # answers are read, not heard
    "colors": "lavender",  # the colour set, see colours.py
    "ask_first": False,  # a question before everything that sends, pays or deletes. Off: what the user asked for is done at once
    "computer_tool": True,  # the model may also answer with its own computer tool. What it does with that goes through the same checks
    "open_line": True,  # questions go over a line that stays open, and the answer comes word by word. False: one HTTPS request for each
    "speech": "en",  # the language that the ear on this PC writes down, by its code in ffdrive/tongues.py. All of them also understand English in between
    "rest_after": 3,  # minutes without a request after which only the name of Freefall counts, when a server listens. 0: never
    "day_limit": 0,  # credits a day (each is worth 10 paise), after which only the name of Freefall counts. 0: no limit
    "speech_auto": True,  # Sarvam finds out by itself which language is spoken. "speech" counts for everything else that listens
    "ear_server": "",  # the address of a speech server (server/ear.py), "sarvam" for the paid service (ffdrive/sarvam_ear.py), or "freefall" for the same with the credits of the plan, for a PC without a speech model. Its key is kept in Windows
    "ear_far": False,  # True: it listens there although this PC has the model
    "answers_in": "",  # how Freefall writes its answers, see ffdrive/styles.py: "" as they speak, "en" English, "ta" Tamil, "ta-latn" Tanglish
    "types_in": "",  # the same for what it types for them to others: messages, replies, comments
    "tone": "",  # how it talks to the user: "" as usual, "friendly", "professional", "short", "playful", or "own:" and their own words
    "called": "",  # another name that it listens to, such as "Ada". "Freefall" always works, see ffdrive/called.py
    "reflexes": True,  # for what is quick the model writes a small program, and this PC runs it at the speed of the screen
    "clean_sound": True,  # while this PC plays something, its sound is taken out of what the microphone hears
    "head_start": True,  # “open YouTube and …”: it is opened while the rest of the sentence is still being said
    "reader": "",  # another model on Microsoft Foundry that reads long pages there, such as a cheaper one. "": the same one does it
    "picture_always": False,  # the picture of the window goes along when the list of its controls says too little, or the model asks for it. True: each time
    "eyes": True,  # the AI sees the screen and decides what is meant. False: the planner that knows words only, and its fixed rules
}


from .common import icon  # noqa: E402


def record_lost_result(pid, mode, code, stopped, folder=None):
    """The host died without a result. Close its run log so the run is never left open-ended."""
    from ffdrive import bench

    try:
        campaign = bench.load()
    except bench.BenchError:
        campaign = None
    folder = folder or (campaign.logs if campaign and campaign.logs else ROOT / "logs" / "runs")
    logs = sorted(folder.glob(f"*-{pid}-{mode}.jsonl"), key=lambda path: path.stat().st_mtime)
    if logs:
        with logs[-1].open("a", encoding="utf-8") as out:
            out.write(
                json.dumps(
                    dict(
                        ev="result",
                        t=round(time.time(), 3),
                        task_id=pid,
                        source="watchdog",
                        status="stopped" if stopped else "incomplete",
                        reason="host_exit",
                        path=str(code),
                        summary="No result was reported",
                    )
                )
                + "\n"
            )


def load_settings() -> dict:
    """The saved settings, or the last good ones when that file is broken."""
    for file in (SETTINGS_FILE, SETTINGS_FILE.with_suffix(".bak")):
        try:
            return {**DEFAULTS, **json.loads(file.read_text("utf-8-sig")), "cloud_mode": "Cloud"}
        except Exception:
            pass
    return dict(DEFAULTS)


CLOSE = {
    "close",
    "close it",
    "close this",
    "close that",
    "close the window",
    "close this window",
    "close the dialog",
    "leave",
    "leave it",
    "exit",
    "go back",
    "back",
    "done",
    "im done",
    "finished",
}


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, cb):
        super().__init__()
        self.cb = cb

    def nativeEventFilter(self, etype, message):
        if etype == b"windows_generic_MSG" or etype == "windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312:  # WM_HOTKEY
                self.cb(int(msg.wParam))
                return True, 0
        return False, 0


class Bus(QObject):
    line = Signal(dict)
    task_done = Signal(int)
    cloud_done = Signal(object, int, object, object)


class Runtime(QWidget):
    """Never shown itself: the blossom, its field and the captions are all that can be seen."""

    def __init__(self, theme, tray, preview=False):
        super().__init__(None, Qt.Tool)
        self.theme, self.tray, self.preview = theme, tray, preview
        self.s = load_settings()
        self.theme.wear(self.s.get("colors"))
        self.theme.choose(self.s.get("look"))
        self.setWindowTitle("Freefall")
        self.setWindowIcon(icon(self.theme))
        self.bus = Bus()
        self.generation = 0
        self.task = None  # the process that does the current task
        self.task_kind = ""
        self.cloud_usage = {}
        self.drive_ok = False  # Drive authorised for this session
        from .handsfree import Session

        self.handsfree = Session(self)  # its panel: the captions
        from .continuous import Continuous
        from .own import Own
        from .journal import Journal

        self.journal = Journal(self)  # what Freefall does, in a file on this PC
        self.listener = Continuous(self)
        self.own = Own(self)
        from .dictation import Dictation
        from .reach import Reach
        from .remember import Remember
        from .setup import Setup

        self.setup = Setup(self)  # the first start by voice while `on`, and the phrases for settings
        self.reach = Reach(self)
        self.writer = Dictation(self)
        from .account import Account

        self.account = Account(self)  # credits, payments and promo codes, and what was used
        self.ears = [
            self.own,
            self.setup,
            self.account,
            Remember(self),
            self.writer,
            self.reach,
        ]  # who gets a phrase before the plan does, in this order: see `mine`
        from .private import Private

        self.private = Private(self)  # takes phrases that must be shown, kept and sent nowhere: passwords, codes
        self.ears.insert(1, self.private)
        from .plan import Plan

        self.plan = Plan(self)
        self.outcome = None  # what the task process reported last
        self.launched = self.escaped = self.taken = False
        self.prev_fg = 0
        self.t_start = 0.0
        self.closing = False

        from .status import Status

        self.pill = Status(self)
        self.s.update(strict=True)
        self.pending_q = None
        self._build()
        if not preview:
            self._wire()
        self.mode_changed()

    def _wire(self):
        b = self.bus
        b.line.connect(self.on_event)
        b.line.connect(self.on_cloud_usage)
        b.task_done.connect(self.on_task_done)
        b.cloud_done.connect(self.finish_cloud)
        self.fg_timer = QTimer(self, interval=400, timeout=self.track_foreground)
        self.fg_timer.start()
        self.controls()

    def save(self):
        if self.preview:
            return
        try:
            tmp = SETTINGS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.s, indent=1), "utf-8")
            try:
                json.loads(SETTINGS_FILE.read_text("utf-8-sig"))
                SETTINGS_FILE.replace(SETTINGS_FILE.with_suffix(".bak"))
            except (OSError, ValueError):
                pass
            tmp.replace(SETTINGS_FILE)
        except OSError:
            self.note("I could not save the settings.", "err")

    def track_foreground(self):
        """Remember the last window in front that is not ours: Drive starts there."""
        h = user32.GetForegroundWindow()
        if not h:
            return
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value != os.getpid():
            self.prev_fg = int(h)
        self.pill.veil()

    def focus_back(self):
        """The keyboard goes back to the window that had it before something was typed here."""
        if self.prev_fg and user32.IsWindow(self.prev_fg):
            user32.SetForegroundWindow(self.prev_fg)

    def log(self, text: str):
        self.logs.append(time.strftime("%H:%M:%S  ") + text)

    def mode(self) -> str:
        """ "drive": it does things. "view": it only answers questions."""
        return "view" if self.s.get("mode") == "view" or not self.s.get("allow_drive", True) else "drive"

    def set_mode(self, mode):
        self.s["mode"] = mode
        self.mode_changed()

    # ---- tasks
    def continuation_for(self, text: str):
        pending = self.pending_q
        if not pending or time.monotonic() - pending[2] >= 600 or not pending[0]:
            return None
        from ffdrive.window_actions import answered, starts_request
        from ffdrive.intent import followup

        return pending if answered(text, pending[1]) or followup(text, pending[1], starts_request) else None

    # ---- who thinks, and what the user has agreed to
    def allowed(self):
        """The user has agreed that this provider gets their words and what is on the screen. Each one is asked about for itself."""
        s = self.s
        return (
            s.get(f"{s.get('cloud_provider')}_direct_tasks") is True
            and not s.get("private")
            and not s.get("redact_typing")
        )

    direct_gemini = gemini_voice_ready = inference_ready = allowed

    def automatic_drive(self):
        return self.allowed() and self.mode() == "drive"

    def agree(self, then):
        """Something is missing before anything can be done: somebody who thinks, or the user's word for it. Afterwards `then()`."""
        from . import plans

        code = self.s.get("cloud_provider")
        if not self.s.get("onboarded"):
            return self.setup.begin()
        if not plans.ready(self.s, code):
            self.say("First choose who thinks for Freefall, on this page.")
            return self.open_settings(1)

        def said(yes):
            if yes:
                plans.use(self, plans.chosen(self.s), code)
                then()
            else:
                self.say("Okay. Then I can't work for you.")

        self.question(f"{plans.what_goes(self.s, code)} Shall I work like that?", said)

    @staticmethod
    def simple(text):
        """A command that Windows carries out alone, without the model and without looking at a page."""
        from ffdrive.window_actions import local

        return local(text)

    def untouchable(self, text=""):
        """Why nothing may be done where the user is, such as an administrator's window. "" when it may.
        The way out of there is always open: another app or window."""
        from ffdrive import winutil, window_actions

        if winutil.input_desktop().lower() != "default":
            return "Windows shows a screen that no app may touch. I go on when it is gone."
        if text and window_actions.leaves(text):
            return ""
        front = winutil.info(self.prev_fg) if self.prev_fg and user32.IsWindow(self.prev_fg) else None
        for window in (winutil.foreground(), front):
            if window and window.pid != os.getpid() and winutil.protected_reason(window):
                return window_actions.barrier(window)
        return ""

    def start_cloud(self, text, extra=()):
        """Give a request to the provider: something to be done with the mouse and the keyboard, or in view mode only a question."""
        from ffdrive.cloud import PROVIDERS, CloudError, credential, endpoint, valid_model, withheld
        from ffdrive.cloud_drive import named_apps
        from ffdrive import winutil

        drive = self.mode() == "drive"
        seeing = (
            drive and "--see" in extra
        )  # the model that sees the screen gets the words as they are, and finds the way out of a closed window itself

        def closed():
            return (
                ""
                if seeing and winutil.input_desktop().lower() == "default"
                else self.untouchable(text if drive else "")
            )

        previous = self.continuation_for(text) if drive and not seeing else None
        if previous:
            from ffdrive.intent import fill_answer

            text = fill_answer(previous[0], previous[1], text)
        if not seeing and (
            why := withheld(text)
        ):  # with the model that sees the screen the user has been asked already
            return self.note(why, "warn")
        self.track_foreground()
        if self.prev_fg and not user32.IsWindow(self.prev_fg):
            self.prev_fg = 0
        if drive and not self.prev_fg:
            # Nothing is in front, for example just after a window closed: the next window that is open, or else the desktop.
            from ffdrive.window_actions import app_windows

            self.prev_fg = next(
                (
                    w.hwnd
                    for w in app_windows(os.getpid())
                    if not user32.IsIconic(w.hwnd) and not winutil.protected_reason(w)
                ),
                0,
            )
        source = winutil.info(self.prev_fg) if self.prev_fg else None
        if why := closed():
            return self.note(why, "warn")
        provider = self.s.get("cloud_provider")
        model = self.s.get("cloud_models", {}).get(provider)
        if provider not in PROVIDERS or not valid_model(model):
            return self.note("Choose a model first, in my settings under “AI model”.", "warn")
        try:
            base = endpoint(provider, self.s.get("cloud_endpoints", {}).get(provider, ""))
            if not credential(provider, base) and not (drive and self.simple(text)):
                return self.note(
                    "The key for the AI is missing. Somebody has to paste it once, in my settings under “AI model”. Opening, scrolling and typing work without it.",
                    "warn",
                )
        except CloudError as exc:
            return self.note(str(exc), "warn")
        if not self.allowed():
            return self.agree(lambda: self.start_cloud(text, extra))
        if not self.can_run():
            return
        self.generation += 1
        self.pending_q = None
        self.last_task = text
        self.t_start = time.monotonic()
        self.begin_task(text)
        if not drive:
            return self.run_cloud_job(
                dict(kind="answer", provider=provider, endpoint=base, model=model, text=text), self.generation
            )
        self.drive_ok = True
        apps = named_apps(text) | ({source.exe} if source and source.exe else set())
        try:
            self.run_host(text, "drive", cloud=(provider, model, base, apps or {"explorer.exe"}), extra=extra)
            self.launched = True
        except OSError:
            self.note("I could not start the task.", "err")
        self.controls()

    def start_step(self, kind, arg, **mark):
        """Write, type or press for the plan. Windows does it: no model, no picture, nothing leaves the PC."""
        from ffdrive.mind import LOCAL

        self.track_foreground()
        if why := self.untouchable():
            self.note(why, "warn")
            return
        if not self.can_run():
            return
        self.generation += 1
        self.drive_ok = True
        self.begin_task(self.plan.title or kind)
        if kind not in LOCAL:
            self.pending_q = None  # else the task that asked still waits
        self.last_task = self.plan.title
        self.t_start = time.monotonic()
        try:
            self.run_host("", "drive", step=dict(kind=kind, arg=arg, **mark))
            self.launched = True
        except OSError:
            self.note("Could not start typing.", "err")
        self.controls()

    def run_cloud_job(self, job, generation):
        try:
            proc = sp.Popen(
                [str(BRAIN_PY), "-I", "-B", str(ROOT / "ffdrive/cloud_worker.py")],
                stdin=sp.PIPE,
                stdout=sp.PIPE,
                stderr=sp.DEVNULL,
                encoding="utf8",
                creationflags=NOWIN,
                cwd=str(ROOT),
            )
        except OSError:
            return self.note("I could not ask the AI.", "err")
        self.task, self.task_kind = proc, "cloud"
        self.pill.say("Thinking", "working")
        self.controls()

        def read():
            try:
                output, _ = proc.communicate(json.dumps(job) + "\n", timeout=300 if job["provider"] == "local" else 65)
                result = json.loads(output)
            except sp.TimeoutExpired:
                proc.kill()
                proc.communicate()
                result = {"error": "The AI did not answer in time. The provider may still charge for it."}
            except (ValueError, OSError):
                result = {"error": "The question to the AI was stopped, or failed."}
            self.bus.cloud_done.emit(proc, generation, job, result)

        threading.Thread(target=read, daemon=True).start()

    def record_cloud_usage(self, meters):
        """Something was used that costs money: tokens of the AI, or seconds of speech. It is only counted here."""
        if not meters:
            return
        from ffdrive import office
        from . import plans

        meters = dict(
            meters, credits=round(office.credits(meters, plans.model(self.s, self.s.get("cloud_provider"))), 4)
        )
        for field, value in meters.items():
            self.cloud_usage[field] = self.cloud_usage.get(field, 0) + value
        totals = self.s.setdefault("cloud_usage", {})
        for period, date in (("daily", time.strftime("%Y-%m-%d")), ("monthly", time.strftime("%Y-%m"))):
            total = totals.get(period, {})
            if total.get("date") != date:
                total = totals[period] = {"date": date}
            for field, value in meters.items():
                total[field] = round(total.get(field, 0) + value, 4)
        self.save()
        self.account.used_some()  # the office is asked soon how much is left

    def on_cloud_usage(self, event):
        if event.get("ev") == "cloud_usage":
            self.record_cloud_usage(event.get("usage", {}))

    def finish_cloud(self, proc, generation, job, result):
        if self.task is not proc:
            return
        self.record_cloud_usage(result.get("usage", {}))
        if self.generation == generation and not self.closing:
            self.result = (
                "What happened" if result.get("error") else "Answer",
                result.get("error") or result.get("answer", "No response."),
            )
        self.on_task_done(1 if result.get("error") else 0)

    keep_spare, spare = False, None

    @staticmethod
    def host_env():
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FREEFALL_",))}
        env["NO_PROXY"] = "127.0.0.1,localhost"
        return env

    def open_host(self, args, env):
        p = sp.Popen(
            [str(BRAIN_PY), "-I", "-B", str(ROOT / "ffdrive" / "host.py"), *args],
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sp.PIPE,
            text=True,
            encoding="utf8",
            errors="replace",
            creationflags=NOWIN,
            env=env,
            cwd=str(ROOT),
        )
        p.orders = queue.SimpleQueue()

        def write():
            """A process that does not read would hold up the window, and with it the user's “stop”."""
            try:
                while True:
                    p.stdin.write(json.dumps(p.orders.get()) + "\n")
                    p.stdin.flush()
            except (OSError, ValueError):
                pass

        threading.Thread(target=write, daemon=True).start()
        return p

    def ready_host(self):
        """Keep one task process loaded, so that a task starts at once. It does nothing until it is given one."""
        from ffdrive import launcher

        launcher.known_apps()  # for the names that somebody may say
        if self.keep_spare and not self.closing and not (self.spare and self.spare.poll() is None):
            try:
                self.spare = self.open_host(["--standby"], self.host_env())
            except OSError:
                self.spare = None

    def prepare_host(self, again=False):
        """The user begins to speak: the waiting task process looks at the screen already. `again`: they pause, and something may be different by now.
        Whether it does."""
        ready = bool(self.spare and self.spare.poll() is None and not self.task)
        if ready:
            self.spare.orders.put(dict(prepare=os.getpid(), again=again))
        return ready

    def begin_host(self, name, said):
        """The user is still speaking, and has already said what to open: the waiting task process does that, and gets the task afterwards."""
        if not (self.spare and self.spare.poll() is None and not self.task):
            return False
        self.spare.orders.put(dict(start=name, said=said, own=os.getpid()))
        self.journal.write(
            "EARLY",
            "to the window that was meant, at once"
            if name.startswith("window:")
            else "a window is minimized, at once"
            if name.startswith("minimize:")
            else f"open {name}, while the user is still speaking",
        )
        return True

    def take_host(self, args, env):
        """The waiting task process with this task, or a new one."""
        p, self.spare = self.spare, None
        if self.keep_spare:
            QTimer.singleShot(500, self.ready_host)
        if not (p and p.poll() is None):
            p = self.open_host(["--standby"], env)
        p.orders.put(dict(args=args, env=env))  # never on the command line: other programs can read that
        return p

    def run_host(self, task: str, mode: str, *, cloud=None, step=None, extra=()):
        args = [
            "--mode",
            mode,
            "--text",
            task,
            "--max-edge",
            "1024",
            "--ui-pid",
            str(os.getpid()),
            "--takeover",
            self.s["takeover"],
            "--max-turns",
            str(self.s["max_turns"]),
            "--seconds",
            str(self.s["seconds"]),
        ]
        args += ["--generation", str(self.generation), "--pace", str(self.s.get("speed", 1))]
        if self.s.get("pointer_speed") == "slow":
            args.append("--flight")  # the click waits until the drawn pointer has arrived
        if cloud:
            provider, cloud_model, base, apps = cloud
            args += [
                "--cloud-provider",
                provider,
                "--cloud-model",
                cloud_model,
                "--cloud-endpoint",
                base,
                "--cloud-apps",
                *sorted(apps),
            ]
        args += extra
        if self.s.get("ask_first"):
            args.append("--ask-first")
        if self.s.get("picture_always"):
            args.append("--picture-always")
        if step:
            args.append("--step")  # what to write follows over the pipe, not on the command line
        if self.s.get("drawing", True):
            args.append("--drawing")
        from . import plans

        if cloud and (way := plans.sight(self.s, cloud[0])):
            args += [
                "--sight",
                way,
            ]  # what the eye test found: whether this model sees pictures, and how it counts places in them
        self.track_foreground()
        if self.prev_fg:
            args += ["--focus-hwnd", str(self.prev_fg)]
        if self.s.get("strict"):
            args.append("--strict")
        if not self.s.get("router"):
            args.append("--no-router")
        if self.s.get("redact_typing"):
            args.append("--redact-typing")
        if self.journal.on:
            args.append("--log-runs")
        p = self.take_host(args, self.host_env())
        self.task, self.task_kind = p, mode
        self.outcome, self.escaped, self.taken = None, False, False
        if step:
            self.send(dict(cmd="step", **step))
        self.watch_task(p, args)
        self.pill.say("Working", "working")
        self.render()

        generation = self.generation

        def read():
            reported = False
            for line in p.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = dict(json.loads(line))
                    self.alive = time.monotonic()
                    reported |= event.get("ev") == "result"
                    self.bus.line.emit(dict(event, generation=generation))
                except (ValueError, TypeError):
                    self.bus.line.emit({"ev": "log", "msg": "Invalid task event", "generation": generation})
            code = p.wait()
            if not reported:
                stopped = generation != self.generation
                try:
                    record_lost_result(p.pid, mode, code, stopped)
                except OSError:
                    pass  # a full disk must not keep the task “running”
                self.bus.line.emit(
                    dict(
                        ev="result",
                        generation=generation,
                        status="stopped" if stopped else "failed",
                        reason="host_exit",
                        summary="Stopped."
                        if stopped
                        else "The task ended before it reported a result. Check the window before trying again.",
                    )
                )
            self.bus.task_done.emit(code)

        def errs():
            for line in p.stderr:
                if line.strip():
                    self.bus.line.emit({"ev": "stderr", "msg": "Task diagnostic", "generation": generation})

        threading.Thread(target=read, daemon=True).start()
        threading.Thread(target=errs, daemon=True).start()

    def watch_task(self, p, args):
        """End a task process that takes too long. A task inside apps may take long, as long as it reports something."""
        self.alive = began = time.monotonic()
        most, silence = (
            (3660, 120)
            if "--see" in args
            else (900, 120)
            if "--inside" in args
            else (max(1, int(self.s["seconds"])) + 10, float("inf"))
        )

        def check():
            if self.task is not p or p.poll() is not None:
                return
            now = time.monotonic()
            if self.confirmation:
                self.alive = now  # a question to the user may stand for a while
            if now - began < most and now - self.alive < silence:
                return QTimer.singleShot(5000, check)
            self.stop_task(voice=self.listener.active)
            self.outcome = dict(status="failed", summary="That took too long, so I stopped it.")
            self.note("The task timed out. No action will be replayed.", "warn")

        QTimer.singleShot(5000, check)

    def send(self, obj: dict):
        p = self.task
        if p and p.stdin and self.task_kind in ("drive", "view"):
            if hasattr(p, "orders"):
                return p.orders.put(obj)
            try:
                p.stdin.write(json.dumps(obj) + "\n")
                p.stdin.flush()
            except OSError:
                pass

    def stop_task(self):
        p = self.task
        if not p:
            return
        self.generation += 1
        self.send({"cmd": "stop"})
        if self.task_kind in ("background", "cloud") and p.poll() is None:
            p.terminate()

        def finish():
            if p.poll() is None:
                p.kill()
                release_input()

        QTimer.singleShot(1500, finish)
        self.note("Stopping…", "warn", aloud=False)  # they hear “Stopped.”, or what is done instead

    def emergency_stop(self):
        """Stop everything now: the task, held keys and buttons, and end the Drive session."""
        self.generation += 1
        self.overlay.wipe()
        self.end_modes()
        self.plan.halt()
        self.listener.voice.hush()  # the microphone stays on: the voice may be all that the user has
        p = self.task
        if p:
            self.send({"cmd": "stop"})
            if self.task_kind == "cloud" and p.poll() is None:
                p.kill()
            else:
                QTimer.singleShot(400, lambda: p.poll() is None and p.kill())
        release_input()
        self.drive_ok = False
        self.pending_q = None
        self.cancel_confirm()
        self.note("Emergency stop. Everything has ended, and no key or button is held down.", "err")
        self.pill.arrange()

    # ---- voice
    def continuous_enabled(self):
        return self.allowed() and self.s.get("gemini_continuous", True)

    def toggle_microphone(self):
        """The microphone in the field, its shortcut, and the tray."""
        if self.listener.wanted or self.listener.active or self.continuous_enabled():
            self.listener.toggle()
            self.pill.arrange()
        else:
            self.agree(self.toggle_microphone)

    sheet = None  # the window of Freefall that is open: the settings

    @staticmethod
    def in_front(window):
        """Whether the user works in it."""
        return window.isVisible() and user32.GetForegroundWindow() == int(window.winId())

    left = 0.0  # when a window of Freefall was closed by voice

    def mine(self, text):
        """Whether one of Freefall's own listeners took this phrase. The plan gets everything else."""
        from ffdrive.mind import STOP, bare
        from .dictation import Dictation

        if self.private and self.private.on:
            self.private.take(text)  # typed into the panel: no more kept or shown than what is said
            return True
        sheet = QApplication.activeModalWidget()
        page = self.sheet if not sheet and self.sheet and self.in_front(self.sheet) else None
        if bare(text) in STOP:
            if sheet and not self.confirmation and hasattr(sheet, "reject"):
                sheet.reject()
                self.left = time.monotonic()
            return False  # the plan stops everything, and tells each listener
        if page and not (self.confirmation or self.own.question) and page.answer(text):
            self.left = self.left if page.isVisible() else time.monotonic()
            return True  # it lies in front, and the user works in it. What it does not know is an ordinary request
        # A mode that is on goes first, but an open question of Freefall itself goes before it. Dictation takes every word, so numbers and scrolling go before that.
        modes = (
            self.ears
            if self.own.question
            else sorted(self.ears, key=lambda ear: 2 if not getattr(ear, "on", False) else isinstance(ear, Dictation))
        )
        for ear in self.ears[:1] if self.confirmation or sheet else modes:
            if ear.hear(text):
                self.journal.heard(text, by=type(ear).__name__)
                return True
        if sheet and not self.confirmation:
            if hasattr(sheet, "answer") and sheet.answer(text):
                pass
            elif bare(text) in CLOSE and hasattr(sheet, "reject"):
                sheet.reject()
            else:
                self.listener.tell(f"{sheet.windowTitle() or 'A window of mine'} is open. Say “close” to leave it.")
            if bare(text) in CLOSE:
                self.left = time.monotonic()
            return True
        if bare(text) in CLOSE and bare(text).startswith("close") and time.monotonic() - self.left < 8:
            self.left = 0.0  # it was meant for my window. Said once more it is meant for the one behind it
            self.listener.tell("My window is closed already. Say it again to close the one in front.")
            return True
        return False

    def patience(self, seconds):
        """How long a question waits. Saying an answer takes longer than a click; without one the answer is no."""
        return 300 if self.listener.active else seconds

    def end_modes(self):
        """“Stop” ends every way of listening that is on: numbers, a grid, dictation, a password."""
        for ear in self.ears:
            ear.stop()
        if self.private:
            self.private.end()

    def question(self, text, then, act=""):
        """Freefall itself asks something. `then(True or False)`. `act`: what the answer has to name, like "delete"."""
        self.own.ask(text, lambda: then(True), lambda: then(False), act)

    def say(self, text, limit=300):
        """Show it and say it. With other people around only what is harmless is spoken."""
        if self.s.get("quiet") and self.s.get("voice_replies"):
            self.handsfree.panel.present(text, True)
            if self.listener.wanted:
                self.listener.voice.say("It is on the screen.")
        else:
            self.listener.tell(text, limit)

    # ---- hotkeys / quit
    def restart(self):
        """The watcher starts Freefall again."""
        from .watch import AGAIN

        self.ending = AGAIN
        self.quit()

    ending = 0

    def back_again(self, was):
        """After a crash: say so, and what was interrupted. Nothing is repeated without being asked."""
        self.note(
            "I had a problem and started again."
            + (f" I was working on this: {was}. Tell me if I should do it again." if was else ""),
            "warn",
        )

    def quit(self):
        self.closing = True
        self.listener.shut()
        if self.sheet:
            self.sheet.close()
        if self.spare and self.spare.poll() is None:
            self.spare.kill()
        if self.task:
            self.emergency_stop()
        self.plan.agent.close()
        self.overlay.shutdown()
        self.pill.hide()
        QApplication.exit(self.ending)


def release_input():
    """Key-up every modifier and mouse button that reads as held (backstop after a kill)."""

    class KI(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MI(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("mi", MI), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", U)]

    items = []
    for vk in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            i = INPUT()
            i.type = 1
            i.ki = KI(vk, 0, 2, 0, 0x05C7D1FE)
            items.append(i)
    for vk, flag in ((0x01, 0x0004), (0x02, 0x0010), (0x04, 0x0040)):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            i = INPUT()
            i.type = 0
            i.mi = MI(0, 0, 0, flag, 0, 0x05C7D1FE)
            items.append(i)
    if items:
        arr = (INPUT * len(items))(*items)
        user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))
