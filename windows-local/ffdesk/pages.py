"""Local onboarding, preferences, practice, diagnostics and run history."""
import ctypes
import io
import json
import os
import sys
import threading
import time
import urllib.request
import wave
import winreg
from datetime import datetime
from PySide6.QtCore import Qt, QTimer, QRectF, Signal
from PySide6.QtGui import QPainter, QPen, QColor, QFontMetrics
from PySide6.QtWidgets import (QApplication, QWidget, QComboBox, QStackedWidget, QFrame,
    QLineEdit, QCheckBox, QSpinBox, QListWidget, QButtonGroup, QPlainTextEdit,
    QSlider, QHBoxLayout, QVBoxLayout, QSizePolicy)
from .common import (ROOT, Sheet, row, layout, label, btn, frame, clear, scroll,
                     drop, runs)
from .theme import OBControl, OBSegments, gradient, draw_text, box, protect
from .runtime import user32

START_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup(on):
    exe = ROOT / "FreefallDesk.pyw"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, START_KEY) as key:
        if on:
            winreg.SetValueEx(key, "FreefallDesk", 0,
                winreg.REG_SZ, f'"{os.path.join(os.path.dirname(sys.executable),"pythonw.exe")}" "{exe}"')
        else:
            try:
                winreg.DeleteValue(key, "FreefallDesk")
            except FileNotFoundError:
                pass


def update(d, key, value):
    if d.preview:
        return
    if key == "startup":
        try:
            startup(value)
        except OSError as e:
            d.note(str(e), "err")
            return
    if key in ("private","private_app","allow_drive"):
        d.drive_ok = False
        d.history = []
        d.document=""
        d.handsfree.previous=""
        d.pending_q=None
        d.handsfree.cancel()
    if key == "drawing" and not value:
        d.overlay.clear()
    if key == "memory" and not value:
        d.history = []
        d.document=""
        d.handsfree.previous=""
        d.pending_q=None
        d.handsfree.cancel()
    d.s[key] = value
    d.save()
    if key in ("private","private_app","allow_drive"):
        d.mode_changed()


def toggle(d, l, key, title, detail="", default=False):
    w = OBControl(d.theme, "switch", title, detail or title,
                  detail=detail, checked=d.s.get(key, default))
    w.toggled.connect(lambda on: update(d, key, on))
    l.addWidget(w)
    return w


def heading(l, title, detail=""):
    l.addWidget(label(title, "headline"))
    if detail:
        l.addWidget(label(detail, "muted", True))


def apps(d):
    from ffdrive import winutil as wu
    if d.preview:
        return ["Notepad", "Calculator"]
    return sorted({w.exe[:-4] for w in wu.top_windows()
                   if w.exe.endswith(".exe") and w.pid != os.getpid()
                   and not wu.protected_reason(w) and w.exe not in ("python.exe", "pythonw.exe")})


def privacy(d, l):
    heading(l, "What leaves your PC",
            "Screenshots, speech and planning stay on this PC. Websites you open still receive normal browser requests.")
    share = OBSegments(d.theme, "Share", ["Whole screen", "One app"], int(d.s.get("private", False)))
    row(l, share, None)
    pick = QComboBox()
    pick.setPlaceholderText("Pick an app")
    pick.addItems(apps(d))
    pick.setCurrentIndex(pick.findText(d.s.get("private_app", "")))
    pick.setVisible(bool(share.group.checkedId()))
    def change(i):
        update(d, "private", bool(i))
        pick.setVisible(bool(i))
    def bind(name):
        d.app_pick.clear()
        update(d, "private_app", name)
    share.selected.connect(change)
    pick.textActivated.connect(bind)
    l.addWidget(pick)
    l.addWidget(label("Private mode limits View and Drive to one visible window. Background always uses the app selected in the panel.", "muted", True))
    return pick, share


from ffdrive.profiles import IDS


def models(d, l):
    choices = QButtonGroup(l.parentWidget())
    from ffdrive.profiles import PROFILES
    paths = [(p["label"],p["alias"],p["model"],p["projector"]) for p in PROFILES.values()]
    cards = []
    for i,(name, desc, model, projection) in enumerate(paths):
        installed = all((ROOT/"models"/p).is_file() for p in (model, projection))
        loaded = d.ready and d.loaded_model == IDS[i]
        card = OBControl(d.theme, "choice", name, detail=desc,
                         footnote="Loaded" if loaded else "Installed" if installed else "Missing model files",
                         icon="bolt" if not i else "spark", checked=d.model.currentIndex()==i)
        choices.addButton(card, i)
        card.setEnabled(installed)
        cards.append(card)
    if l.parentWidget().width() >= 600 or isinstance(l.parentWidget().window(), Onboarding):
        row(l, *[(w, 1) for w in cards])
    else:
        for w in cards:
            l.addWidget(w)
    choices.idClicked.connect(d.model.setCurrentIndex)
    return choices


class Recorder(OBControl):
    def __init__(self, d):
        self.d = d
        super().__init__(d.theme, "secondary", "Change shortcut")
        self.listening = False
        self.clicked.connect(self.arm)

    def arm(self):
        self.listening = True
        self.title = "Press Ctrl+Alt+key"
        self.setFocus()
        self.update()

    def keyPressEvent(self, e):
        if not self.listening:
            return super().keyPressEvent(e)
        k = e.key()
        if k != Qt.Key_Escape:
            if e.modifiers() != (Qt.ControlModifier | Qt.AltModifier) or not (65<=k<=90 or k==32) or k in (70,88):
                return
            if not self.d.preview and k != self.d.s.get("talk_key",32):
                user32.UnregisterHotKey(None, 1)
                if not user32.RegisterHotKey(None, 1, 0x4003, k):
                    user32.RegisterHotKey(None, 1, 0x4003, self.d.s.get("talk_key",32))
                    self.title = "Already in use"
                    self.update()
                    return
                update(self.d, "talk_key", k)
                self.d.controls()
        self.listening = False
        self.title = "Change shortcut"
        self.update()

    def focusOutEvent(self, event):
        self.listening = False
        self.title = "Change shortcut"
        super().focusOutEvent(event)


def voice(d, l):
    heading(l, "Local Whisper", "Speak to interrupt a task. Replies appear in a temporary caption. Say Stop listening to turn the microphone off.")
    toggle(d,l,"handsfree_start","Listen when Freefall starts","Starts local microphone capture when ready. Nearby speech can trigger commands.")
    installed = (ROOT/"models"/"ggml-base.bin").exists()
    row(l, OBControl(d.theme, "tag", "Installed" if installed else "Missing", checked=installed), None)
    key = d.s.get("talk_key",32)
    cap = OBControl(d.theme, "keycap", "Space" if key==32 else chr(key))
    recorder = Recorder(d)
    def show_key():
        key = d.s.get("talk_key",32)
        cap.title = "Space" if key==32 else chr(key)
        cap.update()
    timer = QTimer(cap, interval=350, timeout=show_key)
    timer.start()
    row(l, *[OBControl(d.theme,"keycap",k) for k in ("Ctrl","Alt")], cap, None, recorder)
    l.addWidget(label("Record Ctrl+Alt with Space or a letter. Esc cancels. F and X are reserved.", "muted", True))
    row(l, btn("Microphone permissions", lambda: os.startfile("ms-settings:privacy-microphone"), "secondary"), None)


class Sky(QWidget):
    def __init__(self, theme):
        super().__init__()
        self.t = theme
        self.index = 0
        self.setFixedHeight(156)
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        box(p, r, 12, gradient(r, self.t.sky))
        c = self.t.ob.heroInk
        for i, title in enumerate(["Agent","Privacy","Permissions","Voice","Practice"]):
            x = 18+i*(self.width()-36)/5
            on = self.index == i
            box(p, QRectF(x, 16, 23, 23), 12, self.t.ob.action if on else self.t.ob.surface)
            draw_text(p, QRectF(x,16,23,23), "✓" if i<self.index else str(i+1),
                      self.t.ob.actionText if on else self.t.ob.ink, "label")
            draw_text(p, QRectF(x+29,10,106,35), title, c, "label", align=Qt.AlignLeft|Qt.AlignVCenter)
        title = ["Pick your agent","What is sent, and to whom","Let Freefall see, hear and act","Talk to it","Try it safely"][self.index]
        draw_text(p, QRectF(22,66,515,43), title, c, "display", align=Qt.AlignLeft|Qt.AlignVCenter)
        draw_text(p, QRectF(22,106,470,28), ["Choose a local model to plan each step.",
            "Pick exactly what the model can see.", "You stay in control.", "Speech stays on this PC.",
            "Practice here without moving your mouse."][self.index], c, "body", align=Qt.AlignLeft|Qt.AlignVCenter)
        p.translate(self.width()-156, 60)
        box(p, QRectF(0,0,117,75), 9, self.t.ob.surface, self.t.ob.line)
        for x in (9,16,23):
            box(p, QRectF(x,7,4,4), 2, self.t.ob.line)
        for i in range(3):
            box(p, QRectF(10,21+15*i,93-16*i,8), 3, self.t.ob.action if i==self.index%3 else self.t.ob.line)
        p.translate(68, 33)
        drop(p, self.t, "idle", 52)
        p.end()


class Practice(QWidget):
    def __init__(self,d):
        super().__init__()
        l = layout(self)
        card = frame()
        q = layout(card, inset=18)
        heading(q, "Practice directory", "Try finding Jev. Only this sample list changes.")
        self.field = QLineEdit()
        self.field.setPlaceholderText("Search people")
        row(q, (self.field,1), btn("Search", self.search, "run"))
        self.people = QListWidget()
        self.people.setFixedHeight(117)
        self.people.addItems(["Jev Lindqvist", "Mira Chen", "Sam Miller"])
        q.addWidget(self.people)
        self.caption = label("Ready to practice.", "muted")
        q.addWidget(self.caption)
        l.addWidget(card)
        self.field.returnPressed.connect(self.search)
        self.timer = QTimer(self, interval=700, timeout=self.advance)
        row(l, btn("Show me", self.demo, "secondary"), None)
        self.stage = 0

    def search(self):
        for i in range(self.people.count()):
            item = self.people.item(i)
            item.setHidden(self.field.text().lower() not in item.text().lower())
        self.caption.setText("Search complete. No other app was touched.")

    def demo(self):
        self.stage = 0
        self.field.clear()
        self.search()
        self.advance()
        self.timer.start()

    def advance(self):
        self.stage += 1
        if self.stage==1:
            self.field.setFocus()
            self.caption.setText("Clicking the search field")
        elif self.stage==2:
            self.field.setText("Jev")
            self.caption.setText("Typing Jev")
        else:
            self.search()
            self.caption.setText("One result found · Jev Lindqvist")
            self.timer.stop()


class Onboarding(Sheet):
    def __init__(self, d):
        super().__init__(d, "Freefall", 720, min(700, d.screen().availableGeometry().height()-16))
        self.d = d
        self.sky = Sky(d.theme)
        self.lay.addWidget(self.sky)
        self.content = scroll(self.lay)
        self.back = OBControl(d.theme, "text", "Back")
        self.next = OBControl(d.theme, "primary", "I understand")
        self.skip = OBControl(d.theme, "text", "Skip")
        row(self.lay, self.back, None, self.skip, self.next)
        self.back.clicked.connect(lambda: self.page(self.i-1))
        self.next.clicked.connect(self.forward)
        self.skip.clicked.connect(self.forward)
        self.page(0)

    def keyPressEvent(self, e):
        if e.key()==Qt.Key_Escape and self.i:
            self.page(self.i-1)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.next.isEnabled():
            self.forward()
        else:
            super().keyPressEvent(e)

    def forward(self):
        if not self.next.isEnabled():
            return
        if self.i == 4:
            update(self.d, "onboarded", True)
            self.accept()
        else:
            self.page(self.i+1)

    def page(self, i):
        self.i = self.sky.index = max(0, i)
        self.sky.update()
        self.back.setVisible(i>0)
        self.next.title = "I understand" if i==1 else "Done" if i==4 else "Continue"
        self.next.setAccessibleName(self.next.title)
        self.next.setEnabled(True)
        self.next.update()
        self.skip.setVisible(i in (2,3))
        l, d = self.content, self.d
        clear(l)
        if i==0:
            self.choice = models(d, l)
            heading(l, "Everything runs locally", "No cloud account, API key or new download is required.")
        elif i==1:
            pick, share = privacy(d,l)
            def valid(*_):
                self.next.setEnabled(not share.group.checkedId() or bool(pick.currentText()))
            pick.currentTextChanged.connect(valid)
            share.selected.connect(valid)
            valid()
            l.addWidget(label("Run history is stored locally in logs/runs. It can include task text and results. Freefall windows are excluded from screenshots.", "muted", True))
        elif i==2:
            heading(l, "Microphone", "Windows controls access for desktop apps.")
            row(l,btn("Open microphone settings",lambda:os.startfile("ms-settings:privacy-microphone"),"secondary"),None)
            toggle(d,l,"startup","Open Freefall at login")
            toggle(d,l,"allow_drive","Allow Drive mode","Real input still needs your explicit consent each session.",True)
            heading(l,"Esc twice, always on","Ctrl+Alt+X ends the Drive session and releases input.")
        elif i==3:
            voice(d,l)
        else:
            self.practice = Practice(d)
            l.addWidget(self.practice)
        l.addStretch()


class SelfTest(QWidget):
    report = Signal(str)

    def __init__(self, d):
        super().__init__()
        self.d = d
        l = layout(self)
        heading(l, "Self-test", "Checks input readiness, capture protection and loopback services. No real input or microphone recording.")
        self.results = QPlainTextEdit()
        self.results.setReadOnly(True)
        self.report.connect(self.results.appendPlainText)
        l.addWidget(self.results)
        row(l, btn("Run checks", self.run, "run"), None)

    def run(self):
        self.results.clear()
        try:
            protect(self.window())
            self.report.emit("PASS   Window capture exclusion")
        except RuntimeError as e:
            self.report.emit(str(e))
        if self.d.preview:
            return
        def check():
            from ffdrive.winutil import input_desktop
            from http.client import HTTPConnection
            def whisper():
                data = io.BytesIO()
                with wave.open(data, "wb") as wav:
                    wav.setparams((1,2,16000,0,"NONE",""))
                    wav.writeframes(bytes(16000))
                header = b'--fftest\r\nContent-Disposition: form-data; name="file"; filename="silence.wav"\r\nContent-Type: audio/wav\r\n\r\n'
                con = HTTPConnection("127.0.0.1",8178,timeout=12)
                con.request("POST", "/v1/audio/transcriptions", header+data.getvalue()+b"\r\n--fftest--\r\n",
                            {"Content-Type":"multipart/form-data; boundary=fftest"})
                res = con.getresponse()
                return res.status==200 and "text" in json.loads(res.read())
            def health():
                con = HTTPConnection("127.0.0.1",8080,timeout=4)
                con.request("GET","/health")
                if json.loads(con.getresponse().read()).get("status")!="ok":
                    return False
                from ffdrive.profiles import PROFILES
                con.request("GET","/v1/models")
                models=json.loads(con.getresponse().read()).get("data",[])
                return any(m.get("id")==PROFILES.get(self.d.loaded_model,{}).get("alias") for m in models)
            def grab():
                import subprocess
                return subprocess.run([str(ROOT/"app/brain/python/python.exe"),"-I","-B","-c",
                    "import mss; s=mss.MSS(); g=s.grab((0,0,1,1)); assert len(g.rgb)==3; s.close()"],
                    creationflags=subprocess.CREATE_NO_WINDOW,timeout=6).returncode==0
            for name, fn in [("Default input desktop",lambda:input_desktop().lower()=="default"),
                             ("Capture API",grab),("Model health",health),("Whisper · silent WAV",whisper)]:
                start = time.monotonic()
                try:
                    ok = fn()
                except Exception:
                    ok = False
                try:
                    self.report.emit(f"{'PASS' if ok else 'FAIL'}   {name}   {time.monotonic()-start:.2f} s")
                except RuntimeError:
                    break
        threading.Thread(target=check,daemon=True).start()


class Settings(Sheet):
    names = ["General", "Voice", "Models", "Safety", "Shortcuts", "Privacy", "Self-test", "About"]

    def __init__(self, d):
        super().__init__(d, "Settings")
        self.d = d
        self.nav = QListWidget()
        self.nav.addItems(self.names)
        self.nav.setFixedWidth(136)
        body = QWidget()
        self.content = scroll(layout(body))
        row(self.lay,self.nav,(body,1),gap=20)
        self.nav.currentRowChanged.connect(self.page)
        self.nav.setCurrentRow(0)

    def page(self, i):
        d,l = self.d,self.content
        clear(l)
        if i==0:
            heading(l,"Behaviour")
            pace = QSlider(Qt.Horizontal)
            pace.setRange(0,2)
            pace.setValue(d.s.get("speed",1))
            pace.valueChanged.connect(lambda v:update(d,"speed",v))
            row(l,label("Careful","muted"),(pace,1),label("Fast","muted"))
            toggle(d,l,"buddy","Show the buddy",default=True)
            toggle(d,l,"follow","Follow my cursor when idle",default=True)
            speed = OBSegments(d.theme, "Pointer speed", ["Slow","Normal","Fast"],
                               ["slow","normal","fast"].index(d.s.get("pointer_speed","normal")))
            speed.selected.connect(lambda n:update(d,"pointer_speed",["slow","normal","fast"][n]))
            row(l,label("Pointer speed"),None,speed)
            heading(l,"Drawing on screen")
            toggle(d,l,"drawing","Let Freefall draw on my screen","Esc clears drawings. Click one to dismiss it.",True)
            heading(l,"Startup")
            toggle(d,l,"startup","Open Freefall at login")
            row(l,btn("Run onboarding again", lambda: Onboarding(d).exec(),"secondary"),None)
        elif i==1:
            voice(d,l)
            heading(l,"Transcription","16 kHz mono · Offline · Review before submitting")
        elif i==2:
            heading(l,"Brain", "Connected to 127.0.0.1" if d.ready else "Local services are offline or loading.")
            self.choice = models(d,l)
            action = btn("Unload" if d.host or d.ready else "Load", d.toggle_services, "secondary")
            def refresh():
                action.setText("Unload" if d.host else "Load")
                for index,button in enumerate(self.choice.buttons()):
                    if button.isEnabled():
                        button.footnote = "Loaded" if d.ready and d.loaded_model==IDS[index] else "Installed"
                        button.update()
            if not d.preview:
                timer = QTimer(action,interval=500,timeout=refresh)
                timer.start()
            row(l, action, None)
            toggle(d,l,"autoload","Start the brain automatically",default=True)
            l.addWidget(label(d.gpu.text(),"muted",True))
        elif i==3:
            heading(l,"Safety","Passwords, sign-ins and UAC are blocked. Payments and unverified sensitive actions still require review.")
            toggle(d,l,"auto_verified","Auto for verified actions","Send verified plain-text Gmail drafts to yourself and save requested downloads without another prompt. Drive consent still applies.")
            seconds = QSpinBox()
            seconds.setRange(3,55)
            seconds.setSuffix(" s")
            seconds.setValue(d.s.get("countdown",15))
            seconds.valueChanged.connect(lambda n:update(d,"countdown",n))
            row(l,label("Confirmation countdown"),None,seconds)
            l.addWidget(label("If you do not choose Now, the action is denied.","muted"))
            toggle(d,l,"allow_drive","Allow Drive mode","A separate consent is required each session.",True)
            heading(l,"Esc twice, always on","Ctrl+Alt+X ends Drive immediately. Clicking or typing takes over.")
            move = OBSegments(d.theme,"Pointer movement",["Pause","Stop"],int(d.s["takeover"]=="stop"))
            move.selected.connect(lambda n:update(d,"takeover",["pause","stop"][n]))
            row(l,label("When I move the mouse"),None,move)
        elif i==4:
            heading(l,"Push to talk")
            voice(d,l)
            for title,key in [("Open command box","Ctrl + Alt + F"),("Stop everything","Esc  Esc"),("Emergency stop","Ctrl + Alt + X")]:
                row(l,label(title),None,OBControl(d.theme,"keycap",key,small=True))
        elif i==5:
            privacy(d,l)
            toggle(d,l,"memory","Remember recent requests","Use local session context outside private mode.")
            toggle(d,l,"redact_typing","Redact typed actions in logs","Task results can still include private information.")
        elif i==6:
            self.test = SelfTest(d)
            l.addWidget(self.test)
        else:
            heading(l,"Freefall for Windows","Local Python client · Vulkan · Whisper")
            logs = QPlainTextEdit(d.logs.toPlainText())
            logs.setReadOnly(True)
            l.addWidget(logs)
            row(l,btn("Copy diagnostics",lambda: QApplication.clipboard().setText(
                f"Freefall Windows · Python {sys.version.split()[0]} · preferred {d.s['model']} · loaded {d.loaded_model} · ready={d.ready}"),"secondary"),None)
        l.addStretch()


class History(Sheet):
    def __init__(self,d,selected=None):
        super().__init__(d, "History", 780, 520)
        self.items = d.samples if d.preview else list(runs())
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search tasks")
        self.lay.addWidget(self.find)
        self.list = QListWidget()
        self.list.setFixedWidth(265)
        body = QWidget()
        self.detail = scroll(layout(body))
        row(self.lay,self.list,(body,1),gap=16)
        self.list.currentRowChanged.connect(self.show_run)
        self.find.textChanged.connect(self.filter)
        self.filter("")
        if selected in self.items:
            self.list.setCurrentRow(self.items.index(selected))

    def filter(self,text):
        self.list.clear()
        self.matches = [ev for ev in self.items if text.lower() in str(ev[0].get("task","")).lower()]
        for ev in self.matches:
            date = datetime.fromtimestamp(ev[0].get("t",0))
            delta = (datetime.now().date()-date.date()).days
            day = {0:"Today",1:"Yesterday"}.get(delta, "Earlier")
            self.list.addItem(f"{day}    {date:%H:%M}   ·   {ev[0].get('mode','')}\n{str(ev[0].get('task','Local task'))[:80]}")
        self.list.setCurrentRow(0)
        if not self.matches:
            self.show_run(-1)

    def show_run(self,i):
        l = self.detail
        clear(l)
        if i<0:
            l.addWidget(label("No tasks match your search" if self.find.text() else "No tasks yet","muted"))
            return
        ev = self.matches[i]
        first, last = ev[0],ev[-1]
        l.addWidget(label(str(first.get("task") or "Local task"),"title",True))
        seconds = (last.get("total_ms") or 0)/1000
        l.addWidget(label(f"{last.get('status','Incomplete').title()}   ·   {seconds:.2f} s" if seconds else "Timing unavailable","mono"))
        l.addWidget(label(str(last.get("summary","No result recorded.")), wrap=True))
        heading(l, "Steps")
        for e in ev:
            kind = e.get("ev")
            if kind not in ("action","route","verify","infer","confirm"):
                continue
            action = e.get("line") or e.get("label") or e.get("method") or e.get("summary") or "Model inference"
            duration = f"{e['ms']} ms" if e.get("ms") is not None else f"+{e.get('t',0)-first.get('t',0):.2f} s"
            row(l, (label(str(action),wrap=True),1),label(duration,"mono"))
            if seconds and e.get("ms"):
                bar = frame()
                bar.setFixedHeight(5)
                stack = layout(bar,True,gap=0)
                for color,ms in [("#5E9BFF",e.get("prompt_ms",0) or 0),
                                 ("#1FA971" if kind=="verify" else "#FF6233",e["ms"]-(e.get("prompt_ms",0) or 0))]:
                    if ms>0:
                        part = QFrame()
                        part.setStyleSheet(f"background:{color};border-radius:2px;")
                        part.setToolTip(f"{ms} ms")
                        stack.addWidget(part,int(ms)+1)
                stack.addStretch(max(1,int(seconds*1000-e["ms"])))
                l.addWidget(bar)
            if e.get("why"):
                l.addWidget(label(str(e["why"]),"muted",True))
        l.addStretch()
