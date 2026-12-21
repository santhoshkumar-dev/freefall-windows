"""Local interruptible voice input. Only completed utterances reach Drive."""
import math
import re
import threading
import time
from collections import deque
from PySide6.QtCore import QObject,QTimer,Signal
from PySide6.QtWidgets import QApplication
from .live_voice import Microphone,recognize
from .caption import Caption


def correction(text,previous):
    """Keep the verb for a spoken replacement like 'no, football instead'."""
    match=re.match(r"^(?:no|actually|instead|i meant|change that to|make that|scratch that)[,.: ]+(.+)",text,re.I)
    if not match:
        return text
    replacement=re.sub(r"\s+instead[.?!]?$","",match[1],flags=re.I).strip()
    if re.match(r"(?:open|launch|go|search|look|show|switch|find|play|type|stop|cancel|close|calculate|can you|please)\b",replacement,re.I):
        return replacement
    verb=re.match(r"(?:(?:can|could|would) you |please )?(search (?:(?:youtube music|google|wikipedia|youtube) )?for|look up|open|play|calculate)\s+",previous,re.I)
    return f"{verb[1]} {replacement}" if verb else replacement


class Session(QObject):
    result=Signal(int,bool,str,str)

    def __init__(self,desk,hint):
        super().__init__(desk)
        self.d=desk
        self.hint=hint
        self.mic=None
        self.panel=Caption()
        self.timer=QTimer(self,interval=50,timeout=self.tick)
        self.result.connect(self.receive)
        self.epoch=0
        self.running=False
        self.final=False
        self.paused=False
        self.replacement=None
        self.interrupted=None
        self.previous=""
        self.preview=""
        self.context=None
        self.reset_audio()

    def reset_audio(self):
        self.buffer=bytearray()
        self.lead=deque(maxlen=4)
        self.loud=self.quiet=self.duration=self.last=0
        self.finished=None

    def toggle(self):
        if self.mic:
            self.off()
            return
        if self.d.recording or not self.d.ready:
            return
        if self.d.entry.text().strip():
            self.d.note("Clear or run the typed request before starting hands-free mode.","warn")
            return
        try:
            self.mic=Microphone()
        except OSError as exc:
            self.d.note(f"Microphone unavailable. {exc}","err")
            return
        self.reset_audio()
        self.paused=False
        self.noise=70
        self.d.entry.setReadOnly(True)
        self.d.entry.setPlaceholderText("Listening for a request…")
        self.d.mic.setProperty("recording",True)
        self.d.mic.style().polish(self.d.mic)
        self.d.mic.setToolTip("Stop hands-free listening")
        self.d.tray.setToolTip("Freefall · microphone on")
        self.timer.start()
        self.d.controls()
        self.panel.present("Listening · Speak to interrupt",True)

    def cancel(self):
        self.epoch+=1
        self.replacement=None
        self.final=False
        self.preview=""
        self.reset_audio()
        self.panel.clear()
        if self.mic:
            self.d.entry.clear()

    def off(self):
        self.timer.stop()
        self.cancel()
        if not self.mic:
            return
        self.mic.close()
        self.mic=None
        self.previous=""
        self.d.entry.setReadOnly(False)
        self.d.entry.setPlaceholderText("Answer Freefall…" if self.d.pending_q else "Ask Freefall to do something")
        self.d.mic.setProperty("recording",False)
        self.d.mic.style().polish(self.d.mic)
        self.d.mic.setToolTip("Start hands-free listening")
        self.d.tray.setToolTip("Freefall")
        self.d.controls()

    def handle_reply(self,e):
        if not self.mic or self.interrupted is not None or self.paused:
            return
        ev=e.get("ev")
        if ev=="answer_delta":
            self.preview+=e.get("text","")
            self.panel.present(self.preview)
        elif ev=="route":
            self.panel.present(e.get("label") or "Working…")
        elif ev=="result":
            self.panel.present(str(e.get("summary") or self.preview or e.get("status","Finished")),True)
            self.preview=""

    def interrupt(self):
        if self.d.task and self.interrupted is not self.d.task:
            self.interrupted=self.d.task
            self.d.stop_task(voice=True)

    def task_done(self):
        if self.interrupted is not None:
            self.d.pending_q=None
            self.interrupted=None
        if self.replacement:
            QTimer.singleShot(0,self.dispatch)

    def dispatch(self):
        if not self.mic or not self.replacement or self.d.task or self.paused:
            return
        text=self.replacement
        self.replacement=None
        if not self.d.ready or QApplication.activeModalWidget() or self.d.confirmation:
            self.panel.present("Request stopped. Please repeat it when ready.",True)
            return
        self.previous=text
        self.preview=""
        self.panel.present(text)
        self.d.run(text)

    def tick(self):
        if not self.mic:
            return
        try:
            block=self.mic.read()
        except OSError as exc:
            self.off()
            self.d.note(str(exc),"err")
            return
        if not self.d.ready or self.d.recording:
            return
        for i in range(0,len(block),3200):
            frame=block[i:i+3200]
            samples=memoryview(frame).cast("h")
            rms=math.sqrt(sum(v*v for v in samples)/max(1,len(samples)))
            voice=rms>max(220,self.noise*2.8)
            if not self.buffer:
                self.lead.append(frame)
                if not voice:
                    self.noise=.95*self.noise+.05*rms
                self.loud=self.loud+1 if voice else 0
                if self.loud<2:
                    continue
                self.epoch+=1
                self.final=False
                self.finished=None
                self.replacement=None
                self.context=(QApplication.activeModalWidget(),self.d.confirmation)
                self.buffer.extend(b"".join(self.lead))
                self.duration=2
                self.preview=""
                if not self.paused:
                    self.panel.clear()
                    self.panel.present("Listening…")
                    self.d.entry.clear()
                    if not any(self.context):
                        self.interrupt()
            else:
                self.buffer.extend(frame)
                self.duration+=int(voice)
            self.quiet=0 if voice else self.quiet+1
            if self.quiet>=6 or len(self.buffer)>=32000*30:
                self.finished=bytes(self.buffer)
                self.buffer.clear()
                self.lead.clear()
                self.loud=self.quiet=self.duration=self.last=0
                self.final=True
                self.d.controls()
            self.schedule()

    def schedule(self):
        if self.running or (not self.final and len(self.buffer)-self.last<48000):
            return
        data=self.finished if self.final else bytes(self.buffer)
        if not data:
            return
        self.running=True
        self.last=len(self.buffer)
        token,final=self.epoch,self.final
        hint=self.hint() if callable(self.hint) else self.hint
        def work():
            text=error=""
            try:
                text=recognize(data,hint)
            except Exception as exc:
                error=str(exc)
            try:
                self.result.emit(token,final,text,error)
            except RuntimeError:
                pass
        threading.Thread(target=work,daemon=True).start()

    def receive(self,token,final,text,error):
        self.running=False
        if token!=self.epoch or not self.mic:
            self.schedule()
            return
        if not final:
            if text and not self.final and not self.paused:
                self.d.entry.setText(text)
                self.panel.present(text)
            self.schedule()
            return
        self.finished=None
        self.final=False
        self.d.entry.clear()
        self.d.controls()
        if error:
            self.panel.present("Local transcription failed. "+error,True)
            return
        if not text or re.fullmatch(r"[\[(].*[\])]|thank you[.!]?|thanks for watching[.!]?",text,re.I):
            self.panel.clear()
            return
        key=re.sub(r"[^\w ]","",text.casefold()).strip()
        key=re.sub(r"\bfree fall\b","freefall",key)
        modal,confirm=self.context
        if key in ("stop listening","turn off the microphone","stop listening freefall","freefall stop listening"):
            if modal and modal is QApplication.activeModalWidget() and hasattr(modal,"voice_consent"):
                modal.reject()
            self.off()
            self.d.show()
            return
        if self.paused:
            if key in ("resume listening","freefall wake up","wake up freefall"):
                self.paused=False
                self.panel.present("Listening",True)
                self.d.controls()
            return
        if key in ("stop","stop now","stop it","cancel","cancel that","never mind","nevermind","wait","freefall stop","stop freefall","pause listening"):
            if modal and modal is QApplication.activeModalWidget() and hasattr(modal,"voice_consent"):
                modal.reject()
            self.interrupt()
            self.d.pending_q=None
            self.paused=key=="pause listening"
            self.panel.present("Paused · Say resume listening" if self.paused else "Stopped · Listening",True)
            self.d.controls()
            return
        if modal is not None:
            if modal is QApplication.activeModalWidget() and hasattr(modal,"voice_consent"):
                modal.voice_consent(key)
            return
        if confirm is not None:
            if self.d.confirmation is not confirm:
                return
            if key in ("freefall approve this action","freefall deny this action"):
                self.d.decide(key=="freefall approve this action")
                self.panel.clear()
                return
            self.interrupt()
        if key in ("freefall approve this action","freefall deny this action","i authorize freefall drive","i authorise freefall drive"):
            return
        self.replacement=correction(text,self.previous)
        self.dispatch()
