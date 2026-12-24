"""Windows service lifetime, voice, Drive consent and host transport."""
from __future__ import annotations

import ctypes
import json
import os
import queue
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
    "cloud_mode":"Local", "cloud_provider":"gemini", "cloud_models":{"gemini":"gemini-helium"},
    "model": "smart", "mode": "drive", "topmost": True, "takeover": "pause", "strict": False,
    "voice_autorun": False, "redact_typing": False, "log_runs": False, "auto_background": True,
    "max_edge_fast": 1024, "max_edge_smart": 1024, "max_turns": 14, "seconds": 240, "router": True,
    "voice_replies": False,     # answers are read, not heard
    "eyes": True,               # the AI sees the screen and decides what is meant. False: the planner that knows words only, and its fixed rules
}


from .theme import protect as exclude_from_capture
from .common import Voiced, icon, label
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
            out.write(json.dumps(dict(ev="result", t=round(time.time(), 3), task_id=pid, source="watchdog",
                status="stopped" if stopped else "incomplete", reason="host_exit", path=str(code),
                summary="No result was reported")) + "\n")


def load_settings() -> dict:
    """The saved settings, or the last good ones when that file is broken."""
    for file in (SETTINGS_FILE, SETTINGS_FILE.with_suffix(".bak")):
        try:
            return migrate({**DEFAULTS, **json.loads(file.read_text("utf-8-sig"))})
        except Exception:
            pass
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
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus,True)
        box = QFrame(self)
        box.setObjectName("panel")

        lay = QHBoxLayout(box)
        lay.setContentsMargins(14, 6, 6, 6)
        self.dot = QLabel("●")

        self.text = QLabel("Drive active    ·    Esc twice to stop")
        self.text.setTextFormat(Qt.PlainText)
        self.text.setMinimumWidth(260)
        self.stop_button = stop = QPushButton("Stop  Ctrl+Alt+X")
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
        if screen := QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen():     # none when the display is gone
            g = screen.availableGeometry()
            self.move(g.center().x() - self.width() // 2, g.top() + 10)

    def dodge(self):
        """Out of the way for a moment: something that lies under it is to be clicked. Then it comes back."""
        def back():
            if (self.desk.listener.active or self.desk.task) and not self.isVisible() and not self.desk.closing:
                try:
                    exclude_from_capture(self)
                    self.show()
                except RuntimeError:
                    pass                    # Windows cannot hide it from pictures: work without it
        if self.isVisible():
            self.hide()
            QTimer.singleShot(2500, back)


# --------------------------------------------------------------------------- dialogs
CLOSE = {"close", "close it", "close this", "close that", "close the window", "close this window", "close the dialog", "leave", "leave it", "exit",
         "go back", "back", "done", "im done", "finished"}


class Dialog(Voiced, QDialog):
    def __init__(self, parent, title: str):
        super().__init__(parent, Qt.FramelessWindowHint | Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(title)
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


# The speech model on this PC listens for all of them, and only the words are sent. With that turned off, Azure Whisper listens
# for Foundry and Gemini Live for the others. Single recordings always go to the provider.
VOICE_PROVIDERS = ("gemini", "foundry", "openai")
VOICE_HINT = "Open Notepad. Open Gmail in Edge. Open YouTube Music in Edge. Calculator, File Explorer, new tab."


class DriveConsent(Dialog):
    needs = "allow"

    def yes(self):
        self.ok.setChecked(True)
        self.accept()

    def intro(self):
        return ("May I use your mouse and keyboard until I am closed? I can click and type in your apps, and you can say stop at any time. "
                "Shall I? Then please name it: allow. Say “read it” for all of it.")
    def __init__(self, parent):
        super().__init__(parent, "Allow Drive mode for this session?")
        sharing = (("Foundry receives task window images and control labels when needed. The Azure account may be charged." if parent.s.get("cloud_provider")=="foundry" else
                    "OpenAI receives task window images and control labels when needed. Each call is charged to your OpenAI account." if parent.s.get("cloud_provider")=="openai" else "Gemini receives task window images and control labels when needed. Google may charge for each call.") if parent.direct_gemini() else "Approved tasks can share window images and visible labels with your cloud provider."
                   if parent.s.get("cloud_mode")=="Cloud" else "Drive uses your local model on this PC.")
        msg = QLabel(
            "Freefall can move the pointer, click and type in your apps.\n\n"
            "•  Auto can send verified self-addressed drafts and save requested downloads. Other sensitive actions require review.\n"
            "•  It never operates UAC prompts, password or credential windows, command shells or admin windows.\n"
            f"•  {sharing}\n"
            "•  Press Esc twice, click Stop, or use the Emergency stop hotkey (Ctrl+Alt+X) to stop instantly. "
            "Taking over the mouse or keyboard interrupts it.\n\n"
            "Close windows with private information you don't want the model to see.")
        msg.setTextFormat(Qt.PlainText)
        msg.setWordWrap(True)
        msg.setMinimumWidth(460)
        self.lay.addWidget(msg)
        if getattr(getattr(parent,"handsfree",None),"mic",None):
            self.lay.addWidget(QLabel('Say “I authorize Freefall Drive” or “Cancel”.'))
        self.ok = QCheckBox("Allow mouse and keyboard control for this session")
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
    cloud_done = Signal(object, int, object, object)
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
        self.cloud_usage = {}
        self.cloud_mic = None
        self.cloud_sound = None
        self.ready = False
        self.key = ""
        self.loaded_model = None
        self.drive_ok = False     # Drive authorised for this session
        self.reloading = False
        self.recording = False
        from .handsfree import Session
        self.handsfree=Session(self,self.voice_hint)
        from .continuous import Continuous
        from .own import Own
        self.listener=Continuous(self)
        self.own=Own(self)
        from .dictation import Dictation
        from .reach import Reach
        from .remember import Remember
        from .setup import Setup
        self.setup=Setup(self)      # the first start by voice while `on`, and the phrases for settings
        self.reach=Reach(self)
        self.ears=[self.own,self.setup,Remember(self),Dictation(self),self.reach]     # who gets a phrase before the plan does, in this order: see `mine`
        from .private import Private
        self.private=Private(self)  # takes phrases that must be shown, kept and sent nowhere: passwords, codes
        self.ears.insert(1,self.private)
        from .plan import Plan
        self.plan=Plan(self)
        self.outcome=None         # what the task process reported last
        self.launched=self.escaped=self.taken=False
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
        b.line.connect(self.on_cloud_usage)
        b.host_line.connect(self.on_host_line)
        b.host_done.connect(self.on_host_done)
        b.task_done.connect(self.on_task_done)
        b.cloud_done.connect(self.finish_cloud)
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
        self.mic.clicked.connect(self.toggle_microphone)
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
            try:
                json.loads(SETTINGS_FILE.read_text("utf-8-sig"))
                SETTINGS_FILE.replace(SETTINGS_FILE.with_suffix(".bak"))
            except (OSError, ValueError):
                pass
            tmp.replace(SETTINGS_FILE)
        except OSError:
            self.note("I could not save the settings.", "err")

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
        if self.s.get("cloud_mode") == "Cloud":
            return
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
            self.status.setText("● Ready · local services")

            self.note(f"Ready in {time.monotonic() - self.load_t:.0f} s. Cloud requests require your approval.", "ok")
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
        if self.s.get("cloud_mode") == "Cloud" or getattr(self, "_gpu_busy", False):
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
        from ffdrive.window_actions import answered, starts_request
        from ffdrive.intent import followup
        return pending if answered(text,pending[1]) or followup(text,pending[1],starts_request) else None

    def run(self, text: str | None = None):
        task = (text if isinstance(text, str) else self.entry.toPlainText()).strip()
        if not task or not self.inference_ready() or self.task or self.recording or not self.can_run():
            return
        if len(task) > 4000:
            self.note("Please keep the request under 4,000 characters.", "warn")
            return
        if self.start_cloud(task):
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

    def direct_gemini(self):
        return (self.s.get("cloud_mode")=="Cloud" and self.s.get("cloud_provider") in VOICE_PROVIDERS
                and self.s.get(self.s["cloud_provider"]+"_direct_tasks") is True   # a separate yes per destination
                and not self.s.get("private") and not self.s.get("redact_typing"))

    def automatic_drive(self):
        return (self.direct_gemini() and self.s.get("gemini_auto_drive") is True
                and self.mode()=="drive" and self.s.get("allow_drive",True) and self.stoppable())

    emergency_unavailable = False       # another program uses Ctrl+Alt+X

    def stoppable(self):
        """There is a way to stop a task at any moment: the shortcut, or the user's voice."""
        return not self.emergency_unavailable or self.listener.wanted

    @staticmethod
    def simple(text):
        """A command that Windows carries out alone, without the model and without looking at a page."""
        from ffdrive.window_actions import local
        return local(text)

    def untouchable(self, text="", title=True):
        """Why nothing may be done where the user is: a sign-in, an administrator's window. "" when it may.
        The way out of there is always open: another app or window."""
        from ffdrive import winutil, window_actions
        if winutil.input_desktop().lower() != "default":
            return "Windows shows a screen that no app may touch. I go on when it is gone."
        if text and window_actions.leaves(text):
            return ""
        title = title and not (text and self.simple(text))
        front = winutil.info(self.prev_fg) if self.prev_fg and user32.IsWindow(self.prev_fg) else None
        for window in (winutil.foreground(), front):
            if window and window.pid != os.getpid() and (winutil.protected_reason(window) or title and winutil.AUTH_TITLE.search(window.title)):
                return window_actions.barrier(window)
        return ""

    def inference_ready(self):
        if self.s.get("cloud_mode") == "Cloud":
            return self.mode() in ("view", "drive") and not self.s.get("private") and not self.s.get("redact_typing")
        return self.ready or (self.mode() == "view" and self.s.get("cloud_mode") == "Hybrid"
                              and not self.s.get("private") and not self.s.get("redact_typing"))

    def start_cloud(self, text, extra=()):
        """Route an explicitly approved cloud request without starting a local model."""
        from ffdrive.cloud import PROVIDERS, withheld, valid_model, endpoint, CloudError
        from ffdrive.cloud_drive import named_apps
        from ffdrive import winutil
        from .common import Sheet, btn, row

        mode = self.s.get("cloud_mode", "Local")
        desk_mode = self.mode()
        if mode not in ("Cloud", "Hybrid") or self.s.get("private") or self.s.get("redact_typing"):
            return False
        if desk_mode == "background" or (mode == "Hybrid" and desk_mode == "drive"):
            return False
        drive = desk_mode == "drive"
        attached = mode=="Cloud" and not drive and self.share.isChecked()
        seeing = drive and "--see" in extra         # the model that sees the screen gets the words as they are, and finds the way out of a closed window itself

        def closed():
            return "" if seeing and winutil.input_desktop().lower() == "default" else self.untouchable(text if drive else "")
        previous = self.continuation_for(text) if drive and not seeing else None
        if previous:
            from ffdrive.intent import fill_answer
            text = fill_answer(previous[0], previous[1], text)
        if why := withheld(text):
            self.note(why, "warn")
            return True
        self.track_foreground()
        if self.prev_fg and not user32.IsWindow(self.prev_fg):
            self.prev_fg = 0
        if drive and not self.prev_fg:
            # Nothing is in front, for example just after a window closed: the next window that is open, or else the desktop.
            from ffdrive.window_actions import app_windows
            self.prev_fg = next((w.hwnd for w in app_windows(os.getpid()) if not user32.IsIconic(w.hwnd) and not winutil.protected_reason(w)), 0)
        original_focus = self.prev_fg
        source = winutil.info(original_focus) if original_focus else None
        if why := closed():
            self.note(why, "warn")
            return True

        provider = self.s.get("cloud_provider")
        model = self.s.get("cloud_models", {}).get(provider)
        if provider not in PROVIDERS or not valid_model(model):
            self.note("Choose a cloud provider and model in Settings → Models.", "warn")
            return True
        if (drive or attached) and PROVIDERS[provider].protocol in ("cohere", "perplexity"):
            self.note("Choose a provider and model with image support for Cloud Drive.", "warn")
            return True
        try:
            base = endpoint(provider, self.s.get("cloud_endpoints", {}).get(provider, ""))
            from ffdrive.cloud import credential
            if not credential(provider,base) and not (drive and self.simple(text)):
                self.note("I have no key for the planner yet. Somebody has to paste it once, in Settings, under Models. Opening, scrolling and typing work without it.", "warn")
                return True
        except CloudError as exc:
            self.note(str(exc), "warn")
            return True

        self.generation += 1
        generation = self.generation
        if drive and not self.drive_ok:
            if not self.automatic_drive() and not DriveConsent(self).exec():
                return True
            if generation != self.generation:
                return True
            self.drive_ok = True
            self.update_drive_banner()

        if attached and (not source or not source.exe or source.pid==os.getpid()):
            self.note("Switch to the window you want to share, then press Ctrl+Alt+F.", "warn")
            return True
        name = PROVIDERS[provider].name
        destination = base if not PROVIDERS[provider].base else name
        if provider == "openrouter":
            destination += " and the model host it routes to"
        apps = named_apps(text) if drive else set()
        if drive and source:
            if source.exe:
                apps.add(source.exe)
        if drive and not apps:
            apps.add("explorer.exe")
        disclosure = (f"Send the request, visible control labels and redacted window screenshots to {destination} "
                      f"using {model}? Screenshots may show visible document contents. "
                      f"Approved apps: {', '.join(sorted(apps))}. Multiple calls may be billed."
                      if drive else f"Send the text below to {destination} using {model}? The provider may charge.")
        if attached:
            disclosure = (f"Send one image of {source.exe} and your question to {destination} using {model}? "
                          "Visible documents may be included. This request may be billed.")
            from ffdrive.cloud_drive import window_ticket
            ticket = window_ticket(source)
        if not self.direct_gemini():
            prompt = Sheet(self, "Review Drive task" if drive else "Ask about this window" if attached else "Review question", 506, 334)
            prompt.lay.addWidget(label(disclosure, wrap=True))
            preview = QPlainTextEdit(text)
            preview.setReadOnly(True)
            prompt.lay.addWidget(preview)
            row(prompt.lay, btn("Cancel", prompt.reject), None, btn("Start task" if drive else "Send once", prompt.accept, "run"))
            QTimer.singleShot(self.patience(20) * 1000, prompt.reject)
            if not prompt.exec():
                return True
        if self.generation != generation or self.mode() != desk_mode or not self.can_run():
            return True
        self.track_foreground()
        source = winutil.info(original_focus) if original_focus else None
        if not seeing and (self.prev_fg != original_focus or original_focus and not source) or closed():
            self.note("The active window changed. Run the request again.", "warn")
            return True
        if drive:
            self.begin_task(text)
            self.pending_q = None
            self.entry.clear()
            self.handsfree.previous = ""
            self.last_task = self.last_request = text
            self.t_start = time.monotonic()
            try:
                self.run_host(text, "drive", cloud=(provider, model, base, apps), extra=extra)
                self.launched = True
            except OSError:
                self.note("Could not start the Cloud Drive executor.", "err")
            self.controls()
            return True
        job = {"kind": "answer", "provider": provider,
               "endpoint": base, "model": model, "text": text}
        if attached:
            if not source or ticket != window_ticket(source):
                self.note("The window changed. Review it before sharing again.", "warn")
                return True
            job.update(kind="window", ticket=ticket)
            self.share.setChecked(False)
        self.run_cloud_job(job, generation, original_focus, text, name)
        return True

    def start_step(self, kind, arg, **mark):
        """Write, type or press for the plan. Windows does it: no model, no picture, nothing leaves the PC."""
        from ffdrive.mind import LOCAL
        self.track_foreground()
        # A sign-in page is closed to the model. The user may point at its fields: nothing of such a step leaves the PC.
        if why := self.untouchable(title=kind not in LOCAL):
            self.note(why, "warn")
            return
        if not self.can_run():
            return
        self.generation += 1
        self.drive_ok = True
        self.update_drive_banner()
        self.begin_task(self.plan.title or kind)
        if kind not in LOCAL:
            self.pending_q = None       # else the task that asked still waits
        self.last_task = self.last_request = self.plan.title
        self.t_start = time.monotonic()
        try:
            self.run_host("", "drive", step=dict(kind=kind, arg=arg, **mark))
            self.launched = True
        except OSError:
            self.note("Could not start typing.", "err")
        self.controls()

    def run_cloud_job(self, job, generation, original_focus, display, name):
        try:
            proc = sp.Popen([str(BRAIN_PY), "-I", "-B", str(ROOT / "ffdrive/cloud_worker.py")],
                            stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL, encoding="utf8",
                            creationflags=NOWIN, cwd=str(ROOT))
        except OSError:
            self.note("Could not start the cloud worker.", "err")
            return
        self.begin_task(display)
        self.entry.clear()
        self.handsfree.previous = ""
        self.task, self.task_kind = proc, "cloud"
        self.render()
        self.task_status.setText(f"● Waiting for {name}…")
        self.controls()

        def read():
            try:
                limit = 40 if job["kind"] == "voice" else 65
                output, _ = proc.communicate(json.dumps(job) + "\n", timeout=limit)
                result = json.loads(output)
            except sp.TimeoutExpired:
                proc.kill()
                proc.communicate()
                result = {"error": "Cloud inference timed out. The provider may still charge for it."}
            except (ValueError, OSError):
                result = {"error": "Cloud inference stopped or failed."}
            context = {key: value for key, value in job.items() if key != "audio"}
            self.bus.cloud_done.emit(proc, generation, context, (result, original_focus))

        threading.Thread(target=read, daemon=True).start()

    def record_cloud_usage(self, meters):
        for field, value in meters.items():
            self.cloud_usage[field] = self.cloud_usage.get(field, 0) + value
        if meters:
            totals = self.s.setdefault("cloud_usage", {})
            for period, date in (("daily", time.strftime("%Y-%m-%d")), ("monthly", time.strftime("%Y-%m"))):
                total = totals.get(period, {})
                if total.get("date") != date:
                    total = totals[period] = {"date": date}
                for field, value in meters.items():
                    total[field] = total.get(field, 0) + value
            self.save()

    def on_cloud_usage(self, event):
        if event.get("ev") == "cloud_usage":
            self.record_cloud_usage(event.get("usage", {}))

    def finish_cloud(self, proc, generation, job, outcome):
        if self.task is not proc:
            return
        result, original_focus = outcome
        self.record_cloud_usage(result.get("usage", {}))
        if self.generation != generation or self.closing or self.handsfree.interrupted is not None:
            self.on_task_done(1)
            return
        error = result.get("error")
        if (error and job["kind"] == "answer" and self.s.get("cloud_mode") != "Cloud"
                and self.s.get("cloud_local_fallback")
                and self.ready and self.mode() == "view"):
            self.task = None
            self.last_task = self.last_request = job["text"]
            self.t_start = time.monotonic()
            self.note("Cloud request failed. Trying the local View model.", "warn")
            self.result = None
            try:
                self.run_host(job["text"], "view", isolated=True)
            except OSError:
                error = "Cloud inference failed and local View could not start."
            if self.task:
                return
        if not error and job["kind"] == "voice":
            if job.get("transcribe_only"):
                from ffdrive.cloud import permits_text
                transcript = result.get("transcript", "")
                if permits_text(transcript):
                    self.entry.setPlainText(transcript)
                    self.track_foreground()
                    if (self.automatic_drive() and self.prev_fg == original_focus and
                            self.s.get("gemini_auto_voice") and self.can_run()):
                        # Hand the finished recording over to the same typed command path.
                        # A cancelled generation never reaches this branch.
                        self.task = None
                        self.task_kind = ""
                        self.active_task = ""
                        self.result = None
                        self.controls()
                        self.run(transcript)
                        if not self.task and not self.closing:
                            self.show()
                        return
                    self.result = ("Voice command", "Review the transcription, then run the command.")
                else:
                    self.result = ("What happened", "No shareable command was transcribed.")
            else:
                self.result = ("Gemini Live", result.get("answer") or "Voice response")
                self.play_cloud_audio(result.get("audio", ""))
            self.on_task_done(0)
            return
        response = error or result.get("answer", "No response.")
        self.handsfree.handle_reply({"ev": "result", "summary": response})
        self.result = ("What happened" if error else "Cloud answer", response)
        self.on_task_done(1 if error else 0)

    keep_spare, spare = False, None

    @staticmethod
    def host_env():
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FREEFALL_",))}
        env["NO_PROXY"] = "127.0.0.1,localhost"
        return env

    def open_host(self, args, env):
        p = sp.Popen([str(BRAIN_PY), "-I", "-B", str(ROOT / "ffdrive" / "host.py"), *args], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE,
                        text=True, encoding="utf8", errors="replace", creationflags=NOWIN, env=env, cwd=str(ROOT))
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
        if self.keep_spare and not self.closing and not (self.spare and self.spare.poll() is None):
            try:
                self.spare = self.open_host(["--standby"], self.host_env())
            except OSError:
                self.spare = None

    def take_host(self, args, env):
        """The waiting task process with this task, or a new one."""
        p, self.spare = self.spare, None
        if self.keep_spare:
            QTimer.singleShot(500, self.ready_host)
        if not (p and p.poll() is None):
            p = self.open_host(["--standby"], env)
        p.orders.put(dict(args=args, env=env))      # never on the command line: other programs can read that
        return p

    def run_host(self, task: str, mode: str, *, cloud=None, isolated: bool = False, step=None, extra=()):
        model = self.loaded_model or ((self.s.get("model") or "smart") if cloud or step else None)
        if not model:
            return
        cfg = PROFILES[model]["config"]
        edge = self.s.get("max_edge_"+model,PROFILES[model]["edge"])
        args = ["--config", cfg, "--mode", mode,
                "--text", task, "--max-edge", str(edge), "--ui-pid", str(os.getpid()),
                "--takeover", self.s["takeover"], "--max-turns", str(self.s["max_turns"]),
                "--seconds", str(self.s["seconds"])]
        args += ["--generation",str(self.generation),"--flight", "--pace", str(self.s.get("speed", 1))]
        if cloud:
            provider, cloud_model, base, apps = cloud
            args += ["--cloud-provider", provider, "--cloud-model", cloud_model, "--cloud-endpoint", base,
                     "--cloud-apps", *sorted(apps)]
        args += extra
        if step:
            args.append("--step")       # what to write follows over the pipe, not on the command line
        if mode == "drive" and self.s.get("benchmark_planner"):
            args.append("--benchmark-planner")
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
        if self.s.get("log_runs") and not isolated:
            args.append("--log-runs")
        hist = getattr(self, "history", [])[-6:] if self.s.get("memory", False) and not self.s.get("private") else []
        import re
        if cloud or isolated or step:
            hist = []
        if hist and getattr(self,"resume_source",""):
            args+=["--source",self.resume_source]
        if hist and getattr(self,"document","") and re.search(r"\b(?:it|that|this document)\b",task,re.I):
            args+=["--document",self.document]
        if hist:
            args += ["--context", json.dumps(hist, ensure_ascii=False)]
        p = self.take_host(args, self.host_env())
        self.task, self.task_kind = p, mode
        self.outcome, self.escaped, self.taken = None, False, False
        if step:
            self.send(dict(cmd="step", **step))
        self.render()
        self.watch_task(p, args)
        self.task_status.setText("● Working…")

        if mode == "drive":
            self.pill.text.setText("Mic on   ·   Working" if self.listener.active else ("Sharing with "+provider+"    ·    " if cloud else "Drive active    ·    ")+"Esc twice to stop")
            self.pill.place()
            exclude_from_capture(self.pill)
            self.pill.show()
            self.hide()

        generation=self.generation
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
                    self.bus.line.emit(dict(event,generation=generation))
                except (ValueError, TypeError):
                    self.bus.line.emit({"ev":"log","msg":"Invalid task event","generation":generation})
            code = p.wait()
            if not reported:
                stopped = generation != self.generation
                try:
                    record_lost_result(p.pid, mode, code, stopped)
                except OSError:
                    pass            # a full disk must not keep the task “running”
                self.bus.line.emit(dict(ev="result", generation=generation, status="stopped" if stopped else "failed",
                    reason="host_exit", summary="Stopped." if stopped else
                    "The task ended before it reported a result. Check the window before trying again."))
            self.bus.task_done.emit(code)

        def errs():
            for line in p.stderr:
                if line.strip():
                    self.bus.line.emit({"ev":"stderr","msg":"Task diagnostic","generation":generation})

        threading.Thread(target=read, daemon=True).start()
        threading.Thread(target=errs, daemon=True).start()

    def watch_task(self, p, args):
        """End a task process that takes too long. A task inside apps may take long, as long as it reports something."""
        self.alive = began = time.monotonic()
        most, silence = (3660, 120) if "--see" in args else (900, 120) if "--inside" in args else (max(1, int(self.s["seconds"])) + 10, float("inf"))

        def check():
            if self.task is not p or p.poll() is not None:
                return
            now = time.monotonic()
            if self.confirmation:
                self.alive = now        # a question to the user may stand for a while
            if now - began < most and now - self.alive < silence:
                return QTimer.singleShot(5000, check)
            self.stop_task(voice=self.listener.active)
            self.outcome = dict(status="failed", summary="That took too long, so I stopped it.")
            self.note("The task timed out. No action will be replayed.", "warn")
        QTimer.singleShot(5000, check)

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
            if hasattr(p, "orders"):
                return p.orders.put(obj)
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
        if self.task_kind in ("background", "cloud") and p.poll() is None:
            p.terminate()

        def finish():
            if p.poll() is None:
                p.kill()
                release_input()
        QTimer.singleShot(1500, finish)
        self.note("Stopping…", "warn", aloud=False)        # they hear “Stopped.”, or what is done instead

    def emergency_stop(self):
        """Stop everything now: the task, held keys and buttons, and end the Drive session."""
        self.generation+=1
        self.end_modes()
        self.plan.halt()
        self.listener.voice.hush()          # the microphone stays on: the voice may be all that the user has
        self.stop_gemini_audio()
        p = self.task
        if p:
            self.send({"cmd": "stop"})
            if self.task_kind == "cloud" and p.poll() is None:
                p.kill()
            else:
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
    def gemini_voice_ready(self):
        return (self.s.get("cloud_mode") == "Cloud" and self.s.get("cloud_provider") in VOICE_PROVIDERS
                and self.inference_ready())

    def live_engine(self):
        """Who hears the live microphone: "local", "azure" or "gemini"."""
        if self.listener.active:
            return self.listener.engine
        if self.s.get("local_voice", True):
            return "local"
        return "azure" if self.s.get("cloud_provider") == "foundry" else "gemini"

    def continuous_enabled(self):
        return (self.gemini_voice_ready() and self.s.get("gemini_continuous",True)
                and (self.live_engine() != "gemini" or self.s.get("gemini_send_voice_on_finish",False)))

    def toggle_microphone(self):
        if self.listener.wanted or self.listener.active or self.continuous_enabled():
            self.listener.toggle()
        elif self.gemini_voice_ready():
            self.toggle_gemini_recording()
        elif self.s.get("cloud_mode") != "Cloud":
            self.handsfree.toggle()

    left = 0.0          # when a window of Freefall was closed by voice

    def mine(self, text):
        """Whether one of Freefall's own listeners took this phrase. The plan gets everything else."""
        from ffdrive.mind import STOP, bare
        from .dictation import Dictation
        if self.private and self.private.on:
            self.private.take(text)     # typed into the panel: no more kept or shown than what is said
            return True
        sheet = QApplication.activeModalWidget()
        if bare(text) in STOP:
            if sheet and not self.confirmation and hasattr(sheet, "reject"):
                sheet.reject()
                self.left = time.monotonic()
            return False                # the plan stops everything, and tells each listener
        # A mode that is on goes first, but an open question of Freefall itself goes before it. Dictation takes every word, so numbers and scrolling go before that.
        modes = self.ears if self.own.question else sorted(self.ears, key=lambda ear: 2 if not getattr(ear, "on", False) else isinstance(ear, Dictation))
        for ear in self.ears[:1] if self.confirmation or sheet else modes:
            if ear.hear(text):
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
            self.left = 0.0             # it was meant for my window. Said once more it is meant for the one behind it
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

    def stop_gemini_audio(self):
        if self.cloud_mic is not None:
            self.cloud_mic.close()
            self.cloud_mic = None
            self.cloud_pcm.clear()
            self.cloud_mic_timer.stop()
            self.recording = False
        if self.cloud_sound is not None:
            import winsound
            path = self.cloud_sound
            self.cloud_sound = None
            try:
                winsound.PlaySound(None, 0)
            finally:
                path.unlink(missing_ok=True)

    def play_cloud_audio(self, encoded):
        if not encoded:
            return
        import base64
        import wave
        import winsound
        self.stop_gemini_audio()
        pcm = base64.b64decode(encoded)
        fd, name = tempfile.mkstemp(prefix="freefall-gemini-", suffix=".wav")
        path = Path(name)
        try:
            with os.fdopen(fd, "wb") as file, wave.open(file, "wb") as wav:
                wav.setparams((1, 2, 24000, 0, "NONE", ""))
                wav.writeframes(pcm)
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (OSError, RuntimeError):
            path.unlink(missing_ok=True)
            return
        self.cloud_sound = path

        def playback_done():
            if self.cloud_sound == path:
                self.stop_gemini_audio()
                self.controls()
        QTimer.singleShot(int(len(pcm) / 48) + 500, playback_done)

    def toggle_gemini_recording(self):
        import base64
        from .common import Sheet, btn, row
        from .live_voice import Microphone
        from ffdrive import winutil
        if self.cloud_mic is not None:
            try:
                self.cloud_pcm.extend(self.cloud_mic.read(last=True))
                pcm = bytes(self.cloud_pcm[:640000])
            except OSError:
                pcm = b""
            self.stop_gemini_audio()
            self.controls()
            if len(pcm) < 3200 or not self.gemini_voice_ready() or not self.can_run():
                return
            generation = self.generation
            desk_mode = self.mode()
            azure = self.s.get("cloud_provider") == "foundry"
            if not self.s.get("foundry_direct_tasks" if azure else "gemini_send_voice_on_finish"):
                prompt = Sheet(self, f"Send this recording to {'Foundry' if azure else 'Gemini'}?", 420, 190)
                prompt.lay.addWidget(label(("Your Azure account" if azure else "Google") + " receives the recorded audio and may charge for this turn. Cancel if you spoke private information.", wrap=True))
                row(prompt.lay, btn("Cancel", prompt.reject), None, btn("Send once", prompt.accept, "run"))
                QTimer.singleShot(self.patience(20) * 1000, prompt.reject)
                if not prompt.exec():
                    return
            if (self.generation != generation or self.mode() != desk_mode
                    or not self.gemini_voice_ready() or not self.can_run()
                    or not self.can_share_voice(winutil)):
                return
            self.run_cloud_job({"kind": "voice", "provider": "foundry" if azure else "gemini", "audio": base64.b64encode(pcm).decode("ascii"),
                                "transcribe_only": azure or desk_mode == "drive"},
                               generation, getattr(self,"recording_focus",self.prev_fg), "Foundry voice" if azure else "Gemini Live voice", "Foundry Whisper" if azure else "Gemini Live 1")
            return
        if self.task or self.recording or not self.can_run():
            return
        if not self.can_share_voice(winutil):
            self.note("Switch away from the protected window to use voice.", "warn")
            return
        from ffdrive.cloud import CloudError, credential, endpoint
        try:
            if self.s.get("cloud_provider") == "foundry":
                from ffdrive.foundry import config
                config()      # reports a missing file or setting before recording starts
            elif not credential("gemini", endpoint("gemini")):
                self.note("Save your Gemini API key in Settings → Models first.", "warn")
                return
        except (CloudError, OSError) as exc:
            self.note(str(exc) if self.s.get("cloud_provider") == "foundry" else
                      "Could not read the Gemini key from Windows Credential Manager.", "warn")
            return
        self.stop_gemini_audio()
        try:
            self.cloud_mic = Microphone()
        except OSError:
            self.note("The microphone is unavailable.", "err")
            return
        self.generation += 1
        self.recording_focus = self.prev_fg
        self.cloud_pcm = bytearray()
        self.cloud_record_deadline = time.monotonic() + 20
        if not hasattr(self, "cloud_mic_timer"):
            self.cloud_mic_timer = QTimer(self, interval=50, timeout=self.poll_gemini_recording)
        self.cloud_mic_timer.start()
        self.recording = True
        self.controls()

    def can_share_voice(self, winutil):
        self.track_foreground()
        source = winutil.info(self.prev_fg) if self.prev_fg else None
        return (winutil.input_desktop().lower() == "default"
                and (not self.prev_fg or (source and not winutil.protected_reason(source)
                                         and not winutil.AUTH_TITLE.search(source.title))))

    def poll_gemini_recording(self):
        if self.cloud_mic is None:
            return
        try:
            self.cloud_pcm.extend(self.cloud_mic.read())
        except OSError:
            self.stop_gemini_audio()
            self.note("Microphone capture stopped.", "err")
            self.controls()
            return
        if len(self.cloud_pcm) >= 640000 or time.monotonic() >= self.cloud_record_deadline:
            self.stop_gemini_audio()
            self.ptt_timer.stop()
            self.note("The recording reached 20 seconds and was discarded. Try a shorter request.", "warn")
            self.controls()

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
        if self.listener.active or self.continuous_enabled():
            self.listener.toggle()
            return
        if self.gemini_voice_ready():
            if not self.recording and not self.task:
                self.toggle_gemini_recording()
                if self.recording:
                    self.ptt_timer.start()
            return
        if self.s.get("cloud_mode") == "Cloud":
            return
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
                if self.cloud_mic is not None:
                    self.toggle_gemini_recording()
                else:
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

    def restart(self):
        """The watcher starts Freefall again."""
        from .watch import AGAIN
        self.ending = AGAIN
        self.quit()

    ending = 0

    def back_again(self, was):
        """After a crash: say so, and what was interrupted. Nothing is repeated without being asked."""
        self.note("I had a problem and started again." + (f" I was working on this: {was}. Tell me if I should do it again." if was else ""), "warn")

    def quit(self):
        self.listener.shut()
        self.stop_gemini_audio()
        self.handsfree.off()
        self.closing = True
        if self.spare and self.spare.poll() is None:
            self.spare.kill()
        self.emergency_stop() if self.task else None
        self.overlay.shutdown()
        self.pill.hide()
        if self.recording:
            ctypes.windll.winmm.mciSendStringW("close ffclip", None, 0, None)
        if self.host:
            self.stop_services()
            QTimer.singleShot(15000, lambda: QApplication.exit(self.ending))
        else:
            QApplication.exit(self.ending)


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
