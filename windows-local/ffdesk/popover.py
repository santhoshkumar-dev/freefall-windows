"""360 logical-pixel Windows command popover."""
import time
from datetime import datetime
from PySide6.QtCore import QEvent, QTimer, Qt, QRectF, QSize
from PySide6.QtGui import QCursor, QPainter, QPen, QColor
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
        self.setFixedWidth(360)
        self.resize(360, 412)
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
        l = layout(self.panel, gap=9, inset=14)
        self.mark = label("")
        self.status = label("Not connected", "muted")
        self.dot = label("●")
        self.gear = btn("\uE713", hint="Settings")
        self.gear.setStyleSheet("font-family:'Segoe Fluent Icons'; font-size:14px;")
        self.pin = btn("↗", self.float_toggle, hint="Float or dock")
        row(l, self.mark, label("Freefall", "headline"), None, self.dot, self.status, self.pin, self.gear, gap=5)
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
        self.ask.setFixedHeight(40)
        self.mic = btn("\ue720", name="mic", hint="Start hands-free listening")
        self.mic.setFixedSize(28, 28)
        self.entry = Ask()
        self.entry.setMaxLength(4000)
        self.entry.setObjectName("entry")
        self.entry.setPlaceholderText("Ask Freefall to do something")
        self.entry.setAccessibleName("Ask Freefall")
        self.entry.installEventFilter(self)
        self.entry.returnPressed.connect(self.run)
        self.run_btn = btn("↑", hint="Run")
        h = layout(self.ask, True, 6, 5)
        h.addWidget(self.mic)
        h.addWidget(self.entry, 1)
        h.addWidget(self.run_btn)
        l.addWidget(self.ask)
        self.hint = label("", "muted")
        self.model_hint = btn("", self.open_settings, hint="Models and settings")
        row(l, self.hint, None, self.model_hint)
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
        l.addWidget(seg)
        self.app_row = QWidget()
        h = layout(self.app_row, True)
        self.app_pick = QComboBox()
        self.app_pick.setPlaceholderText("Choose an app")
        self.refresh_btn = btn("↻", hint="Refresh running apps")
        h.addWidget(self.app_pick, 1)
        h.addWidget(self.refresh_btn)
        l.addWidget(self.app_row)
        self.drive_banner = label("", "muted", True)
        l.addWidget(self.drive_banner)
        line = frame()
        line.setFixedHeight(1)
        l.addWidget(line)
        self.activity = scroll(l)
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
        self.emerg = btn("Ctrl+Alt+X", name="stop", hint="Emergency stop")
        self.stop_btn = btn("■  Stop", name="stop")
        sep = frame()
        sep.setFixedHeight(1)
        l.addWidget(sep)
        row(l, btn("Settings", self.open_settings), btn("History", self.open_history),
            None, self.emerg, self.stop_btn, gap=6)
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
        QApplication.instance().setStyleSheet(stylesheet(t))
        self.mark.setPixmap(icon(t).pixmap(19, 19))
        self.pill.dot.setStyleSheet("color:"+t.p.canopy.name())
        if not self.preview and backdrop(self, t, True):
            c = t.p.materialTint
            self.panel.setStyleSheet(f"QFrame#panel{{background:rgba({c.red()},{c.green()},{c.blue()},{c.alpha()});}}")
        else:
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
        if self.floating and self.isVisible():
            return
        g = self.tray.geometry()
        point = g.center() if g.isValid() else QCursor.pos()
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        a = screen.availableGeometry()
        self.resize(360, min(a.height()-16, 510 if self.active_task or not self.ready else 412))
        x = point.x()-180 if g.isValid() else a.right()-368
        self.move(max(a.left()+6, min(a.right()-366, x)), a.bottom()-self.height()-6)

    def toggle_panel(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self.entry.setFocus()

    def show(self):
        if not self.isVisible() and (not self.floating or not getattr(self, "placed", False)):
            self.anchor()
            self.placed = True
        protect(self)
        super().show()

    def mode_changed(self):
        if self.mode() == "drive" and not self.s.get("allow_drive", True):
            self.mode_btns["view"].setChecked(True)
        m = self.mode()
        if m != self.last_mode:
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

    def update_drive_banner(self):
        self.drive_banner.setText({"view": "Answers only. You do the clicking.",
            "background": "Works in one app. Your pointer stays put.",
            "drive": "Drive active  ·  Esc twice to stop" if self.drive_ok else
                     "Uses your mouse and keyboard. Move to take over."}[self.mode()])
        self.tray.setIcon(icon(self.theme, "working" if self.drive_ok else "idle"))

    def can_run(self):
        if self.mode() != "view" and getattr(self,"emergency_unavailable",False):
            self.note("Ctrl+Alt+X is unavailable. Restore the emergency shortcut before using input.", "err")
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
        busy = bool(self.task)
        locked = busy or self.recording or bool(self.pending_q)
        self.run_btn.setEnabled(self.ready and not busy and not self.recording and not live)
        self.stop_btn.setEnabled(busy or bool(self.pending_q))
        self.emerg.setVisible(self.drive_ok)
        self.mic.setEnabled(live or self.ready and not busy and not self.recording)
        self.model.setEnabled(not locked)
        self.gear.setEnabled(not locked)
        self.model_hint.setEnabled(not locked)
        self.app_row.setEnabled(not locked)
        for k, b in self.mode_btns.items():
            b.setEnabled(not locked and (k != "drive" or self.s.get("allow_drive", True)))
        self.notice.setVisible(not self.ready)
        self.power.setText("Stop" if self.host else "Retry")
        self.power.setEnabled(not locked)
        self.problem.setText("Starting the local brain…" if self.host else "Brain not connected. Check the local model.")
        self.status.setStyleSheet("")
        word = ("Listening" if self.recording else "Waiting for you" if self.pending_q or self.confirmation
                else "Working" if busy else "Ready" if self.ready else "Connecting" if self.host else "Not connected")
        if live and not busy and not self.confirmation:
            word="Paused" if self.handsfree.paused else "Transcribing" if self.handsfree.final else "Listening"
        self.status.setText(word)
        p = self.theme.p
        self.dot.setStyleSheet("color:"+(p.hold if self.pending_q or self.confirmation else
            p.canopy if busy or self.recording else p.landed if self.ready else p.ink3).name())
        key = self.s.get("talk_key", 32)
        self.hint.setText("Hold Ctrl+Alt+" + ("Space" if key == 32 else chr(key)) + " to talk")
        if live:
            self.hint.setText("Mic on  ·  Speak to interrupt")
        elif not self.recording:
            self.hint.setText("Click mic for hands-free")
        self.model_hint.setText((self.loaded_model or self.s["model"])+"  ·  Local")
        self.overlay.state("listening" if self.recording else "waiting" if self.pending_q or self.confirmation
                           else "working" if busy else "idle")

    def begin_task(self, task):
        self.active_task = task
        self.overlay.clear()
        self.resize(360,min(548,self.screen().availableGeometry().height()-16))
        if not self.floating:
            self.anchor()
        self.steps = []
        self.result = None
        self.answer = ""
        self.render()

    def note(self, text, kind="info"):
        self.log(text)
        if kind in ("err", "warn") and not self.pending_q:
            self.result = ("What happened", text)
            self.render()

    def render(self):
        l = self.activity
        clear(l)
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
            running = self.task or self.pending_q or (self.preview and not self.result)
            l.addWidget(label("Now" if running else "Steps","section"))
            card = Timeline(self.theme)
            inner = layout(card,inset=10,gap=0)
            title = label(self.fontMetrics().elidedText(self.active_task,Qt.ElideRight,188 if running else 286),"headline")
            title.setToolTip(self.active_task)
            stop = btn("■  Stop",self.stop_task,"stop")
            stop.setVisible(bool(running))
            stop.setStyleSheet("QPushButton#stop {background:"+self.theme.p.surface.name()+";border-radius:11px;padding:3px 8px}")
            row(inner,(title,1),self.elapsed,stop)
            inner.addSpacing(8)
            steps = list(self.steps)
            if self.task and not self.result:
                steps.append(("waiting" if self.confirmation else "active",
                              "Waiting for you" if self.confirmation else "Working…", ""))
            for state, line, duration in steps:
                role = "headline" if state in ("active","waiting") else "muted" if state=="todo" else ""
                text = label(self.fontMetrics().elidedText(line,Qt.ElideRight,212),role)
                text.setFixedHeight(24)
                text.setToolTip(line)
                row(inner,Glyph(self.theme,state),(text,1),label(duration,"mono"))
            l.addWidget(card)
        row(l, label("Recent", "section"), None, btn("See all", self.open_history))
        recent = self.samples if self.preview else list(runs(4))
        count = 0
        for events in recent:
            first, last = events[0], events[-1]
            if last.get("ev") != "result":
                continue
            name = str(first.get("task") or "Local task")
            ago = max(0, time.time()-last.get("t", 0))
            when = (str(max(1, int(ago/60)))+" m" if ago < 3600 else str(int(ago/3600))+" h"
                    if ago < 86400 else datetime.fromtimestamp(last.get("t",0)).strftime("%a"))
            b = btn(self.fontMetrics().elidedText(name.replace("\n"," "), Qt.ElideRight, 233),
                    lambda e=events: self.open_history(e))
            b.setStyleSheet("text-align:left;")
            row(l, Glyph(self.theme, "done" if last.get("status")=="done" else "failed"),
                (b, 1), label(when, "mono"))
            count += 1
            if count == 3:
                break
        if not count:
            l.addWidget(label("Nothing yet. Ask for something above.", "muted"))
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

    def ask_confirm(self, e):
        self.cancel_confirm()
        self.confirmation = e
        self.armed = time.monotonic()+.8
        self.deadline = time.monotonic()+max(3, min(55, self.s.get("countdown", 15)))
        self.explain.setPlainText("\n".join([str(e.get(k) or "") for k in ("app","summary","reason")]))
        if self.handsfree.mic:
            self.handsfree.panel.present("Say “Freefall approve this action” or “Cancel”")
        self.confirm_box.show()
        self.tick()
        self.controls()
        if not self.preview:
            self.show()
            self.raise_()
            self.explain.setFocus()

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
            self.handsfree.cancel()
        self.cancel_confirm()
        self.pending_q = None
        self.entry.setPlaceholderText("Ask Freefall to do something")
        self.overlay.clear()
        if self.task:
            self.result=("Stopped","Task cancelled.")
            super().stop_task()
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
        if ev == "panel_in_way":
            self.hide()
            return
        if ev in ("stderr","log"):
            msg = e.get("msg","")
            self.log(msg)
            if "interrupt" in msg.lower() or "paused" in msg.lower():
                self.overlay.state("paused")
            return
        if ev == "answer_delta":
            self.answer += e.get("text","")
        elif ev == "result":
            st = e.get("status", "failed")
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
                         "stopped":"Stopped"}.get(st, "What happened"))
                self.result = (title, answer)
                if self.task_kind == "view" and st == "done" and self.s.get("drawing",True):
                    self.overlay.draw(dict(shape="answer", text=answer))
                self.overlay.state("done" if st == "done" else "error")
        elif ev in ("action","verify","infer","route","bg"):
            value = e.get("p")
            status = e.get("status", "ok")
            line = str(e.get("line") or e.get("label") or e.get("msg") or
                       ("Checked the screen" if ev=="verify" else "Planned the next step"))
            if ev == "verify":
                line += " · " + (f"{value:.0%}" if value is not None else "no verdict")
            if e.get("why"):
                line += " · "+str(e["why"])
            self.steps.append(("done" if status=="ok" else "waiting" if status=="stale" else "failed",
                               line, f"{e['ms']/1000:.1f} s" if e.get("ms") else ""))
            self.pill.text.setText("Drive active   ·   "+self.fontMetrics().elidedText(line, Qt.ElideRight, 210))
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
        self.pill.hide()
        self.controls()
        if self.result:
            self.overlay.state("error" if self.result[0]=="What happened" else "waiting" if self.pending_q else "done")
        self.render()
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
        QTimer.singleShot(self.s.get("countdown",15)*1000,prompt.reject)
        return prompt

    def run(self, text=None):
        if self.handsfree.mic and not isinstance(text,str):
            return
        import re
        request = (text if isinstance(text,str) else self.entry.text()).strip()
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

    def open_settings(self):
        if self.task or self.recording or self.pending_q:
            return
        from .pages import Settings
        Settings(self).exec()

    def open_history(self, selected=None):
        from .pages import History
        History(self, selected).exec()
