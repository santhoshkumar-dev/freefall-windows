"""Local onboarding, preferences, practice, diagnostics and run history."""
import ctypes
import io
import json
import os
import re
import sys
import threading
import time
import urllib.request
import wave
import winreg
from datetime import datetime
from PySide6.QtCore import Qt, QPointF, QTimer, QRectF, Signal
from PySide6.QtGui import QPainter, QPen, QColor, QFontMetrics
from PySide6.QtWidgets import (QAbstractButton, QApplication, QWidget, QComboBox, QStackedWidget, QFrame,
    QLineEdit, QCheckBox, QSpinBox, QListWidget, QButtonGroup, QPlainTextEdit,
    QSlider, QHBoxLayout, QVBoxLayout, QSizePolicy)
from .common import (BACK, CLOSE, NEXT, READ, ROOT, Sheet, row, layout, label, btn, frame, clear, scroll,
                     drop, runs)
from ffdrive.mind import bare
from . import colours
from .theme import OBControl, OBSegments, gradient, draw_text, box, protect
from .runtime import user32

START_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def command():
    """How Windows starts Freefall. That process watches the real one, and starts it again after a crash."""
    return f'"{os.path.join(os.path.dirname(sys.executable),"pythonw.exe")}" "{ROOT / "FreefallDesk.pyw"}"'


def starts():
    """Whether Windows really starts Freefall after the sign-in. Its own list of startup apps can switch that off."""
    def entry(path):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return winreg.QueryValueEx(key, "FreefallDesk")[0]
        except FileNotFoundError:
            return None
    switched = entry(r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run")
    return entry(START_KEY) == command() and not (switched and switched[0] & 1)


def startup(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, START_KEY) as key:
        if on:
            winreg.SetValueEx(key, "FreefallDesk", 0, winreg.REG_SZ, command())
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
        except OSError:
            d.note("Windows did not let me change that.", "err")
            return
    if key in ("private","private_app","allow_drive","gemini_auto_drive","gemini_direct_tasks","foundry_direct_tasks","openai_direct_tasks","redact_typing"):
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
    if key == "colors":
        d.theme.wear(value)
    if key == "voice_replies" and d.setup:
        d.setup.wear()
    if key in ("private","private_app","allow_drive","gemini_auto_drive","gemini_direct_tasks","foundry_direct_tasks","openai_direct_tasks","redact_typing"):
        d.mode_changed()


SENDS = ("gemini_direct_tasks", "openai_direct_tasks", "foundry_direct_tasks", "gemini_auto_drive", "gemini_send_voice_on_finish", "gemini_auto_voice", "auto_verified")


def warning(d, key, title, detail, on):
    """What has to be asked before a switch is turned by voice: (question, what the answer has to name), or None."""
    if key in SENDS and on:
        return f"{title}. {detail}", "allow"
    if key == "local_voice" and not on:
        return "Then the sound of your voice leaves this PC.", "allow"
    if key in ("private", "redact_typing") and on or key in ("gemini_continuous", "allow_drive") and not on:
        return "After that I can't hear you or work for you, and somebody has to switch it back by hand.", ""
    if key in ("gemini_direct_tasks", "openai_direct_tasks", "foundry_direct_tasks", "gemini_auto_drive") and not on:
        return "Then I only write down what you say, and start nothing by myself.", ""
    if key == "voice_replies" and not on:
        return "Then I only show what I say, my questions too.", ""
    if key in ("startup", "gemini_live_start") and not on:
        return "Then somebody has to help you after a restart.", ""
    return ("I would start by myself each time you sign in to Windows.", "") if key == "startup" else None


def toggle(d, l, key, title, detail="", default=False):
    w = OBControl(d.theme, "switch", title, detail or title,
                  detail=detail, checked=d.s.get(key, default))
    w.toggled.connect(lambda on: update(d, key, on))
    w.before = lambda on: warning(d, key, title, detail, on)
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
            "Each request sends your words, a picture of the window in front and the names of its controls. Password fields and protected windows are left out. View sends text or one attached window. Gemini Live receives voice clips. Private mode blocks cloud sharing.")
    if d.s.get("cloud_mode") == "Cloud":
        if d.s.get("cloud_provider")=="gemini":
            toggle(d,l,"gemini_direct_tasks","Send tasks directly to Gemini",
                   "Run sends text, attached images and Drive window context to Google. Multiple calls may be billed. Turn off to review each request.")
        elif d.s.get("cloud_provider")=="openai":
            toggle(d,l,"openai_direct_tasks","Send tasks directly to OpenAI",
                   "Runs typed and spoken tasks without a review. Text, window images and control labels go to OpenAI, and every call is charged.")
        elif d.s.get("cloud_provider")=="foundry":
            toggle(d,l,"foundry_direct_tasks","Send tasks directly to Foundry",
                   "Runs typed and spoken tasks without a review. Text, window images and control labels go to the Azure account in your .env file, which is billed.")
        toggle(d,l,"private","Block cloud sharing","Pause cloud requests and voice until you turn this off.")
        toggle(d,l,"redact_typing","Redact typed actions","Also blocks cloud requests while enabled.")
        return
    share = OBSegments(d.theme, "Share", ["Whole screen", "One app"], int(d.s.get("private", False)))
    row(l, share, None)
    pick = QComboBox()
    pick.setPlaceholderText("Pick an app")
    pick.setAccessibleName("App to share")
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
                self.d.talk_unavailable = False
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
    if d.s.get("cloud_mode") == "Cloud":
        foundry = d.s.get("cloud_provider") == "foundry"
        local = d.s.get("local_voice", True)
        heading(l, "Your voice stays on this PC" if local else "Azure Whisper" if foundry else "Gemini Live 1",
                "Qwen3-ASR writes down what you say, on your graphics card. Only the words go to the model that does the task. Nearby speech can trigger actions."
                if local else "Azure receives each phrase after you pause. Nearby speech can trigger actions and listening can incur charges."
                if foundry else "Google receives the audio. Live mode streams audio to Google until stopped. Nearby speech can trigger actions and listening can incur charges.")
        from .runtime import VOICE_PROVIDERS
        if d.s.get("cloud_provider") not in VOICE_PROVIDERS:
            l.addWidget(label("Select Google Gemini in Models to use voice.", "accent"))
            return
        if foundry:
            l.addWidget(label("To run spoken tasks without a review, turn on Send tasks directly to Foundry in Privacy.", "muted", True))
        if d.s.get("cloud_provider") == "openai" and not local:
            l.addWidget(label("Gemini Live turns your speech into text with your saved Gemini key. OpenAI then does the task. "
                              "To run spoken tasks without a review, turn on Send tasks directly to OpenAI in Privacy.", "muted", True))
        key_label = label("", "headline")
        def show_shortcut():
            key = d.s.get("talk_key",32)
            key_label.setText("Choose a free shortcut" if getattr(d,"talk_unavailable",False) else
                              ("Toggle live mic   ·   " if d.continuous_enabled() else "Hold to talk   ·   ") +
                              "Ctrl + Alt + " + ("Space" if key==32 else chr(key)))
        show_shortcut()
        timer = QTimer(key_label, interval=350, timeout=show_shortcut)
        timer.start()
        l.addWidget(key_label)
        toggle(d,l,"local_voice","Keep my voice on this PC",
               "Uses about 1 GB of your graphics memory while Freefall is open. Turn off to use "+
               ("Azure Whisper, up to 3 phrases a minute." if foundry else "Gemini Live, which streams the audio to Google."),True)
        if foundry:
            toggle(d,l,"gemini_continuous","Continuous listening",
                   "Start once and speak naturally. Say “go to sleep” or click the mic to end. Turn off to record one clip at a time, which goes to Azure.",True)
            toggle(d,l,"gemini_live_start","Start listening when Freefall opens","Nearby voices may control Drive.")
            toggle(d,l,"voice_replies","Speak the replies","Off: every answer is shown as text. On: the Windows voice on this PC also reads it out.")
            toggle(d,l,"gemini_auto_voice","Run spoken Drive commands immediately",
                   "Automatic Drive and direct sending must be on. A misheard command can cause an unintended action.")
            l.addWidget(Recorder(d))
            return
        toggle(d,l,"gemini_continuous","Continuous listening",
               "Start once and speak naturally. Say “go to sleep” or click the mic to end. With your voice sent to Gemini, this needs direct audio below.",True)
        toggle(d,l,"voice_replies","Speak the replies","Off: every answer is shown as text. On: the Windows voice on this PC also reads it out.")
        toggle(d,l,"gemini_send_voice_on_finish","Send audio directly to Gemini",
               "Allow live streaming or send a finished clip immediately. Turn off for single clips with review.")
        toggle(d,l,"gemini_auto_voice","Run spoken Drive commands immediately",
               "Automatic Drive and direct sending must be on. A misheard command can cause an unintended action.")
        toggle(d,l,"gemini_live_start","Start listening when Freefall opens",
               "Nearby voices may control Drive. With your voice sent to Gemini, audio streams to Google at launch.")
        l.addWidget(Recorder(d))
        return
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
        self.setFixedHeight(148)
        theme.changed.connect(self.update)

    def paintEvent(self, event):
        from PySide6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        rect = QRectF(self.rect())
        path.addRoundedRect(rect, 18, 18)
        p.setClipPath(path)
        p.fillRect(rect, gradient(rect, self.t.sky))
        p.setPen(Qt.NoPen)
        w = self.width()
        for r, a in [(85,26),(65,44),(44,205)]:
            p.setBrush(QColor(255,248,226,a))
            p.drawEllipse(QRectF(w*.5-r,92-r,r*2,r*2))
        for y, color in [(88,self.t.p.canopyHi),(109,self.t.p.canopy),(128,self.t.p.canopyDeep)]:
            hills = QPainterPath()
            hills.moveTo(0, y-18)
            hills.cubicTo(w*.35, y-55 if y==109 else y+60, w*.65, y+50, w, y-32)
            hills.lineTo(w,160)
            hills.lineTo(0,160)
            p.fillPath(hills,QColor(color).darker(160 if self.t.dark else 100))
        from .glass import blossom
        blossom(p,QPointF(w*.5,73),72,"working",1.0,still=True)
        p.end()


class Swatch(QAbstractButton):
    """One colour set: the blossom as it looks with it, and its name."""

    def __init__(self, d, name):
        super().__init__()
        self.d, self.name = d, name
        self.setText(colours.get(name).label)
        self.setAccessibleName(f"{colours.get(name).label} colours")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedHeight(78)
        self.setMinimumWidth(74)
        self.setChecked(d.theme.scheme == name)
        self.clicked.connect(lambda: update(d, "colors", name))
        d.theme.changed.connect(self.worn)

    def worn(self):
        self.setChecked(self.d.theme.scheme == self.name)
        self.update()

    def paintEvent(self, event):
        from .glass import blossom
        p, t = QPainter(self), self.d.theme
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self.isChecked() or self.underMouse() or self.hasFocus():
            box(p, r, 12, t.ob.cardOn if self.isChecked() else t.ob.card, t.p.canopy if self.isChecked() or self.hasFocus() else t.ob.line, 1.6 if self.isChecked() else 1)
        blossom(p, QPointF(r.center().x(), r.top() + 29), 42, "working", 1.0, still=True, name=self.name)
        draw_text(p, QRectF(r.left(), r.bottom() - 21, r.width(), 17), self.text(), t.ob.ink, "label" if self.isChecked() else "callout")
        p.end()


def swatches(d, l):
    """All colour sets, six in a row."""
    names = list(colours.SETS)
    for start in range(0, len(names), 6):
        row(l, *[(Swatch(d, name), 1) for name in names[start:start + 6]])


class Practice(QWidget):
    def __init__(self,d):
        super().__init__()
        l = layout(self)
        card = frame()
        q = layout(card, inset=18)
        heading(q, "Practice directory", "Try finding Jev. Only this sample list changes.")
        self.field = QLineEdit()
        self.field.setPlaceholderText("Search people")
        self.field.setAccessibleName("Search people")
        row(q, (self.field,1), btn("Search", self.search, "run"))
        self.people = QListWidget()
        self.people.setAccessibleName("People")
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

    def found(self):
        return [self.people.item(i).text() for i in range(self.people.count()) if not self.people.item(i).isHidden()]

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


class Tutor(Sheet):
    """“Show me how it works”: something to try that can go wrong nowhere."""
    def __init__(self, d):
        super().__init__(d, "Practice", 520, 420)
        self.practice = Practice(d)
        self.lay.addWidget(self.practice)

    def main(self):
        return None

    def intro(self):
        return ("This is a page to practice on. Nothing here leaves the PC or changes anything. There is a list of three people. "
                "Say: search for Jev. Or “show me”, and I do it. Say “close” when you have seen enough.")

    def answer(self, text):
        return searched(self.practice, self, text) or super().answer(text)


def searched(practice, sheet, text):
    """“Search for Mira” and “show me” on the practice page."""
    if bare(text) in ("show me", "show me how", "show me how it works", "watch") and practice.isVisibleTo(sheet):
        practice.demo()
        sheet.tell("I click the search field, type Jev, and find one person.")
        return True
    m = re.fullmatch(r"(?:please )?(?:search|look|find|type)(?: for)? (?!me\b)(.{2,40})", bare(text))
    if not m or not practice.isVisibleTo(sheet):
        return False
    practice.field.setText(next((n.split()[0] for n in ("Jev Lindqvist", "Mira Chen", "Sam Miller") if m[1].split()[0] in n.lower()), m[1]))
    practice.search()
    found = practice.found()
    sheet.tell(f"I typed that and pressed Search. Found: {', '.join(found)}." if found else "I typed that and pressed Search. Nobody has that name. Try “search for Mira”.")
    return True


class Onboarding(Sheet):
    def __init__(self, d):
        super().__init__(d, "Freefall", 564, min(566, d.screen().availableGeometry().height()-24))
        self.d = d
        self.lay.setContentsMargins(26,18,26,22)
        self.content = scroll(self.lay)
        self.back = btn("Back", lambda:self.page(self.i-1))
        self.progress = label("", "muted")
        self.next = btn("Continue", self.forward, "run")
        self.next.setMinimumSize(126,40)
        row(self.lay,self.back,self.progress,None,self.next)
        self.page(0)

    def keyPressEvent(self, e):
        if e.key()==Qt.Key_Escape and self.i:
            self.page(self.i-1)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.forward()
        else:
            super().keyPressEvent(e)

    # ---- by voice
    def intro(self):
        lines = self.texts()
        return f"Page {self.i + 1} of 5. " + " ".join(line.rstrip(".") + "." for line in lines if not re.match(r"\d  /", line))[:400].rsplit(". ", 1)[0] + ". Say “next”, “back” or “close”."

    def answer(self, text):
        asked = self.d.setup.question and bare(text) not in CLOSE | NEXT | BACK | READ
        return bool(asked) and self.d.setup.hear(text) or self.i == 4 and searched(self.practice, self, text) or super().answer(text)

    def turn(self, step):
        if self.i + step < 0:
            self.tell("This is the first page.")
        elif self.i == 4 and step > 0:
            self.forward()
        else:
            self.page(self.i + step)
            self.tell(self.intro())
        return True

    def leave(self):
        """Closed by voice, Freefall stays: whoever cannot use a hand could not start it again."""
        self.d.setup.hands, self.d.setup.question = True, None
        self.accept()
        if not self.d.setup.allowed():
            self.tell("The window is closed, and I still listen. Say “set up hands-free” to go on.")

    def forward(self):
        if self.i == 4:
            update(self.d,"onboarded",True)
            self.accept()
        else:
            self.page(self.i+1)

    def page(self,i):
        self.i = i
        self.progress.setText(f"{i+1}  /  5")
        self.back.setVisible(i>0)
        self.next.setText(["Get started","Continue","Continue","Continue","Open Freefall"][i])
        l,d = self.content,self.d
        clear(l)
        l.setSpacing(14)
        def copy(title, detail):
            l.addWidget(label(title,"display",True))
            l.addWidget(label(detail,"body",True))
        def item(title,detail):
            card = frame()
            inner = layout(card,inset=14,gap=4)
            inner.addWidget(label(title,"headline"))
            inner.addWidget(label(detail,"body",True))
            l.addWidget(card)
        if i==0:
            l.addWidget(Sky(d.theme))
            copy("Meet Freefall","Ask about a window or let Freefall use your mouse and keyboard to get something done.")
            item("Without your hands","Answer the question that you hear, or say “set up hands-free”.")
            item("Ctrl + Alt + F","Bring up the command bar from any app. Press it again to hide.")
            row(l,btn("Set up hands-free", d.setup.begin, "secondary"),None)
        elif i==1:
            copy("Choose your model","Use Gemini for desktop tasks and voice, or choose a different provider. You can change this later.")
            from .cloud_settings import controls
            controls(d,l,setup=True)
        elif i==2:
            cloud = d.s.get("cloud_mode") == "Cloud"
            copy("Choose how to work","Switch modes from the command bar whenever you need to.")
            item("View", "Ask a text question, or attach one window for an answer about what you see." if cloud else "Ask questions without giving Freefall control.")
            item("Drive","The provider can see task windows, visible documents and control labels. Automatic Drive starts immediately. Multiple calls may be billed." if cloud else "Freefall uses your mouse and keyboard. The local model plans each step.")
            item("Stop anytime","Say “stop”, or press Esc twice or Ctrl + Alt + X. Moving the pointer interrupts Drive.")
        elif i==3:
            copy("Use your voice","You can always type instead. This step does not record audio.")
            voice(d,l)
        else:
            copy("Try a task","Search this sample directory or watch a demonstration. No requests leave this practice screen.")
            self.practice = Practice(d)
            l.addWidget(self.practice)
        l.addStretch()


class SelfTest(QWidget):
    report = Signal(str)
    over = Signal(str)

    def __init__(self, d):
        super().__init__()
        self.d = d
        l = layout(self)
        heading(l, "Self-test", "Checks desktop access, capture protection and model setup without sending input or recording audio.")
        self.results = QPlainTextEdit()
        self.results.setReadOnly(True)
        self.results.setAccessibleName("Results of the self-test")
        self.over.connect(lambda text: self.window().tell(text))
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
            checks = [("Default input desktop",lambda:input_desktop().lower()=="default")]
            if self.d.s.get("cloud_mode")=="Cloud":
                from ffdrive.cloud import credential,endpoint,valid_model
                code = self.d.s.get("cloud_provider")
                checks += [("Model ID", lambda:valid_model(self.d.s.get("cloud_models",{}).get(code))),
                           ("Saved API key",lambda:bool(credential(code,endpoint(code,self.d.s.get("cloud_endpoints",{}).get(code,"")))))]
            else:
                checks += [("Capture API",grab),("Model health",health),("Whisper · silent WAV",whisper)]
            failed = []
            for name, fn in checks:
                start = time.monotonic()
                try:
                    ok = fn()
                except Exception:
                    ok = False
                if not ok:
                    failed.append(name)
                try:
                    self.report.emit(f"{'PASS' if ok else 'FAIL'}   {name}   {time.monotonic()-start:.2f} s")
                except RuntimeError:
                    return
            self.over.emit("These checks failed: " + ", ".join(failed) + "." if failed else "All checks passed.")
        threading.Thread(target=check,daemon=True).start()


class Settings(Sheet):
    names = ["General", "Voice", "Models", "Safety", "Shortcuts", "Privacy", "Self-test", "About"]

    def __init__(self, d):
        super().__init__(d, "Settings", 804, min(674,d.screen().availableGeometry().height()-24))
        self.d = d
        self.nav = QListWidget()
        self.nav.addItems(self.names)
        self.nav.setFixedWidth(158)
        self.nav.setObjectName("navigation")
        self.nav.setAccessibleName("Pages of the settings")
        body = QWidget()
        self.content = scroll(layout(body))
        row(self.lay,self.nav,(body,1),gap=20)
        self.nav.currentRowChanged.connect(self.page)
        self.nav.setCurrentRow(0)

    # ---- by voice
    def main(self):
        return None             # no button here is an answer to a question

    def intro(self):
        return (f"My settings, page {self.names[self.nav.currentRow()]}. The pages are: {', '.join(self.names)}. Say the name of a page, “read it”, or “close”. "
                "For the settings of Windows say “close”, and then “open settings”.")

    def read(self):
        switches = [f"{w.title}: {'on' if w.isChecked() else 'off'}." for w in self.shown(OBControl) if w.kind == "switch"]
        rest = [name for name, _, w in self.choices() if not isinstance(w, tuple) and getattr(w, "kind", "") != "switch"]
        return (f"{self.names[self.nav.currentRow()]}. " + " ".join(switches or [line.rstrip(".:") + "." for line in self.texts() if line not in self.names]) +
                (" Buttons: " + ", ".join(rest) + "." if rest else "") + (" Say, for example: turn off " + switches[0].split(":")[0] + "." if switches else ""))

    def chosen(self, name):
        QTimer.singleShot(0, self, lambda: self.tell(self.read(), 500))      # a new page is only there a moment later

    def page(self, i):
        d,l = self.d,self.content
        clear(l)
        l.addWidget(label(self.names[i],"display"))
        if i==0:
            heading(l,"Colours","The blossom and the panel. Answers and the pointer stay dark. Or say “change your colour to mint”.")
            swatches(d,l)
            heading(l,"Pointer movement")
            pace = QSlider(Qt.Horizontal)
            pace.setRange(0,2)
            pace.setAccessibleName("Pointer movement, from careful to fast")
            pace.setValue(d.s.get("speed",1))
            pace.valueChanged.connect(lambda v:update(d,"speed",v))
            row(l,label("Careful","muted"),(pace,1),label("Fast","muted"))
            toggle(d,l,"buddy","Show Freefall's own pointer","It is dark. Yours stays where you left it.",default=True)
            speed = OBSegments(d.theme, "Pointer speed", ["Slow","Normal","Fast"],
                               ["slow","normal","fast"].index(d.s.get("pointer_speed","normal")))
            speed.selected.connect(lambda n:update(d,"pointer_speed",["slow","normal","fast"][n]))
            row(l,label("Pointer speed"),None,speed)
            heading(l,"Drawing on screen")
            toggle(d,l,"drawing","Let Freefall draw on my screen","Words, lines and shapes over your apps. “Clear the screen” or Esc removes them.",True)
            heading(l,"Startup")
            if not d.preview:
                try:
                    d.s["startup"] = starts()       # Windows decides, not what was chosen here once
                except OSError:
                    pass
            toggle(d,l,"startup","Open Freefall at login")
            row(l,btn("Set up hands-free", self.set_up,"secondary"),btn("Run onboarding again", lambda: Onboarding(d).exec(),"secondary"),None)
        elif i==1:
            voice(d,l)
            if d.s.get("cloud_mode") != "Cloud":
                heading(l,"Transcription","16 kHz mono · Offline · Review before submitting")
        elif i==2:
            from .cloud_settings import controls as cloud_controls
            cloud_controls(d, l, on_mode=lambda:self.page(2))
            heading(l,"Benchmark")
            toggle(d,l,"benchmark_planner","Benchmark model planning",
                   "Use the selected model for Drive action selection. Windows safety and outcome checks still apply.")
            toggle(d,l,"log_runs","Save benchmark metrics locally",
                   "Keep model, turn times, token counts and outcomes in the local run log.")
            if d.s.get("cloud_mode") == "Cloud":
                l.addStretch()
                return
            heading(l,"Local model", "Connected to 127.0.0.1" if d.ready else "Local services are offline or loading.")
            self.choice = models(d,l)
            action = btn("Unload" if d.host or d.ready else "Load", d.toggle_services, "secondary")
            def refresh():
                action.setText("Unload" if d.host else "Load")
                action.setEnabled(bool(d.host or d.s.get("cloud_mode") != "Cloud"))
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
            heading(l,"Safety","Passwords, sign-ins and UAC are blocked. What you did not ask for is never sent, bought or deleted.")
            if d.s.get("cloud_mode")=="Cloud" and d.s.get("cloud_provider") in ("gemini","foundry","openai"):
                toggle(d,l,"gemini_auto_drive","Automatic Drive",
                       "Start cloud tasks without session approval when direct sending is on in Privacy. Say “stop” or press Ctrl+Alt+X to interrupt.")
            toggle(d,l,"eyes","Let the AI see the screen and decide",
                   "Your own words go to the AI together with a picture of the window in front, and it decides what you mean. Off: the earlier planner, which knows only words and has fixed rules.",True)
            toggle(d,l,"computer_tool","Use the model's computer tool as well",
                   "For what only shows in the picture, such as a canvas, a slider or a map. Every action goes through the same checks. Works with Foundry and OpenAI.",True)
            toggle(d,l,"ask_first","Ask before sending, paying and deleting",
                   "Off: what you asked for is done at once, and a misheard name cannot be stopped any more. On: Freefall shows what it is about to do and waits for your yes.")
            toggle(d,l,"auto_verified","Auto for verified actions","Send verified plain-text Gmail drafts to yourself and save requested downloads without another prompt. Drive consent still applies.")
            seconds = QSpinBox()
            seconds.setRange(3,55)
            seconds.setSuffix(" s")
            seconds.setAccessibleName("Confirmation countdown in seconds")
            seconds.setValue(d.s.get("countdown",15))
            seconds.valueChanged.connect(lambda n:update(d,"countdown",n))
            row(l,label("Confirmation countdown"),None,seconds)
            l.addWidget(label("If you do not choose Now, the action is denied.","muted"))
            toggle(d,l,"allow_drive","Allow Drive mode","Turn off to keep Freefall in View mode.",True)
            heading(l,"Esc twice, always on","Say “stop”, or press Ctrl+Alt+X: that ends Drive immediately. Clicking or typing takes over.")
            move = OBSegments(d.theme,"Pointer movement",["Pause","Stop"],int(d.s["takeover"]=="stop"))
            move.selected.connect(lambda n:update(d,"takeover",["pause","stop"][n]))
            row(l,label("When I move the mouse"),None,move)
        elif i==4:
            key = d.s.get("talk_key",32)
            row(l,label("Toggle live microphone" if d.continuous_enabled() else "Push to talk"),None,label("Ctrl + Alt + "+("Space" if key==32 else chr(key)),"headline"))
            for title,key in [("Open command box","Ctrl + Alt + F"),("Stop everything","Esc  Esc"),("Emergency stop","Ctrl + Alt + X")]:
                row(l,label(title),None,OBControl(d.theme,"keycap",key,small=True))
            heading(l,"By voice","Say “what can I say” for the list. “Stop” ends a task, “go to sleep” rests the microphone, “Freefall settings” brings you here.")
        elif i==5:
            privacy(d,l)
            if d.s.get("cloud_mode")=="Cloud":
                l.addStretch()
                return
            toggle(d,l,"memory","Remember recent requests","Use local session context outside private mode.")
            toggle(d,l,"redact_typing","Redact typed actions in logs","Task results can still include private information.")
        elif i==6:
            self.test = SelfTest(d)
            l.addWidget(self.test)
        else:
            heading(l,"Freefall for Windows",d.s.get("cloud_mode","Local")+" · Desktop assistant")
            logs = QPlainTextEdit(d.logs.toPlainText())
            logs.setReadOnly(True)
            logs.setAccessibleName("Diagnostics")
            l.addWidget(logs)
            row(l,btn("Copy diagnostics",lambda: QApplication.clipboard().setText(
                f"Freefall Windows · Python {sys.version.split()[0]} · preferred {d.s['model']} · loaded {d.loaded_model} · ready={d.ready}"),"secondary"),None)
        l.addStretch()


    def set_up(self):
        self.accept()
        self.d.setup.begin()


class History(Sheet):
    def __init__(self,d,selected=None):
        super().__init__(d, "History", 780, 520)
        self.items = d.samples if d.preview else list(runs())
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search tasks or models")
        self.find.setAccessibleName("Search tasks or models")
        self.lay.addWidget(self.find)
        self.list = QListWidget()
        self.list.setFixedWidth(265)
        self.list.setAccessibleName("Tasks")
        body = QWidget()
        self.detail = scroll(layout(body))
        row(self.lay,self.list,(body,1),gap=16)
        self.list.currentRowChanged.connect(self.show_run)
        self.find.textChanged.connect(self.filter)
        self.filter("")
        if selected in self.items:
            self.list.setCurrentRow(self.items.index(selected))

    # ---- by voice
    def summary(self):
        i = self.list.currentRow()
        if not 0 <= i < len(self.matches):
            return "There is no task."
        first, last = self.matches[i][0], self.matches[i][-1]
        name = str(first.get("task") or first.get("model") or "Task")[:80].rstrip(".")
        return f"Task {i+1} of {len(self.matches)}: {name}. {str(last.get('status') or 'no result').capitalize()}. {str(last.get('summary') or '')[:200]}"

    def intro(self):
        return f"History. {self.summary()} Say “next”, “back”, “read it” or “close”."

    def read(self):
        return self.summary()

    def turn(self, step):
        i = self.list.currentRow() + step
        if 0 <= i < self.list.count():
            self.list.setCurrentRow(i)
            self.tell(self.summary())
        else:
            self.tell("There is no other task in that direction.")
        return True

    def filter(self,text):
        self.list.clear()
        self.matches = [ev for ev in self.items if text.lower() in (str(ev[0].get("task", ""))+" "+str(ev[0].get("model", ""))).lower()]
        for ev in self.matches:
            date = datetime.fromtimestamp(ev[0].get("t",0))
            delta = (datetime.now().date()-date.date()).days
            day = {0:"Today",1:"Yesterday"}.get(delta, "Earlier")
            self.list.addItem(f"{day}    {date:%H:%M}   ·   {ev[0].get('mode','')}\n{str(ev[0].get('model') or ev[0].get('task') or 'Task')[:80]}")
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
        l.addWidget(label(str(first.get("model") or first.get("task") or "Task"),"title",True))
        seconds = (last.get("total_ms") or 0)/1000
        l.addWidget(label(f"{last.get('status','Incomplete').title()}   ·   {seconds:.2f} s" if seconds else "Timing unavailable","mono"))
        l.addWidget(label(str(last.get("summary","No result recorded.")), wrap=True))
        calls = [x for x in ev if x.get("ev")=="cloud_usage"]
        if calls:
            heading(l,"Cloud usage",f"{len(calls)} calls  ·  {sum(x.get('prompt_n') or 0 for x in calls)} input tokens  ·  {sum(x.get('gen_n') or 0 for x in calls)} output tokens")
        elif str(first.get("model","")).startswith("gemini:"):
            heading(l,"No completed model calls","Windows shortcut" if any(e.get("ev")=="route" for e in ev) else "No usage recorded")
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
                for color,ms in [(d.theme.p.canopyHi.name(),e.get("prompt_ms",0) or 0),
                                 ((d.theme.p.landed if kind=="verify" else d.theme.p.canopy).name(),e["ms"]-(e.get("prompt_ms",0) or 0))]:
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
