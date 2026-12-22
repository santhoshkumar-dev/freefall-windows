"""Windows service lifetime, voice, Drive consent and host transport."""
from __future__ import annotations

import ctypes
import json
import os
import secrets
import subprocess as sp
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "app/brain/python/Lib/site-packages"))
os.chdir(ROOT)
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

from PySide6.QtCore import QEvent, QAbstractNativeEventFilter, QObject, QPoint, QRect, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMenu, QPlainTextEdit, QPushButton, QSizeGrip, QSpinBox, QSystemTrayIcon, QTextEdit,
    QVBoxLayout, QWidget,
)

BRAIN_PY = ROOT / "app" / "brain" / "python" / "python.exe"
CLIENT = ROOT / "app" / "bin" / "freefall-windows.exe"
SETTINGS_FILE = ROOT / "desk-settings.json"
NOWIN = sp.CREATE_NO_WINDOW
user32 = ctypes.windll.user32

from ffdrive.profiles import PROFILES, IDS, migrate, choose

DEFAULTS = {
    "model": "smart", "mode": "drive", "topmost": True, "takeover": "pause", "strict": False,
    "voice_autorun": False, "redact_typing": False, "log_runs": False, "auto_background": True,
    "max_edge_fast": 1024, "max_edge_smart": 1024, "max_turns": 14, "seconds": 240, "router": True,
}


from .theme import protect as exclude_from_capture
from .common import icon, label
def load_settings() -> dict:
    try:
        return migrate({**DEFAULTS, **json.loads(SETTINGS_FILE.read_text("utf-8-sig"))})
    except Exception:
        return migrate(DEFAULTS)


def round_corners(widget: QWidget) -> None:
    try:
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(widget.winId()), 33, ctypes.byref(pref), 4)
    except Exception:
        pass


class Pill(QWidget):
    """Compact status pill shown at the top centre while a task runs."""

    def __init__(self, desk):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.desk = desk
        box = QFrame(self)
        box.setObjectName("panel")

        lay = QHBoxLayout(box)
        lay.setContentsMargins(14, 6, 6, 6)
        self.dot = QLabel("●")

        self.text = QLabel("Drive active    ·    Esc twice to stop")
        self.text.setTextFormat(Qt.PlainText)
        self.text.setMinimumWidth(260)
        stop = QPushButton("Stop  (Esc Esc)")
        stop.setObjectName("emergency")
        stop.clicked.connect(desk.emergency_stop)
        lay.addWidget(self.dot)
        lay.addWidget(self.text, 1)
        lay.addWidget(stop)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        self.resize(448, 46)

    def place(self):
        from PySide6.QtGui import QCursor
        g = (QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        self.move(g.center().x() - self.width() // 2, g.top() + 10)


# --------------------------------------------------------------------------- dialogs
class Dialog(QDialog):
    def __init__(self, parent, title: str):
        super().__init__(parent, Qt.FramelessWindowHint | Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.frame = QFrame(self)
        self.frame.setObjectName("panel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.frame)
        self.lay = QVBoxLayout(self.frame)
        self.lay.setContentsMargins(20, 16, 20, 16)
        self.lay.setSpacing(10)
        t = QLabel(title)
        t.setObjectName("title")
        self.lay.addWidget(t)

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)
        round_corners(self)


VOICE_HINT = "Open Notepad. Open Gmail in Edge. Open YouTube Music in Edge. Calculator, File Explorer, new tab."


class DriveConsent(Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Allow Drive mode for this session?")
        msg = QLabel(
            "Freefall will move your real mouse pointer and type with your keyboard in the apps on your screen, "
            "so you can watch it work.\n\n"
            "•  Auto can send verified self-addressed drafts and save requested downloads. Other sensitive actions require review.\n"
            "•  It never operates UAC prompts, password or credential windows, command shells or admin windows.\n"
            "•  Screenshots and typed text go only to the local model on this PC (127.0.0.1).\n"
            "•  Press Esc twice, click Stop, or use the Emergency stop hotkey (Ctrl+Alt+X) to stop instantly. "
            "Taking over the mouse or keyboard interrupts it.\n\n"
            "Close windows with private information you don't want the model to see.")
        msg.setWordWrap(True)
        msg.setMinimumWidth(460)
        self.lay.addWidget(msg)
        if getattr(getattr(parent,"handsfree",None),"mic",None):
            self.lay.addWidget(QLabel('Say “I authorize Freefall Drive” or “Cancel”.'))
        self.ok = QCheckBox("I authorise Freefall to control my mouse and keyboard until I end this session")
        self.lay.addWidget(self.ok)
        row = QHBoxLayout()
        no = QPushButton("Not now")
        yes = QPushButton("Start Drive session")
        yes.setObjectName("run")
        yes.setEnabled(False)
        self.ok.toggled.connect(yes.setEnabled)
        for b in (no, yes):
            b.setAutoDefault(False)
            b.setDefault(False)
        no.clicked.connect(self.reject)
        yes.clicked.connect(self.accept)
        self._armed_at = time.monotonic() + 0.8   # ignore keys still held from the Run shortcut
        for w in (self.ok, no, yes):
            w.installEventFilter(self)
        row.addWidget(no)
        row.addStretch(1)
        row.addWidget(yes)
        self.lay.addLayout(row)

    def voice_consent(self,phrase):
        # A separate explicit spoken response while this consent sheet is open.
        if (self.isVisible() and QApplication.activeModalWidget() is self
                and time.monotonic()>=self._armed_at
                and phrase in ("i authorize freefall drive","i authorise freefall drive")):
            # The explicit utterance is the user's decision on this visible sheet.
            super().accept()

    def keyPressEvent(self, e):
        # Enter never accepts; Space/Enter do nothing in the first 0.8 s. Esc still cancels.
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            e.accept()
            return
        super().keyPressEvent(e)

    def eventFilter(self, obj, e):
        if (e.type() in (QEvent.KeyPress, QEvent.KeyRelease) and time.monotonic() < self._armed_at
                and e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)):
            return True
        return super().eventFilter(obj, e)

    def accept(self):
        if not self.ok.isChecked():
            return
        super().accept()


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
    host_line = Signal(str)
    host_done = Signal(int)
    task_done = Signal(int)
    gpu = Signal(str)
    transcript = Signal(int,str)
    note = Signal(str, str)
    apps = Signal(list)


# --------------------------------------------------------------------------- main window

class Runtime(QWidget):
    def __init__(self, theme, tray, preview=False):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.theme, self.tray, self.preview = theme, tray, preview
        self.s = load_settings()
        self.setObjectName("root")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Freefall")
        self.setWindowIcon(icon(self.theme))
        self.bus = Bus()
        self.host = None          # PanelHost.ps1 (llama, whisper, brain)
        self.generation=0
        self.task = None          # current task process (Drive host or Background client)
        self.task_kind = ""
        self.ready = False
        self.key = ""
        self.loaded_model = None
        self.drive_ok = False     # Drive authorised for this session
        self.reloading = False
        self.recording = False
        from .handsfree import Session
        self.handsfree=Session(self,self.voice_hint)
        self.prev_fg = 0
        self.t_start = 0.0
        self.closing = False

        self.pill = Pill(self)
        self.s.update(auto_background=False, strict=True, voice_autorun=False)
        self.pending_q = None
        self._build()
        if not preview:
            self._wire()
        self.mode_changed()

    def _wire(self):
        b = self.bus
        b.line.connect(self.on_event)
        b.host_line.connect(self.on_host_line)
        b.host_done.connect(self.on_host_done)
        b.task_done.connect(self.on_task_done)
        b.gpu.connect(self.gpu.setText)
        b.transcript.connect(self.on_transcript)
        b.note.connect(self.note)
        b.apps.connect(self.set_apps)
        self.power.clicked.connect(self.toggle_services)
        self.run_btn.clicked.connect(self.run)
        self.stop_btn.clicked.connect(self.stop_task)
        self.emerg.clicked.connect(self.emergency_stop)
        self.model.currentIndexChanged.connect(self.change_model)
        self.modes.buttonClicked.connect(lambda _: self.mode_changed())
        self.refresh_btn.clicked.connect(self.refresh_apps)
        self.mic.clicked.connect(self.handsfree.toggle)
        self.gear.clicked.connect(self.open_settings)
        self.gpu_timer = QTimer(self, interval=4000, timeout=self.poll_gpu)
        self.gpu_timer.start()
        self.fg_timer = QTimer(self, interval=400, timeout=self.track_foreground)
        self.fg_timer.start()
        self.ptt_timer = QTimer(self, interval=60, timeout=self.ptt_poll)
        self.controls()

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(self)
        round_corners(self)

    def closeEvent(self, e):
        if not self.closing:
            self.cancel_confirm()
            e.ignore()
            self.hide()
            self.tray.showMessage("Freefall", "Still running in the tray. Right-click the icon to quit.", icon(self.theme), 2500)
        else:
            e.accept()

    def save(self):
        if self.preview:
            return
        try:
            tmp=SETTINGS_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.s, indent=1), "utf-8")
            tmp.replace(SETTINGS_FILE)
        except OSError:
            pass

    def voice_hint(self) -> str:
        """Whisper's prompt: the fixed phrases plus the apps open right now, so spoken app names
        ("ChatGPT", "Claude", "Edge") are recognised as those names. Window titles stay local."""
        names = []
        enum = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(h, _):
            if user32.IsWindowVisible(h) and not user32.GetWindow(h, 4):
                n = user32.GetWindowTextLengthW(h)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(h, buf, n + 1)
                    tail = buf.value.replace("\u200b", "").split(" - ")[-1].strip()
                    if 2 < len(tail) <= 30 and tail not in names and not tail.lower().startswith(("freefall", "program manager")):
                        names.append(tail)
            return len(names) < 10
        try:
            user32.EnumWindows(enum(cb), 0)
        except Exception:
            pass
        return VOICE_HINT + (" Open apps: " + ", ".join(names) + "." if names else "")

    def track_foreground(self):
        """Remember the last window in front that is not ours: Drive starts there."""
        h = user32.GetForegroundWindow()
        if not h:
            return
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value != os.getpid():
            self.prev_fg = int(h)

    def log(self, text: str):
        self.logs.appendPlainText(time.strftime("%H:%M:%S  ") + text)

    def mode(self) -> str:
        for k, b in self.mode_btns.items():
            if b.isChecked():
                return k
        return "drive"

    # ---- services
    def toggle_services(self):
        if self.host:
            self.stop_services()
        else:
            self.start_services()

    def start_services(self, failed=()):
        if self.host or self.closing:
            return
        self.failed_profiles = tuple(failed)
        model = choose(self.s["model"], failed)
        if not model:
            self.note("No usable model and projector pair. Check Models and logs.", "err")
            return
        self.stopping = False
        self.loading_model = model
        self.loaded_model = None
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FREEFALL_", "LLAMA_ARG_"))}
        env["PANEL_MODEL"] = model
        env["PANEL_CONFIRMATIONS"] = "false" if self.s.get("auto_background") else "true"
        self.key = secrets.token_hex(32)
        self.host = sp.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "PanelHost.ps1")],
                             stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, errors="replace",
                             creationflags=NOWIN, env=env)
        from .service_group import ServiceGroup
        try:
            self.group=ServiceGroup(self.host)
            self.host.stdin.write(self.key + "\n")
            self.host.stdin.flush()
        except OSError:
            if getattr(self,"group",None):
                self.group.close()
            if self.host.poll() is None:
                self.host.terminate()
            self.host=None
            self.note("Could not isolate local services. Startup cancelled.","err")
            self.controls()
            return
        self.ready = False
        self.load_t = time.monotonic()
        self.status.setText("● Loading…")

        self.note(f"Loading {PROFILES[model]['alias']} on the RX 6700 XT…")
        host = self.host

        def watch():
            for line in host.stdout:
                self.bus.host_line.emit(line.rstrip())
            host.wait()
            self.bus.host_done.emit(host.returncode or 0)

        threading.Thread(target=watch, daemon=True).start()
        self.controls()

    def on_host_line(self, line: str):
        if not line:
            return
        if getattr(self,"stopping",False):
            return
        if line == "MODEL "+PROFILES[self.loading_model]["alias"]:
            self.loaded_model = self.loading_model
        elif line == "READY" and self.loaded_model:

            self.ready = True
            self.status.setText("● Ready · local")

            self.note(f"Ready in {time.monotonic() - self.load_t:.0f} s. Everything runs on this PC.", "ok")
            self.controls()
            if self.loaded_model != self.s["model"]:
                self.note(f"Preferred model unavailable. Using {self.loaded_model} locally.", "warn")
            if self.s.get("handsfree_start") and not self.handsfree.mic and not self.closing:
                self.handsfree.toggle()
        elif line.startswith("GPU layers"):
            a, b = line.split()[-1].split("/")
            self.note(f"{line} on the GPU" + ("" if a == b else "  ⚠ some layers are on the CPU (low free VRAM)"),
                      "info" if a == b else "warn")
        else:
            self.log("host: " + line)

    def on_host_done(self, code: int):
        if getattr(self,"group",None):
            self.group.close()
            self.group=None
        if self.task:
            self.stop_task()
        self.handsfree.off()
        self.loaded_model = None
        self.host = None
        self.ready = False
        self.status.setText("● Offline")

        if self.closing:
            QApplication.quit()
            return
        if self.reloading:
            self.reloading = False
            QTimer.singleShot(300, self.start_services)
        elif code and not self.stopping and choose(self.s["model"],self.failed_profiles+(self.loading_model,)):
            self.note(f"{self.loading_model} failed. Trying another installed profile. No task will resume.", "warn")
            self.start_services(self.failed_profiles+(self.loading_model,))
        elif code and not self.stopping:
            self.note("Services stopped with an error. Open Logs, or check logs\\llama.log. "
                      "If a port is busy, check which application owns it.", "err")
        else:
            self.note("Services stopped.")
        self.controls()

    def stop_services(self):
        if self.task:
            self.stop_task()
        if self.host:
            self.stopping=True
            self.ready=False
            self.handsfree.off()
            self.status.setText("● Stopping…")
            try:
                self.host.stdin.close()
            except OSError:
                pass
            host,group=self.host,self.group
            def finish_shutdown():
                if self.host is host and self.stopping and group:
                    group.close()
            QTimer.singleShot(12000,finish_shutdown)

    def change_model(self, idx: int):
        model = IDS[idx]
        self.s["model"] = model
        self.save()
        if self.host and model != self.loading_model:
            self.note("Switching to " + self.model.currentText().split("·")[1].strip() + "…")
            self.reloading = True
            self.stop_services()

    # ---- apps for Background
    def refresh_apps(self):
        def collect():
            try:
                out = sp.check_output(["powershell.exe", "-NoProfile", "-Command",
                                       "Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and $_.ProcessName -notin "
                                       "'pythonw','python','ApplicationFrameHost','WindowsTerminal','powershell','cmd' } | "
                                       "Select-Object -ExpandProperty ProcessName -Unique | Sort-Object"],
                                      creationflags=NOWIN, timeout=15, text=True)
                self.bus.apps.emit([x for x in out.splitlines() if x.strip()])
            except Exception:
                pass
        threading.Thread(target=collect, daemon=True).start()

    def set_apps(self, names):
        cur = self.app_pick.currentText()
        self.app_pick.clear()
        self.app_pick.addItems(names)
        if cur in names:
            self.app_pick.setCurrentText(cur)

    # ---- GPU
    def poll_gpu(self):
        if getattr(self, "_gpu_busy", False):
            return
        self._gpu_busy = True

        def q():
            try:
                cmd = ("$m=(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory | Measure-Object DedicatedUsage -Sum).Sum;"
                       "$u=(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine | Where-Object { $_.Name -match 'engtype_(3D|Compute)' } | Measure-Object UtilizationPercentage -Sum).Sum;"
                       "'{0:N1}|{1}' -f ($m/1GB), [math]::Min(100,[int]$u)")
                out = sp.check_output(["powershell.exe", "-NoProfile", "-Command", cmd], creationflags=NOWIN, timeout=10, text=True).strip()
                vram, util = out.split("|")
                self.bus.gpu.emit(f"RX 6700 XT  ·  {vram} / 12 GB VRAM  ·  {util}% busy")
            except Exception:
                pass
            finally:
                self._gpu_busy = False
        threading.Thread(target=q, daemon=True).start()

    # ---- tasks
    def continuation_for(self, text: str):
        pending = self.pending_q
        if not pending or time.monotonic() - pending[2] >= 600 or not pending[0]:
            return None
        from ffdrive.window_actions import starts_request
        from ffdrive.intent import followup
        return pending if followup(text,pending[1],starts_request) else None

    def run(self, text: str | None = None):
        task = (text if isinstance(text, str) else self.entry.toPlainText()).strip()
        if not task or not self.ready or self.task or self.recording or not self.can_run():
            return
        if len(task) > 4000:
            self.note("Please keep the request under 4,000 characters.", "warn")
            return
        from ffdrive.intent import correct
        from ffdrive import documents
        self.resume_source=""
        if not self.pending_q:
            prior=self.handsfree.previous if self.s.get("memory") and not self.s.get("private") and not self.s.get("redact_typing") else ""
            corrected=correct(task,prior)
            if corrected!=task and documents.request(prior) and documents.request(corrected):
                self.resume_source=getattr(self,"file_source","")
            task=corrected
        if self.task or not self.ready:
            return
        self.generation+=1
        generation=self.generation
        m = self.mode()
        from ffdrive.intent import read_only
        if m=="drive" and read_only(task) and not self.pending_q:
            m="view"
        if m == "drive" and not self.drive_ok:
            d = DriveConsent(self)
            if not d.exec():
                self.note("Drive was not authorised. Nothing ran.", "warn")
                return
            self.drive_ok = True
            self.note("Drive session authorised. End it any time with Emergency stop or by switching mode.", "warn")
            self.update_drive_banner()
        if generation!=self.generation or (self.handsfree.mic and self.handsfree.replacement):
            return
        pq = self.continuation_for(task)
        if not pq:
            self.pending_q = None
            self.begin_task(task)
        self.entry.clear()
        self.note(f"You · {m.title()}\n{task}", "user")
        self.pending_q = None
        self.entry.setPlaceholderText("Ask Freefall to do something")
        if pq:
            # Continue the same task with the user's answer (no new instructions for the model).
            from ffdrive.intent import fill_answer
            task = fill_answer(pq[0],pq[1],task)
        from ffdrive.intent import sensitive
        if self.s.get("memory") and not self.s.get("private") and m!="background" and not sensitive(task) and not self.s.get("redact_typing"):
            self.handsfree.previous=task.split("\nYou asked:")[0]
        else:
            self.handsfree.previous=""
        self.last_task = task
        self.last_request = task.split("\nThe user answered: ")[-1] if "\nThe user answered: " in task else task
        self.t_start = time.monotonic()
        if m == "background":
            self.run_background(task)
        else:
            self.run_host(task, m)
        self.controls()

    def run_host(self, task: str, mode: str, *, launch_only: bool = False):
        model = self.loaded_model
        if not model:
            return
        cfg = PROFILES[model]["config"]
        edge = self.s.get("max_edge_"+model,PROFILES[model]["edge"])
        args = [str(BRAIN_PY), "-I", "-B", str(ROOT / "ffdrive" / "host.py"), "--config", cfg, "--mode", mode,
                "--text", task, "--max-edge", str(edge), "--ui-pid", str(os.getpid()),
                "--takeover", self.s["takeover"], "--max-turns", str(self.s["max_turns"]),
                "--seconds", str(self.s["seconds"])]
        args += ["--generation",str(self.generation),"--flight", "--pace", str(self.s.get("speed", 1))]
        if self.s.get("drawing", True):
            args.append("--drawing")
        if self.s.get("private") and mode in ("view", "drive"):
            args += ["--private-app", self.app_pick.currentText().strip(), "--no-router"]
        self.track_foreground()
        if self.prev_fg:
            args += ["--focus-hwnd", str(self.prev_fg)]
        if self.s.get("strict"):
            args.append("--strict")
        if not self.s.get("router"):
            args.append("--no-router")
        if self.s.get("redact_typing"):
            args.append("--redact-typing")
        if self.s.get("log_runs"):
            args.append("--log-runs")
        hist = getattr(self, "history", [])[-6:] if self.s.get("memory", False) and not self.s.get("private") else []
        import re
        if hist and getattr(self,"resume_source",""):
            args+=["--source",self.resume_source]
        if hist and getattr(self,"document","") and re.search(r"\b(?:it|that|this document)\b",task,re.I):
            args+=["--document",self.document]
        if hist:
            args += ["--context", json.dumps(hist, ensure_ascii=False)]
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FREEFALL_",))}
        env["NO_PROXY"] = "127.0.0.1,localhost"
        p = sp.Popen(args, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE, text=True, encoding="utf8",
                     errors="replace", creationflags=NOWIN, env=env, cwd=str(ROOT))
        self.task, self.task_kind = p, mode
        def timeout_task():
            if self.task is p and p.poll() is None:
                self.stop_task()
                self.note("The task timed out. No action will be replayed.","warn")
        QTimer.singleShot(1000*(max(1,int(self.s["seconds"]))+10),timeout_task)
        self.task_status.setText("● Working…")

        if mode == "drive":
            self.pill.text.setText("Drive active    ·    Esc twice to stop")
            self.pill.place()
            exclude_from_capture(self.pill)
            self.pill.show()
            self.hide()

        generation=self.generation
        def read():
            for line in p.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    self.bus.line.emit(dict(json.loads(line),generation=generation))
                except ValueError:
                    self.bus.line.emit({"ev":"log","msg":"Invalid task event","generation":generation})
            code = p.wait()
            self.bus.task_done.emit(code)

        def errs():
            for line in p.stderr:
                if line.strip():
                    self.bus.line.emit({"ev":"stderr","msg":"Task diagnostic","generation":generation})

        threading.Thread(target=read, daemon=True).start()
        threading.Thread(target=errs, daemon=True).start()

    def run_background(self, task: str):
        app = self.app_pick.currentText().strip()
        if not app:
            self.note("Choose the app to control first (↻ refreshes the list).", "warn")
            return
        from ffdrive import winutil as wu
        import re
        if app.lower()+".exe" in wu.AI_CHAT_EXES and not re.search(r"\b"+re.escape(app)+r"\b",task,re.I):
            self.note("Name the AI app explicitly to control it.", "warn")
            return
        env = {**os.environ, "FREEFALL_OWNER_TOKEN": self.key, "FREEFALL_OWNER_BRAIN": "ws://127.0.0.1:8765/v1/session",
               "NO_PROXY": "127.0.0.1,localhost"}
        args = [str(CLIENT), "--mode", "background", "--seconds", "315", "--yes", "--text", task, "--private", app]
        p = sp.Popen(args, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, stdin=sp.DEVNULL, text=True, encoding="utf8",
                     errors="replace", creationflags=NOWIN, cwd=str(ROOT))
        self.task, self.task_kind = p, "background"
        self.bg_file = ROOT/"logs"/"runs"/(time.strftime("%Y%m%d-%H%M%S-")+str(p.pid)+"-background.jsonl")
        self.bg_event(dict(ev="start", mode="background", task="[hidden]" if self.s["redact_typing"] else task))
        self.task_status.setText(f"● Working in {app} (background)…")


        generation=self.generation
        def read():
            for line in p.stdout:
                line = line.rstrip()
                if line and not line.startswith(("session s_", "brain verified:", "consent: accepted", "hosted services")):
                    self.bus.line.emit({"ev":"bg","msg":"Background activity","generation":generation})
            self.bus.task_done.emit(p.wait())

        threading.Thread(target=read, daemon=True).start()

    def bg_event(self, event):
        if not self.s.get("log_runs"):
            return
        event={k:v for k,v in event.items() if k in ("ev","mode","status","total_ms")}
        try:
            self.bg_file.parent.mkdir(exist_ok=True)
            with self.bg_file.open("a",encoding="utf8") as f:
                f.write(json.dumps(dict(event,t=time.time()))+"\n")
        except OSError as exc:
            self.log(str(exc))

    def send(self, obj: dict):
        p = self.task
        if p and p.stdin and self.task_kind in ("drive", "view"):
            try:
                p.stdin.write(json.dumps(obj) + "\n")
                p.stdin.flush()
            except OSError:
                pass

    def remember(self, outcome: str):
        """Session memory: the last requests and what happened, passed to the next task as context."""
        if not self.s.get("memory") or self.s.get("private") or self.mode() == "background":
            return
        if not hasattr(self, "history"):
            self.history = []
        from ffdrive.intent import sensitive
        req = (getattr(self, "last_request", "") or "")[:300]
        if sensitive(req) or self.s.get("redact_typing") or outcome.startswith(("asked","stopped")):
            return
        if req:
            self.history.append({"user": req, "result": outcome[:300]})
            self.history = self.history[-12:]

    def stop_task(self):
        p = self.task
        if not p:
            return
        self.generation+=1
        self.send({"cmd": "stop"})
        if self.task_kind=="background" and p.poll() is None:
            p.terminate()

        def finish():
            if p.poll() is None:
                p.kill()
                release_input()
        QTimer.singleShot(1500, finish)
        self.note("Stopping…", "warn")

    def emergency_stop(self):
        """Stop everything now: the task, held keys and buttons, and end the Drive session."""
        self.generation+=1
        p = self.task
        if p:
            self.send({"cmd": "stop"})
            QTimer.singleShot(400, lambda: (p.poll() is None and p.kill()))
        self.handsfree.off()
        release_input()
        if self.drive_ok:
            self.drive_ok = False
            self.update_drive_banner()
        self.pill.hide()
        self.pending_q = None
        self.cancel_confirm()
        self.show()
        self.note("Emergency stop: task ended, keys and buttons released, Drive session closed.", "err")

    # ---- voice
    def toggle_record(self):
        if not self.recording:
            try:
                mci("open new type waveaudio alias ffclip")
                mci("set ffclip time format milliseconds bitspersample 16 channels 1 samplespersec 16000 bytespersec 32000 alignment 2")
                mci("record ffclip")
            except RuntimeError as e:
                ctypes.windll.winmm.mciSendStringW("close ffclip", None, 0, None)
                self.note(str(e), "err")
                return
            self.recording = True
            self.mic.setProperty("recording", True)
            self.mic.setText("\ue71a")
            self.mic.style().polish(self.mic)
        else:
            self.recording = False
            self.mic.setProperty("recording", False)
            self.mic.setText("\ue720")
            self.mic.style().polish(self.mic)
            path = Path(tempfile.gettempdir()) / (uuid.uuid4().hex + ".wav")
            try:
                mci("stop ffclip")
                mci(f'save ffclip "{path}"')
            except RuntimeError as e:
                self.note(str(e), "err")
            finally:
                ctypes.windll.winmm.mciSendStringW("close ffclip", None, 0, None)
            if path.exists():
                self.note("Transcribing locally…")
                threading.Thread(target=self.transcribe, args=(path,self.generation), daemon=True).start()
        self.controls()

    def transcribe(self, path: Path,generation):
        try:
            boundary = uuid.uuid4().hex
            data = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="clip.wav"\r\n'
                    f"Content-Type: audio/wav\r\n\r\n").encode() + path.read_bytes() + \
                   (f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="response_format"\r\n\r\njson'
                    f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="prompt"\r\n\r\n{self.voice_hint()}'
                    f"\r\n--{boundary}--\r\n").encode()
            req = urllib.request.Request("http://127.0.0.1:8178/v1/audio/transcriptions", data,
                                         {"Content-Type": "multipart/form-data; boundary=" + boundary})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=120) as r:
                text = json.load(r).get("text", "").strip()
            self.bus.transcript.emit(generation,text)
        except Exception as e:
            self.bus.note.emit(f"Transcription failed: {e}", "err")
        finally:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def on_transcript(self,generation,text):
        if generation!=self.generation or self.handsfree.mic:
            return
        if not text or text.lower() in ("[blank_audio]", "(silence)"):
            self.note("No speech heard.", "warn")
            return
        self.show()
        self.entry.setPlainText(text)
        self.note(f"Heard: {text}", "info")
        if self.s.get("voice_autorun"):
            self.run(text)

    def ptt_down(self):
        if self.handsfree.mic:
            self.handsfree.off()
            return
        if not self.recording and self.ready and not self.task and QApplication.activeModalWidget() is None:
            self.toggle_record()
            self.ptt_timer.start()

    def ptt_poll(self):
        # Hold-to-talk: finish when Space (or Ctrl/Alt) is released.
        if not (user32.GetAsyncKeyState(0x12) & 0x8000) or not (user32.GetAsyncKeyState(self.s.get("talk_key", 32)) & 0x8000) or not (user32.GetAsyncKeyState(0x11) & 0x8000):
            self.ptt_timer.stop()
            if self.recording:
                self.toggle_record()

    # ---- hotkeys / quit
    def on_hotkey(self, hid: int):
        if hid == 1:
            self.ptt_down()
        elif hid == 2:
            self.toggle_panel()
            if self.isVisible():
                self.raise_(); self.activateWindow()
        elif hid == 3:
            self.emergency_stop()

    def quit(self):
        self.handsfree.off()
        self.closing = True
        self.emergency_stop() if self.task else None
        self.overlay.shutdown()
        self.pill.hide()
        if self.recording:
            ctypes.windll.winmm.mciSendStringW("close ffclip", None, 0, None)
        if self.host:
            self.stop_services()
            QTimer.singleShot(15000, QApplication.quit)
        else:
            QApplication.quit()


def mci(cmd: str):
    if ctypes.windll.winmm.mciSendStringW(cmd, None, 0, None):
        raise RuntimeError("Recording unavailable. Check microphone access in Windows privacy settings.")


def release_input():
    """Key-up every modifier and mouse button that reads as held (backstop after a kill)."""
    class KI(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MI(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class U(ctypes.Union):
        _fields_ = [("ki", KI), ("mi", MI), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", U)]

    items = []
    for vk in (0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            i = INPUT(); i.type = 1; i.ki = KI(vk, 0, 2, 0, 0x05C7D1FE); items.append(i)
    for vk, flag in ((0x01, 0x0004), (0x02, 0x0010), (0x04, 0x0040)):
        if user32.GetAsyncKeyState(vk) & 0x8000:
            i = INPUT(); i.type = 0; i.mi = MI(0, 0, 0, flag, 0, 0x05C7D1FE); items.append(i)
    if items:
        arr = (INPUT * len(items))(*items)
        user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))
