"""Floating command bar and expandable task activity."""
import time
from datetime import datetime
from PySide6.QtCore import QEvent, QTimer, Qt, QRectF, QSize
from PySide6.QtGui import QCursor, QPainter, QPalette, QPen, QColor
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QLineEdit,
    QPlainTextEdit, QWidget, QFrame, QSizePolicy)
from .runtime import Runtime
from .common import btn, frame, layout, row, label, clear, scroll, icon, runs, stylesheet
from .theme import protect, backdrop, draw_text


class Ask(QLineEdit):
    toPlainText = QLineEdit.text
    setPlainText = QLineEdit.setText


class Timeline(QFrame):
    def __init__(self,t):
        super().__init__()
        self.t = t
        self.setObjectName("card")

    def paintEvent(self,e):
        super().paintEvent(e)
        if self.height()>84:
            p=QPainter(self)
            p.setPen(self.t.p.hairlineStrong)
            p.drawLine(18,53,18,self.height()-22)
            p.end()


class Glyph(QWidget):
    def __init__(self, t, state):
        super().__init__()
        self.t, self.state = t, state
        self.setFixedSize(16, 18)
        self.setAccessibleName(state)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, s = self.t.p, self.state
        p.setPen(Qt.NoPen)
        if isinstance(self.parentWidget(),Timeline):
            p.setBrush(c.surfaceSunken)
            p.drawEllipse(QRectF(0,1,16,16))
        if s in ("waiting", "todo"):
            p.setPen(QPen(c.hold if s == "waiting" else c.ink3, 2 if s == "waiting" else 1))
            p.drawEllipse(QRectF(2, 3, 12, 12))
        else:
            color = QColor(c.cutaway if s == "failed" else c.canopy)
            fill = QColor(color)
            fill.setAlpha(42)
            p.setBrush(fill)
            p.drawEllipse(QRectF(0, 1, 16, 16))
            if s == "active":
                p.setBrush(color)
                p.drawEllipse(QRectF(5, 6, 6, 6))
            else:
                draw_text(p, QRectF(0, 0, 16, 18), "×" if s == "failed" else "✓", color, "label")
        p.end()


class Desk(Runtime):
    def _build(self):
        from .overlay import Overlay
        self.overlay = Overlay(self)
        self.setFixedWidth(min(556, self.screen().availableGeometry().width()-16))
        self.resize(self.width(), 168)
        self.floating = self.s.get("floating", False)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.confirmation = None
        self.answer = ""
        self.steps = []
        self.active_task = ""
        self.result = None
        self.last_mode = None
        self.panel = frame("panel")
        layout(self).addWidget(self.panel)
        l = layout(self.panel, gap=8, inset=14)
        self.mark = label("")
        self.status = label("Not connected", "muted")
        self.dot = label("●")
        self.gear = btn("\uE713", hint="Settings")
        self.gear.setStyleSheet("font-family:'Segoe Fluent Icons'; font-size:14px;")
        self.pin = btn("↗", self.float_toggle, hint="Float or dock")
        self.model_hint = btn("", self.open_models, hint="Change provider or model")
        self.history_btn = btn("History", self.open_history)
        self.close_btn = btn("✕", self.hide, hint="Hide Freefall   Ctrl+Alt+F")
        row(l, self.mark, label("Freefall", "title"), self.dot, self.status, None,
            self.model_hint, self.history_btn, self.pin, self.gear, self.close_btn, gap=6)
        self.notice = frame()
        n = layout(self.notice, inset=8)
        self.problem = label("Start the local brain to ask a question.", "muted", True)
        self.power = btn("Load")
        row(n, (self.problem, 1), self.power)
        self.model = QComboBox()
        from ffdrive.profiles import IDS, PROFILES
        self.model.addItems([p["label"]+"  ·  "+p["alias"] for p in PROFILES.values()])
        self.model.setCurrentIndex(IDS.index(self.s["model"]))
        n.addWidget(self.model)
        l.addWidget(self.notice)
        self.ask = frame("ask")
        self.ask.setFixedHeight(54)
        self.mic = btn("\ue720", name="mic", hint="Start hands-free listening")
        self.mic.setFixedSize(34, 34)
        self.entry = Ask()
        self.entry.setMaxLength(4000)
        self.entry.setObjectName("entry")
        self.entry.setPlaceholderText("Ask Freefall to do something")
        self.entry.setAccessibleName("Ask Freefall")
        self.entry.installEventFilter(self)
        self.entry.returnPressed.connect(self.run)
        self.run_btn = btn("↑", name="run", hint="Run   Enter")
        self.run_btn.setFixedSize(36, 36)
        self.run_btn.setStyleSheet("font-size:20px;padding:0;border-radius:18px")
        h = layout(self.ask, True, 10, 8)
        h.addWidget(self.mic)
        h.addWidget(self.entry, 1)
        h.addWidget(self.run_btn)
        l.addWidget(self.ask)
        self.hint = label("", "muted")
        self.modes = QButtonGroup(self)
        self.mode_btns = {}
        seg = frame("segments")
        h = layout(seg, True, 2, 3)
        for key in ("view", "background", "drive"):
            b = btn(key.title(), name="seg")
            b.setCheckable(True)
            self.modes.addButton(b)
            self.mode_btns[key] = b
            h.addWidget(b, 1)
        self.mode_btns.get(self.s["mode"], self.mode_btns["view"]).setChecked(True)
        self.share = btn("Include window", name="seg", hint="Attach one window to your next typed question")
        self.share.setCheckable(True)
        self.share.setFixedWidth(114)
        self.share.toggled.connect(self.update_drive_banner)
        self.benchmark = btn("Benchmark", name="seg", hint="Use model planning for every Drive step")
        self.benchmark.setCheckable(True)
        self.benchmark.setFixedWidth(112)
        self.benchmark.clicked.connect(self.toggle_benchmark)
        seg.setFixedHeight(32)
        self.seg = seg
        self.emerg = btn("Ctrl+Alt+X", name="stop", hint="Emergency stop")
        self.stop_btn = btn("■  Stop", name="stop")
        row(l, seg, self.share, self.benchmark, None, self.hint, self.emerg, self.stop_btn)
        self.app_row = QWidget()
        h = layout(self.app_row, True)
        self.app_pick = QComboBox()
        self.app_pick.setPlaceholderText("Choose an app")
        self.refresh_btn = btn("↻", hint="Refresh running apps")
        h.addWidget(self.app_pick, 1)
        h.addWidget(self.refresh_btn)
        l.addWidget(self.app_row)
        self.drive_banner = label("", "muted", True)
        self.drive_banner.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed)
        l.addWidget(self.drive_banner)
        self.activity = scroll(l)
        self.activity_area = l.itemAt(l.count()-1).widget()
        self.confirm_box = frame()
        cb = layout(self.confirm_box, inset=9)
        self.explain = QPlainTextEdit()
        self.explain.setReadOnly(True)
        self.explain.setFixedHeight(76)
        self.clock = label("", "muted")
        self.allow = btn("Now", lambda: self.decide(True), "run")
        cb.addWidget(self.explain)
        row(cb, self.clock, None, btn("Cancel", self.cancel_confirm), self.allow)
        self.confirm_box.hide()
        l.addWidget(self.confirm_box)
        self.logs = QPlainTextEdit(self)
        self.logs.setMaximumBlockCount(500)
        self.logs.hide()
        self.gpu = label("")
        self.latency = label("")
        self.task_status = label("")
        self.timer = QTimer(self, interval=200, timeout=self.tick)
        self.timer.start()
        self.theme.changed.connect(self.restyle)
        self.restyle()
        self.render()

    def restyle(self):
        t = self.theme
        app = QApplication.instance()
        app.setStyleSheet(stylesheet(t))
        shades = app.palette()              # sliders and marked text take the accent colour of Windows otherwise
        for role, color in ((QPalette.Accent, t.p.canopy), (QPalette.Highlight, t.p.canopy), (QPalette.HighlightedText, t.p.surface)):
            shades.setColor(role, color)
        app.setPalette(shades)
        app.setWindowIcon(icon(t))
        self.tray.setIcon(icon(t, "working" if self.drive_ok else "idle"))
        self.pill.hasten()
        self.mark.setPixmap(icon(t).pixmap(19, 19))
        self.panel.setStyleSheet("")
        self.controls()

    def eventFilter(self, obj, e):
        if obj is self.entry and e.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.ask.setProperty("active", e.type() == QEvent.FocusIn)
            self.ask.style().polish(self.ask)
        return super().eventFilter(obj, e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.confirmation:
                self.cancel_confirm()
            elif self.pending_q:
                self.stop_task()
            elif not self.task:
                self.hide()
        else:
            super().keyPressEvent(e)

    def float_toggle(self):
        self.floating = not self.floating
        self.s["floating"] = self.floating
        self.save()
        self.anchor()

    def mousePressEvent(self, e):
        if e.position().y() < 50 and e.button() == Qt.LeftButton:
            self.floating = True
            self.windowHandle().startSystemMove()

    def anchor(self):
        self.pin.setText("↙" if self.floating else "↗")
        screen = self.screen() if self.floating else QApplication.screenAt(QCursor.pos())
        a = (screen or QApplication.primaryScreen()).availableGeometry()
        expanded = not self.activity_area.isHidden()
        self.panel.layout().activate()
        self.layout().activate()
        height = self.panel.layout().minimumSize().height() + 2
        target = min(a.height()-24, max(height, 462 if expanded else 0))
        if self.floating and getattr(self, "placed", False):
            x, y = self.x(), min(self.y(), a.bottom()-target-10)
        else:
            x, y = a.center().x()-self.width()//2, a.bottom()-target-20
        self.setGeometry(max(a.left(),min(a.right()-self.width(),x)),max(a.top(),y),self.width(),target)

    def toggle_panel(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.entry.setFocus()

    def show(self):
        if not self.preview and not self.isVisible():
            self.track_foreground()
        if not self.isVisible() and (not self.floating or not getattr(self, "placed", False)):
            self.anchor()
            self.placed = True
        protect(self)
        super().show()
        QTimer.singleShot(0,self.anchor)

    def mode_changed(self):
        if self.mode()=="background" and self.s.get("cloud_mode")=="Cloud":
            self.mode_btns["view"].setChecked(True)
        if self.mode() == "drive" and not self.s.get("allow_drive", True):
            self.mode_btns["view"].setChecked(True)
        m = self.mode()
        if m != self.last_mode:
            self.plan.halt()
            self.listener.end()
            self.share.setChecked(False)
            self.drive_ok = False
            self.history = []
            self.document=""
            self.file_source=""
            self.handsfree.previous=""
            self.pending_q = None
            self.last_mode = m
        self.s["mode"] = m
        private = m == "background" or self.s.get("private", False)
        self.app_row.setVisible(private)
        if private and not self.preview:
            self.refresh_apps()
        self.update_drive_banner()
        self.controls()
        self.save()

    def set_apps(self, names):
        cur = self.app_pick.currentText() or self.s.get("private_app", "")
        self.app_pick.clear()
        self.app_pick.addItems(names)
        self.app_pick.setCurrentIndex(self.app_pick.findText(cur))

    def toggle_benchmark(self, enabled):
        self.s["benchmark_planner"] = bool(enabled)
        self.save()
        self.update_drive_banner()

    def update_drive_banner(self):
        drive = self.mode() == "drive"
        cloud = self.s.get("cloud_mode") == "Cloud"
        self.benchmark.setVisible(drive)
        self.benchmark.setChecked(bool(self.s.get("benchmark_planner")))
        self.benchmark.setText("✓ Benchmark" if self.benchmark.isChecked() else "Benchmark")
        self.share.setVisible(cloud and self.mode()=="view")
        self.share.setText("✓ Window" if self.share.isChecked() else "+ Window")
        self.share.setFixedWidth(91)
        if not self.pending_q:
            self.entry.setPlaceholderText("What should I do on your computer?" if drive else
                "Ask about this window…" if self.share.isChecked() else "Ask a question…" if self.mode()=="view" else "Describe a task…")
        self.drive_banner.setText("Model benchmark · A fresh window image for each planning turn" if
            drive and cloud and self.s.get("benchmark_planner") else
            "Drive uses your mouse and keyboard. Press Esc twice to stop." if drive else
            "One window image with your next typed question. Voice uses audio only." if self.share.isChecked() else
            "Text only · Add a window to ask about your screen." if cloud else
            "Answers only. You do the clicking." if self.mode()=="view" else "Works in one app without moving the pointer.")
        if cloud and not self.inference_ready():
            self.drive_banner.setText("Cloud sharing paused")
        elif self.direct_gemini():
            owner = {"foundry":"Foundry","openai":"OpenAI"}.get(self.s.get("cloud_provider"),"Gemini")
            self.drive_banner.setText(("Auto Drive" if self.automatic_drive() else "Drive") +
                f"   ·   {owner} receives task windows and labels   ·   Esc twice to stop" if drive else
                f"{owner} receives your question and one window image." if self.share.isChecked() else
                f"{owner} receives text only. Add a window to share an image.")
        self.tray.setIcon(icon(self.theme, "working" if self.drive_ok else "idle"))

    def can_run(self):
        if self.mode() != "view" and not self.stoppable():
            self.note("Another program uses Ctrl+Alt+X, so you could not stop me. Turn the microphone on: then “stop” works.", "err")
            return False
        if self.confirmation or self.preview:
            return False
        if QApplication.activeModalWidget() is not None:
            return False
        if self.mode() == "drive" and not self.s.get("allow_drive", True):
            return False
        if not self.app_row.isHidden() and not self.app_pick.currentText():
            self.note("Choose the app to share first.", "warn")
            return False
        if self.pending_q and time.monotonic()-self.pending_q[2] >= 600:
            self.stop_task()
            self.note("This question expired. Start the task again.", "warn")
            return False
        return True

    def controls(self):
        live = bool(self.handsfree.mic)
        planned = self.plan.enabled()          # a plan takes in more at any time
        busy = bool(self.task) or self.plan.busy
        listening = self.listener.active or self.listener.wanted
        locked = busy or self.recording or bool(self.pending_q)
        self.run_btn.setEnabled(self.inference_ready() and (planned or not busy) and not self.recording and not live)
        self.benchmark.setEnabled(not locked)
        self.share.setEnabled(not locked)
        self.stop_btn.setVisible(busy or bool(self.pending_q) or self.cloud_mic is not None or self.cloud_sound is not None)
        self.stop_btn.setEnabled(busy or bool(self.pending_q) or self.cloud_mic is not None or self.cloud_sound is not None)
        self.emerg.setVisible(self.drive_ok and not self.automatic_drive())
        gemini_voice = self.gemini_voice_ready()
        self.mic.setEnabled(listening or live or (gemini_voice and (planned or not busy)) or
                            (self.s.get("cloud_mode") != "Cloud" and self.ready and not busy and not self.recording))
        self.mic.setProperty("recording",self.recording or listening)
        self.mic.style().polish(self.mic)
        self.model.setEnabled(not locked)
        self.gear.setEnabled(not locked)
        self.model_hint.setEnabled(not locked)
        self.app_row.setEnabled(not locked)
        for k, b in self.mode_btns.items():
            b.setEnabled(not locked and (k != "drive" or self.s.get("allow_drive", True)))
        cloud = self.s.get("cloud_mode") == "Cloud"
        self.mode_btns["background"].setVisible(not cloud)
        self.seg.setFixedWidth(146 if cloud else 244)
        self.notice.setVisible(not self.inference_ready())
        self.app_row.setVisible(not cloud and (self.mode()=="background" or bool(self.s.get("private"))))
        self.model.setVisible(not cloud)
        self.power.setVisible(not cloud)
        self.power.setText("Stop" if self.host else "Retry")
        self.power.setEnabled(not locked and (self.host is not None or self.s.get("cloud_mode") != "Cloud"))
        self.problem.setText("Cloud sharing is disabled. Check Privacy or Models in Settings." if cloud else "Starting the local brain…" if self.host else "Brain not connected. Check the local model.")
        self.status.setStyleSheet("")
        word = ("Listening" if self.recording else "Waiting for you" if self.pending_q or self.confirmation
                else "Working" if busy else "Ready" if self.inference_ready() else "Connecting" if self.host else "Not connected")
        if live and not busy and not self.confirmation:
            word="Paused" if self.handsfree.paused else "Transcribing" if self.handsfree.final else "Listening"
        if cloud and word=="Ready" and not self.preview:
            from ffdrive.cloud import credential, endpoint, CloudError, valid_model
            code = self.s.get("cloud_provider")
            try:
                if not valid_model(self.s.get("cloud_models",{}).get(code)):
                    word = "Pick model"
                elif not credential(code, endpoint(code,self.s.get("cloud_endpoints",{}).get(code,""))):
                    word = "Add key"
            except (KeyError,OSError,CloudError):
                word = "Check setup"
        if listening:
            word = self.listener.state if not busy else "Working · Mic on"
        self.status.setText(word)
        p = self.theme.p
        self.dot.setStyleSheet("color:"+(p.hold if self.pending_q or self.confirmation else
            p.canopy if busy or self.recording else p.landed if word=="Ready" else p.ink3).name())
        key = self.s.get("talk_key", 32)
        self.hint.setText("Hold Ctrl+Alt+" + ("Space" if key == 32 else chr(key)) + " to talk")
        if self.continuous_enabled() or listening:
            shortcut="Ctrl+Alt+"+("Space" if key==32 else chr(key))
            self.hint.setText(("Mic on" if listening else "Start live")+
                              ("" if getattr(self,"talk_unavailable",False) else "   ·   "+shortcut))
            self.mic.setToolTip("End live listening" if listening else "Start continuous listening · "+{"local":"Your voice stays on this PC","azure":"Each phrase goes to Azure until stopped","gemini":"Audio streams to Google until stopped"}[self.live_engine()])
            self.mic.setAccessibleName(self.mic.toolTip())
        elif gemini_voice:
            self.hint.setText("Click mic to finish" if self.recording else ("Foundry Whisper" if self.s.get("cloud_provider")=="foundry" else "Gemini Live") + "   ·   Ctrl+Alt+" + ("Space" if key == 32 else chr(key)))
            if getattr(self,"talk_unavailable",False):
                self.hint.setText("Click the mic to talk")
            self.mic.setToolTip("Finish and send voice" if self.recording else "Record with Foundry Whisper" if self.s.get("cloud_provider")=="foundry" else "Record with Gemini Live")
        elif cloud:
            self.hint.setText("Type a command")
        elif live:
            self.hint.setText("Mic on  ·  Speak to interrupt")
        elif not self.recording:
            self.hint.setText("Click mic for hands-free")
        self.hint.setVisible(not busy and not self.pending_q and (not self.drive_ok or self.automatic_drive()) and (cloud or self.mode()!="drive"))
        self.mic.setVisible(not cloud or gemini_voice or live)
        cloud_mode = self.s.get("cloud_mode", "Local")
        if cloud or (cloud_mode=="Hybrid" and self.mode()=="view" and not self.s.get("private") and not self.s.get("redact_typing")):
            model = self.s.get("cloud_models", {}).get(self.s.get("cloud_provider"))
            title = "Gemini Helium" if model == "gemini-helium" else model or "Select model"
            self.model_hint.setText(self.fontMetrics().elidedText(title,Qt.ElideRight,133)+"  ▾")
            self.model_hint.setToolTip(f"{cloud_mode} · {model or 'Select model'}")
        else:
            self.model_hint.setText((self.loaded_model or self.s["model"])+"  ·  Local")
        self.update_drive_banner()
        if listening:
            self.drive_banner.setText({"local":"Your voice stays on this PC","azure":"Phrases go to Azure","gemini":"Live audio to Gemini"}[self.live_engine()]+
                                      "   ·   Say “stop” to cancel or “go to sleep” to be left alone")
        self.anchor()
        self.overlay.state("listening" if self.recording else "waiting" if self.pending_q or self.confirmation
                           else "working" if busy else "idle")

    def begin_task(self, task):
        self.active_task = task
        self.overlay.clear()
        self.steps = []
        self.result = None
        self.answer = ""
        self.render()

    asking = ""             # the question that waits for a yes
    say_after = 500         # ms in which a better sentence about the same thing may be said

    def note(self, text, kind="info", aloud=True):
        self.log(text)
        if kind in ("err", "warn") and not self.pending_q:
            self.result = ("What happened", text)
            self.render()
            if aloud and self.listener.wanted and not self.listener.asleep:
                told = len(self.listener.voice.said), self.listener.voice.last
                QTimer.singleShot(self.say_after, lambda: self.listener.tell(text)
                                  if told == (len(self.listener.voice.said), self.listener.voice.last) else None)

    def plan_over(self):
        """The last step is done: back to the panel, unless they talk to Freefall hands-free."""
        self.active_task = self.active_task or self.plan.title
        if not self.listener.active:
            self.pill.hide()
        else:
            self.listener.status("Listening")
        self.controls()
        self.render()
        if not self.listener.active and not self.closing and not self.handsfree.mic and not self.preview:
            self.show()

    def render(self):
        l = self.activity
        clear(l)
        plan = self.plan
        planned = plan.enabled() and bool(plan.steps or plan.thinking) and (len(plan.steps) > 1 or plan.thinking or bool(plan.hold or plan.more))
        if plan.enabled() and plan.title and (plan.steps or plan.thinking):
            self.active_task = plan.title
        self.activity_area.setVisible(bool(self.result or self.answer or self.active_task))
        self.anchor()
        self.elapsed = None
        if self.result or self.answer:
            section, answer = self.result or ("Answer", self.answer)
            card = frame()
            inner = layout(card, inset=10)
            row(inner, label(section, "headline"), None,
                btn("Copy", lambda: QApplication.clipboard().setText(answer)),
                btn("Dismiss", self.dismiss))
            body = label(answer, wrap=True)
            body.setTextInteractionFlags(Qt.TextSelectableByMouse)
            inner.addWidget(body)
            l.addWidget(card)
        if self.active_task:
            self.elapsed = label("", "mono")
            running = self.task or self.pending_q or plan.busy or (self.preview and not self.result)
            l.addWidget(label("Now" if running else "Steps","section"))
            card = Timeline(self.theme)
            inner = layout(card,inset=10,gap=0)
            title = label(self.fontMetrics().elidedText(self.active_task,Qt.ElideRight,345 if running else 430),"headline")
            title.setToolTip(self.active_task)
            stop = btn("■  Stop",self.stop_task,"stop")
            stop.setStyleSheet("QPushButton#stop {background:"+self.theme.p.surface.name()+";border-radius:11px;padding:3px 8px}")
            row(inner,(title,1),self.elapsed,stop)
            # Only once it has a parent: showing it earlier opens a stray window that takes
            # the foreground from the app being controlled.
            stop.setVisible(bool(running))
            inner.addSpacing(8)
            steps = plan.rows() if planned else list(self.steps)
            if planned and self.confirmation:
                steps.append(("waiting", "Waiting for you", ""))
            elif self.task and not self.result and not planned:
                steps.append(("waiting" if self.confirmation else "active",
                              "Waiting for you" if self.confirmation else "Working…", ""))
            for state, line, duration in steps:
                role = "headline" if state in ("active","waiting") else "muted" if state=="todo" else ""
                text = label(self.fontMetrics().elidedText(line,Qt.ElideRight,384),role)
                text.setFixedHeight(24)
                text.setToolTip(line)
                row(inner,Glyph(self.theme,state),(text,1),label(duration,"mono"))
            l.addWidget(card)
        l.addStretch()

    @property
    def samples(self):
        return [[dict(task=name, mode="view", t=time.time()-age-4),
                 dict(ev="infer",ms=920,prompt_ms=215,t=time.time()-age-3),
                 dict(ev="action",line="Clicked the search field",status="ok",t=time.time()-age-2),
                 dict(ev="action",line="Typed Jev",status="ok",t=time.time()-age-1),
                 dict(ev="verify",method="Result found",ms=530,t=time.time()-age),
                 dict(ev="result", summary="Complete", status="done", t=time.time()-age, total_ms=4000)]
                for name, age in [("Search the directory for Jev", 600),
                                  ("Show me the search field", 7200), ("Open Notepad", 14400)]]

    def dismiss(self):
        if not self.task and not self.pending_q and not self.plan.busy:
            self.active_task = self.plan.title = ""
            self.steps = []
            self.plan.steps = []
        self.answer = ""
        self.result = None
        self.render()

    def tick(self):
        if self.elapsed and self.task:
            seconds = int(time.monotonic()-self.t_start)
            self.elapsed.setText(f"{seconds//60}:{seconds%60:02d}")
        if self.confirmation:
            remaining = self.deadline-time.monotonic()
            self.clock.setText(f"Denies in {max(0, int(remaining+.99))} s")
            self.allow.setEnabled(time.monotonic() >= self.armed)
            if remaining <= 0:
                self.cancel_confirm()
            elif self.listener.active and remaining < 240 and not self.asked_again:
                self.asked_again = True
                self.ask_aloud()

    def ask_confirm(self, e):
        self.cancel_confirm()
        self.confirmation = e
        self.armed = time.monotonic()+.8
        # Spoken answers take their time, and silence is never a yes.
        self.deadline = time.monotonic()+(300 if self.listener.active else max(3, min(55, self.s.get("countdown", 15))))
        self.asked_again = False
        from ffdrive.intent import act
        self.act = act(str(e.get("summary") or ""))
        self.explain.setPlainText("\n".join([str(e.get(k) or "") for k in ("app","summary","reason")]))
        if self.handsfree.mic:
            self.handsfree.panel.present("Say “Freefall approve this action” or “Cancel”")
        elif self.listener.active:
            self.ask_aloud()
        self.confirm_box.show()
        self.tick()
        self.controls()
        if not self.preview:
            self.show()
            self.raise_()
            self.explain.setFocus()

    def ask_aloud(self):
        """What is to be confirmed, in full. The answer is no part of the question: it would be taken for an echo."""
        e = self.confirmation
        what = str(e.get("summary") or "I need your permission").strip().rstrip(".?!")
        told = self.listener.voice.last
        from ffdrive.intent import word
        name = word(self.act, what) if self.act not in ("", "ask") else ""
        self.say(f"{what}. Shall I?" + (f" Then please name it: {name}." if name else ""), 400)
        if self.listener.asleep and self.listener.voice.last != told:
            self.listener.voice.say(f"{what}. Shall I? Please begin your answer with my name.", 400)
        self.asking = f"{what}. Say “yes{', ' + name if name else ''}” or “no”."
        self.handsfree.panel.present(self.asking, True)

    def decide(self, ok):
        if not self.confirmation:
            return
        e, self.confirmation = self.confirmation, None
        valid = self.armed <= time.monotonic() < self.deadline
        self.confirm_box.hide()
        if self.task_kind == "drive":
            self.hide()
        self.send(dict(cmd="confirm", id=e.get("id"), ok=bool(ok and valid and self.task)))
        self.controls()

    def cancel_confirm(self):
        self.decide(False)

    def stop_task(self,checked=False,*,voice=False):
        if not voice:
            self.end_modes()
            self.plan.halt()
            self.listener.voice.hush()
        self.stop_gemini_audio()
        if not voice:
            self.handsfree.cancel()
        self.cancel_confirm()
        self.pending_q = None
        self.entry.setPlaceholderText("Ask Freefall to do something")
        self.overlay.clear()
        if self.task:
            super().stop_task()
            self.result=("Stopped","Task cancelled.")
            self.render()
        else:
            self.result = ("Stopped", "Task cancelled.")
            self.controls()
            self.render()

    def on_event(self, e):
        if e.get("generation",self.generation)!=self.generation or self.handsfree.interrupted is not None:
            if e.get("ev")=="confirm":
                self.send(dict(cmd="confirm",id=e.get("id"),ok=False))
            return
        self.handsfree.handle_reply(e)
        ev = e.get("ev")
        if ev == "bg" and hasattr(self,"bg_file"):
            self.bg_event(dict(ev="action",line="[hidden]" if self.s["redact_typing"] else e.get("msg")))
        if ev == "target":
            self.overlay.fly(e)
            return
        if ev in ("draw", "clear"):
            self.overlay.draw(e)
            return
        if ev == "confirm":
            self.ask_confirm(e)
            return
        if ev == "ask":
            self.plan.advise(e)
            return
        if ev == "progress":
            self.plan.progress(e)
            return
        if ev == "free":
            self.plan.aside(e)
            return
        if ev == "ink":
            self.overlay.ink(e)
            return
        if ev == "ring":
            self.overlay.ring(e)
            return
        if ev == "aside":
            self.pill.dodge()
            return
        if ev == "told":
            self.handsfree.panel.present(str(e.get("text") or ""), True)
            if self.listener.active:
                self.listener.voice.say(str(e.get("text") or ""), 420)
            return
        if ev == "heeded":
            self.plan.heeded(e.get("ok") is True)
            return
        if ev == "panel_in_way":
            self.hide()
            return
        if ev in ("stderr","log"):
            msg = e.get("msg","")
            self.log(msg)
            if msg.startswith("Esc twice"):
                self.escaped = True
            elif msg.startswith("you took over"):
                self.taken = True
            if "interrupt" in msg.lower() or "paused" in msg.lower():
                self.overlay.state("paused")
            return
        if ev == "answer_delta":
            self.answer += e.get("text","")
        elif ev == "result":
            st = e.get("status", "failed")
            self.outcome = e
            if e.get("none") or e.get("more") or e.get("drawn"):
                return                  # nothing was done, or it is to be seen on the screen itself
            answer = str(e.get("summary") or self.answer)
            self.answer = ""
            self.remember(st + " " + answer)
            if st=="done" and e.get("draft"):
                answer+="\n\n"+e["draft"]
            if self.s.get("memory") and not self.s.get("private") and not self.s.get("redact_typing"):
                self.document=e.get("document","") if st=="done" else ""
                self.file_source=e.get("source_key","") if st=="done" else ""
            else:
                self.file_source=self.document=""
            if st == "asked":
                # A request to repeat unclear speech has no task to continue.
                self.pending_q = (self.last_task, answer, time.monotonic()) if e.get("routed") != "clarify" else None
                self.entry.setPlaceholderText("Answer Freefall…" if self.pending_q else "Ask Freefall to do something")
                self.steps.append(("waiting", answer, ""))
                self.result = ("Freefall asks", answer)
            else:
                verified = st == "done" and ((e.get("verified_p") or 0) > .5 or
                    (e.get("routed") is True and "verified" in answer.lower() and "unverified" not in answer.lower()))
                title = ("Answer" if self.task_kind == "view" and st == "done" else
                         "Done (verified)" if verified else {"done":"Done", "unverified":"Not verified",
                         "stopped":"Stopped", "blocked":"Blocked"}.get(st, "What happened"))
                self.result = (title, answer)
                calls = e.get("calls")
                if calls is not None and self.task_kind == "drive":
                    done = e.get("actions") or 0
                    by = {"windows":"Windows shortcut", "model":"Gemini planning" if self.s.get("cloud_provider")=="gemini"
                          else "Model planning", "mixed":"Shortcut and model"}.get(e.get("planned_by"), "Drive")
                    self.steps.append(("done" if st=="done" else "waiting",
                        f"{by} · {calls} model call{'' if calls==1 else 's'}" + (f" · {done} input action{'' if done==1 else 's'} sent" if done else ""),
                        f"{e['total_ms']/1000:.1f} s" if e.get("total_ms") else ""))
                if self.task_kind == "view" and st == "done" and self.s.get("drawing",True):
                    self.overlay.draw(dict(shape="answer", text=answer))
                self.overlay.state("done" if st == "done" else "error")
        elif ev=="phase":
            return
        elif ev=="cloud_usage":
            self.steps.append(("done", f"{e.get('model','Cloud')} · {e.get('role','inference')}",
                               f"{e.get('prompt_n') or 0} in / {e.get('gen_n') or 0} out"))
        elif ev in ("action","verify","infer","route","bg"):
            value = e.get("p")
            status = e.get("status", "ok")
            line = str(e.get("line") or e.get("label") or e.get("msg") or
                       ("Checked the screen" if ev=="verify" else "Next step" if ev=="infer" else "Windows shortcut"))
            if ev == "verify":
                line += " · " + (f"{value:.0%}" if value is not None else "no verdict")
            if e.get("why"):
                line += " · "+str(e["why"])
            self.steps.append(("done" if status=="ok" else "waiting" if status=="stale" else "failed",
                               line, f"{e['ms']/1000:.1f} s" if e.get("ms") else ""))
        else:
            return
        self.render()

    def on_task_done(self, code):
        self.cancel_confirm()
        if self.task_kind == "background" and hasattr(self,"bg_file"):
            self.bg_event(dict(ev="result",status="failed" if code else "unverified",
                summary="Client exited with code "+str(code),total_ms=round(1000*(time.monotonic()-self.t_start))))
        if self.task_kind == "background" or not self.result:
            self.result = ("What happened" if code else "Finished",
                           f"Client exited with code {code}." if code else "Check the result in the target app.")
        self.task = None
        self.handsfree.task_done()
        self.task_kind = ""
        if "host" in self.plan.parts:
            outcome, self.outcome = self.outcome, None
            self.plan.finished(outcome)
            self.controls()
            self.render()
            return
        if not self.listener.active:
            self.pill.hide()
        self.controls()
        if self.result:
            self.overlay.state("error" if self.result[0]=="What happened" else "waiting" if self.pending_q else "done")
        self.render()
        if self.listener.active:
            self.listener.finished()
            return
        if not self.closing and not self.handsfree.mic:
            self.show()
            if self.pending_q:
                self.activateWindow()
                self.entry.setFocus()

    def sensitive_prompt(self):
        from .common import Sheet
        prompt=Sheet(self,"Sensitive data",380,210)
        prompt.lay.addWidget(label("Allow this one request to use sensitive information? Credentials are always blocked.",wrap=True))
        row(prompt.lay,btn("Cancel",prompt.reject),None,btn("Allow once",prompt.accept,"run"))
        QTimer.singleShot(self.patience(self.s.get("countdown",15))*1000,prompt.reject)
        return prompt

    def run(self, text=None):
        if self.handsfree.mic and not isinstance(text,str):
            return
        import re
        request = (text if isinstance(text,str) else self.entry.text()).strip()
        if request and self.private and self.private.on:
            self.entry.clear()
            self.private.take(request)
            return
        if request and not self.confirmation and self.mine(request):
            self.entry.clear()
            return
        if self.plan.enabled():
            if request and self.inference_ready() and not self.recording and self.can_run():
                if len(request) > 4000:
                    self.note("Please keep the request under 4,000 characters.", "warn")
                    return
                self.entry.clear()
                self.plan.hear(request)
                self.controls()
            return
        if self.mode()!="view" and self.ready and not self.task:
            if re.search(r"(?i)\b(password|passcode|one[- ]time code|otp|recovery code|api key|private key|cvv)\b",request):
                self.note("Freefall cannot enter credentials. Complete this step yourself.","err")
                return
            if re.search(r"(?i)\b(social security|bank account|credit card|debit card|tax id|medical record|ssn|routing number)\b|\b\d{3}-\d{2}-\d{4}\b|(?<!\d)(?:\d[ -]?){13,19}(?!\d)",request):
                prompt=self.sensitive_prompt()
                if not prompt.exec():
                    return
        continuing = self.continuation_for(request)
        super().run(text)
        if continuing and self.task:
            self.steps.append(("done", "Reply received", ""))
            self.result = None
        self.render()

    def open_models(self):
        self.open_settings(2)

    def open_settings(self, page=0):
        if self.task or self.recording or self.pending_q:
            if self.listener.active:
                self.say("I am still working. Say stop first.")
            return
        from .pages import Settings
        dialog = Settings(self)
        dialog.nav.setCurrentRow(int(page))
        dialog.exec()
        self.mode_changed()

    def open_history(self, selected=None):
        from .pages import History
        History(self, selected).exec()
