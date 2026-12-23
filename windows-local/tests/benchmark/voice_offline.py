"""Benchmark cases 091-100: the real desktop voice session with synthetic events.

No microphone, no network, no desktop input. The Qt app, the Continuous session, its timers
and the desk's own dispatch are real. The Live worker and the Drive host are stand-ins, so
these cases say nothing about speech recognition accuracy or about Gemini Live itself.

  python -B tests/benchmark/voice_offline.py [091 ...]
"""
import asyncio
import io
import json
import runpy
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
ui = runpy.run_path(str(ROOT / "FreefallDesk.pyw"))
from ffdesk import common, continuous, runtime
from ffdrive import cloud, winutil
from ffdrive.live_session import session as live_session
from PySide6.QtCore import QObject, QProcess, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

app = QApplication([])
d = ui["Desk"](ui["Theme"](False), QSystemTrayIcon(), True)
d.s.update(cloud_mode="Cloud", cloud_provider="gemini", cloud_models={"gemini": "gemini-helium"}, gemini_direct_tasks=True,
           gemini_auto_drive=True, gemini_auto_voice=True, allow_drive=True, private=False, redact_typing=False,
           gemini_continuous=True, gemini_send_voice_on_finish=True)
d.save = d.track_foreground = lambda: None
d._wire()
d.preview, d.prev_fg = False, 42
window = winutil.Window(42, "Test", "fixture", 218, "notepad.exe", (0, 0, 900, 600))
v = d.listener


class Worker(QObject):
    """The Live child process: started, fed audio, killed. Events are injected."""
    FailedToStart = QProcess.FailedToStart
    readyReadStandardOutput, finished, errorOccurred = Signal(), Signal(int), Signal(int)
    started = []

    def start(self, *a): Worker.started.append(self)
    def canReadLine(self): return False
    def bytesToWrite(self): return 0
    def write(self, data): return len(data)
    def closeWriteChannel(self): pass
    def kill(self): pass
    def waitForFinished(self, ms): return True


class Bench:
    def __init__(self, drive, mic):
        self.drive, self.mic, self.stops = drive, mic, 0

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(.003)

    def commands(self):
        return [c.args[0].lower().rstrip(".") for c in self.drive.call_args_list]

    def say(self, text, final=True):
        words = text.split()
        for n in range(1, len(words) + 1):
            v.handle(dict(event="partial", text=" ".join(words[:n])))
        if final:
            v.handle(dict(event="final", text=text))
        self.pump(.03)

    def finish(self, status="done", note="Done"):
        d.result = (status, note)
        d.task = None
        d.on_task_done(1)
        self.pump(.05)


class Host:
    """The Drive host process, already gone by the time it is asked to stop."""
    stdin = io.StringIO()
    def poll(self): return 0
    def kill(self): pass


def run_host(*a, **k):
    d.task, d.task_kind = Host(), "drive"


def case_091(b):
    b.say("Open Paint"); b.finish(); b.say("Open Calculator")
    assert b.commands() == ["open paint", "open calculator"] and v.active


def case_092(b):
    b.say("Open Paint"); b.say("Actually open Calculator instead")
    assert b.stops == 1 and b.commands() == ["open paint"], "the correction must wait for the old task to end"
    b.finish("stopped", "Stopped"); b.pump(.1)
    assert len(b.commands()) == 2 and "calculator" in b.commands()[1] and "paint" not in b.commands()[1], b.commands()


def case_093(b):
    b.say("Open Paint"); b.say("Stop"); b.finish("stopped", "Stopped")
    assert b.stops == 1 and v.active and b.commands() == ["open paint"]


def case_094(b):
    b.say("Open Paint"); b.finish(); b.say("Stop listening"); b.say("Open Calculator")
    b.mic.return_value.close.assert_called()
    assert not v.active and b.commands() == ["open paint"]


def case_095(b):
    d.entry.setText("Open Calculator"); d.run_btn.click(); b.pump(.05)
    assert b.commands() == ["open calculator"] and v.active
    b.finish(); b.pump(.05)
    assert b.commands() == ["open calculator"]


def case_096(b):
    b.say("Open", final=False); b.pump(1.0)
    assert b.commands() == []
    b.say("Open Paint")
    assert b.commands() == ["open paint"]


def case_097(b):
    """The transport drops the interrupted transcript; the desk never sees it as final."""
    heard = []

    async def talk():
        q = asyncio.Queue()

        class Socket:
            async def send(self, data): pass
            async def recv(self): return json.dumps(await q.get())
        never = asyncio.Event()
        for m in ({"setupComplete": {}}, {"serverContent": {"inputTranscription": {"text": "Open Pai"}}},
                  {"serverContent": {"interrupted": True, "turnComplete": True}},
                  {"serverContent": {"inputTranscription": {"text": "Open Calculator"}, "turnComplete": True}}, {"goAway": {}}):
            q.put_nowait(m)
        await asyncio.wait_for(live_session(Socket(), never.wait, lambda e, **k: heard.append(dict(event=e, **k))), 3)
    asyncio.run(talk())
    for event in heard:
        if event["event"] in ("partial", "final", "discard"):
            v.handle(event)
    assert b.commands() == ["open calculator"], b.commands()


def case_098(b):
    b.say("Open Paint"); b.finish(); first = len(Worker.started)
    b.say("Open Calc", final=False)
    v.handle(dict(event="retry")); b.pump(1.0)
    assert len(Worker.started) == first + 1 and v.active
    v.handle(dict(event="ready")); b.pump(.05)
    assert b.commands() == ["open paint"], b.commands()
    b.say("Open Calculator")
    assert b.commands() == ["open paint", "open calculator"]


def case_099(b):
    b.say("Open Paint"); d.result = ("asked", "Which window?"); d.task = None; d.on_task_done(1); b.pump(.05)
    d.pending_q = ("Open Paint", "Which window?", time.monotonic())
    b.say("The second one")
    assert len(b.commands()) == 2, b.commands()
    sent = b.commands()[1]
    assert "open paint" in sent and "second one" in sent and d.pending_q is None, sent


def case_100(b):
    b.say("Open Paint"); v.handle(dict(event="retry")); count = len(Worker.started)
    d.emergency_stop(); b.pump(1.2)
    assert not v.active and len(Worker.started) == count and b.commands() == ["open paint"]


def main():
    wanted, failed, rows = sys.argv[1:], 0, []
    for name, check in sorted((k[5:], f) for k, f in globals().items() if k.startswith("case_")):
        if wanted and name not in wanted:
            continue
        d.task, d.task_kind, d.result, d.pending_q = None, "", None, None
        with (patch.object(runtime.user32, "IsWindow", return_value=True), patch.object(winutil, "info", return_value=window),
              patch.object(winutil, "foreground", return_value=window), patch.object(winutil, "protected_reason", return_value=None),
              patch.object(winutil, "input_desktop", return_value="Default"), patch.object(cloud, "credential", return_value="fixture"),
              patch.object(d, "run_host", side_effect=run_host) as drive, patch.object(continuous, "Microphone") as mic,
              patch.object(continuous, "QProcess", Worker), patch.object(d, "stop_task") as stop, patch.object(d, "show"),
              patch.object(d.pill, "show"), patch.object(d.handsfree.panel, "present"), patch.object(runtime.DriveConsent, "exec", return_value=1),
              patch.object(common.Sheet, "exec", return_value=0)):
            b = Bench(drive, mic)
            stop.side_effect = lambda *a, **k: setattr(b, "stops", b.stops + 1)
            mic.return_value.read.return_value = b""
            v.toggle()
            v.handle(dict(event="ready"))
            try:
                check(b)
                verdict, why = "passed", None
            except Exception as exc:
                verdict, why, failed = "failed", f"{type(exc).__name__}: {exc} {b.commands()}"[:300], failed + 1
            v.end()
            d.task = None
            d.entry.setText("")
        rows.append(json.dumps(dict(case=name, lane="offline", verdict=verdict, failure=why)))
        print(rows[-1], flush=True)
    if not wanted:      # the report reads the last full run
        logs = ROOT / "logs" / "benchmark"
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "voice.jsonl").write_text("\n".join(rows) + "\n", "utf-8")
    sys.stdout.flush()
    import os
    os._exit(bool(failed))


if __name__ == "__main__":
    main()
