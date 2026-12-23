"""One user-started listening session, independent of task and window lifetimes."""
import json
import re
import time
from PySide6.QtCore import QObject,QProcess,QTimer
from PySide6.QtWidgets import QApplication
from .runtime import ROOT,BRAIN_PY
from .live_voice import Microphone
from .speech import stop_phrase
from .spoken import Spoken
from ffdrive.cloud import permits_text


class Continuous(QObject):
    def __init__(self,desk):
        super().__init__(desk)
        self.d=desk
        self.active=False
        self.proc=self.mic=None
        self.pending=self.previous=""
        self.partial=self.whisper=False
        self.provider=None
        self.voice=Spoken(self)
        self.retry=QTimer(self,singleShot=True,timeout=self.connect_live)
        self.poll=QTimer(self,interval=40,timeout=self.pump)
        self.watch=QTimer(self,singleShot=True,interval=25000,timeout=self.reconnect)

    def toggle(self):
        if self.active:
            self.end()
            return
        d=self.d
        if (not d.gemini_voice_ready() or d.recording or d.task or d.preview or
                QApplication.activeModalWidget() or not d.continuous_enabled()):
            return
        d.stop_gemini_audio()
        self.active=True
        self.provider=d.s.get("cloud_provider")
        self.whisper=d.live_engine()=="whisper"
        if d.s.get("voice_replies",True):
            self.voice.start()
        self.failures=0
        self.connect_live()

    def status(self,text):
        d=self.d
        name="Foundry Whisper" if self.whisper else "Gemini Live"
        self.state=text
        d.tray.setToolTip(f"Freefall · {name} · "+text)
        d.pill.text.setText(name+"   ·   "+text)
        if not d.pill.isVisible():
            from .theme import protect
            d.pill.place()
            protect(d.pill)
            d.pill.show()
        d.controls()

    def connect_live(self):
        if not self.active:
            return
        self.status("Connecting…")
        proc=self.proc=QProcess(self)
        proc.readyReadStandardOutput.connect(lambda:self.receive(proc))
        proc.finished.connect(lambda *_:self.closed(proc))
        proc.errorOccurred.connect(lambda err:self.closed(proc) if err==QProcess.FailedToStart else None)
        self.watch.start()
        proc.start(str(BRAIN_PY),["-I","-B",str(ROOT/("ffdrive/foundry_live.py" if self.whisper else "ffdrive/live_session.py"))])

    def closed(self,proc):
        if proc is self.proc:
            self.receive(proc)
            if proc is self.proc:
                self.reconnect()

    def release(self):
        self.watch.stop()
        self.poll.stop()
        self.partial=False
        if self.mic:
            self.mic.close()
            self.mic=None
        p,self.proc=self.proc,None
        if p:
            p.closeWriteChannel()
            p.kill()
            p.waitForFinished(500)
            p.deleteLater()

    def reconnect(self,rotate=False):
        self.release()
        self.pending=""
        if not self.active:
            return
        self.failures=0 if rotate else self.failures+1
        if self.failures>3 and self.use_whisper():
            return
        if self.failures>3:
            self.end("Voice disconnected. Check your network"+("" if self.whisper else " and Live access")+", then start the mic again.")
            return
        self.status("Reconnecting…")
        self.retry.start(100 if rotate else 800*self.failures)

    def use_whisper(self):
        """Foundry only: carry on with slower speech recognition on Azure, and say so."""
        if self.provider!="foundry" or self.whisper:
            return False
        self.release()
        self.pending=""
        self.whisper=True
        self.failures=0
        self.d.handsfree.panel.present("Gemini Live is unavailable. Listening with Azure Whisper, up to 3 phrases a minute.",True)
        self.connect_live()
        return True

    def reply(self):
        text=str(self.d.result[1])
        self.d.handsfree.panel.present(text,True)
        if self.d.s.get("voice_replies",True) and permits_text(text):
            self.voice.say(text)

    def end(self,error=""):
        if not self.active:
            return
        self.active=False
        self.retry.stop()
        self.pending=self.previous=""
        self.release()
        self.voice.stop()
        d=self.d
        d.tray.setToolTip("Freefall")
        d.handsfree.panel.clear()
        if not d.task:
            d.pill.hide()
        else:
            d.pill.text.setText("Drive active   ·   Esc twice to stop")
        d.controls()
        if error:
            d.note(error,"err")
            if not d.task:
                d.show()

    def pump(self):
        if not self.active or not self.mic:
            return
        from ffdrive.winutil import input_desktop
        try:
            if (not self.d.gemini_voice_ready() or self.provider!=self.d.s.get("cloud_provider") or
                    input_desktop().lower()!="default"):
                self.end()
                return
            pcm=self.mic.read()
            if self.voice.busy:
                pcm=bytes(len(pcm))      # do not listen to our own reply
            if pcm:
                if self.proc.bytesToWrite()>32000 or self.proc.write(bytes(pcm))<0:
                    self.reconnect()
            elif time.monotonic()-self.last_pcm>4:
                self.end("Microphone stopped delivering audio.")
                return
            if pcm:
                self.last_pcm=time.monotonic()
        except (OSError,RuntimeError):
            self.end("Microphone unavailable. Check Windows microphone access.")

    def receive(self,proc):
        while proc is self.proc and proc.canReadLine():
            try:
                event=json.loads(bytes(proc.readLine()))
            except ValueError:
                self.end("Unexpected live audio response.")
                return
            self.handle(event)

    def handle(self,event):
        if not self.active:
            return
        d=self.d
        kind=event["event"]
        text=event.get("text","").strip()
        if kind=="ready":
            self.watch.stop()
            try:
                self.mic=Microphone()
            except OSError:
                self.end("Microphone unavailable. Check Windows microphone access.")
                return
            self.last_pcm=time.monotonic()
            self.poll.start()
            self.status("Listening")
        elif kind=="state":
            if not d.task:
                self.status(text)
        elif kind=="notice":
            d.handsfree.panel.present(text,True)
        elif kind=="usage":
            d.record_cloud_usage(event["meters"])
        elif kind=="error":
            if not self.use_whisper():
                self.end(text)
        elif kind in ("retry","rotate"):
            self.reconnect(kind=="rotate")
        elif kind=="discard":
            self.partial=False
            d.handsfree.panel.clear()
        elif kind in ("partial","final") and text:
            self.failures=0
            if not self.partial:
                self.partial=True
                self.pending=""
                if d.task and not d.confirmation:
                    d.stop_task(voice=True)
            if kind=="partial":
                d.handsfree.panel.present(text)
                return
            self.partial=False
            d.handsfree.panel.present(text,True)
            key=re.sub(r"[^\w ]","",text.casefold()).strip()
            if key in ("stop listening","freefall stop listening","turn off the microphone","mute microphone"):
                self.end()
                return
            if stop_phrase(text) or key in ("pause","cancel task","stop the task","stop that","cancel it"):
                if d.task and d.confirmation:
                    d.stop_task(voice=True)
                self.previous=""
                d.pending_q=None
                self.status("Listening")
                return
            if not key or d.confirmation or QApplication.activeModalWidget() or not permits_text(text):
                d.handsfree.panel.present("Command skipped. Check the active window or request.",True)
                return
            from ffdrive.intent import correct,sensitive
            if self.previous and not sensitive(self.previous):
                text=correct(text,self.previous)
            if d.mode()=="drive" and not (d.automatic_drive() and d.s.get("gemini_auto_voice")):
                d.entry.setPlainText(text)
                d.show()
                return
            self.pending=text
            self.dispatch()

    def dispatch(self):
        d=self.d
        if not self.active or d.task or not self.pending or self.partial:
            return
        text,self.pending=self.pending,""
        if d.closing or not d.gemini_voice_ready() or not d.can_run():
            return
        self.previous=text
        draft=d.entry.text()
        d.run(text)
        if draft and not d.entry.text():
            d.entry.setText(draft)
        if not d.task and d.result:
            self.reply()

    def finished(self):
        if not self.active:
            return
        self.status("Listening")
        if self.pending:
            QTimer.singleShot(0,self.dispatch)
        elif not self.partial and self.d.result:
            self.reply()
