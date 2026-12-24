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


# The microphone delivers 100 ms blocks of 16 kHz, 16-bit mono PCM.
FRAME_BYTES = 3200
SPEECH_START_FRAMES = 2
END_PAUSE_FRAMES = 15
TRAILING_FRAMES = 3
MAX_UTTERANCE_FRAMES = 300


from ffdrive.intent import correct as correction
from .speech import features,stop_phrase,unfinished


class Session(QObject):
    detector=None
    result=Signal(int,bool,str,str)

    def __init__(self,desk,hint):
        super().__init__(desk)
        self.d=desk
        self.hint=hint
        self.mic=None
        self.panel=Caption(desk)
        self.timer=QTimer(self,interval=50,timeout=self.tick)
        self.result.connect(self.receive)
        self.epoch=0
        self.running=False
        self.final=False
        self.paused=False
        self.replacement=None
        self.interrupted=None
        self.previous=""
        self.interrupted_request=""
        self.preview=""
        self.context=None
        self.context_generation=0
        self.fragment=""
        self.fragment_at=0
        self.audio_start=0
        self.reset_audio()

    def reset_audio(self):
        if self.detector is not None:
            self.detector.reset()
        self.buffer=bytearray()
        self.lead=deque(maxlen=5)
        self.loud=self.quiet=self.last=0
        self.finished=None
        self.discarding=False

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
        try:
            from .silero import Silero
            self.detector=Silero()
            self.d.log("Hands-free speech detection: Silero 6.2 CPU")
        except (OSError,AttributeError,ValueError) as exc:
            self.detector=None
            self.d.note(f"Silero unavailable ({type(exc).__name__}). Using basic speech detection.","warn")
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
        self.interrupted_request=""
        self.epoch+=1
        self.fragment=""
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
        if self.detector is not None:
            self.detector.close()
            self.detector=None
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
            summary=str(e.get("summary") or self.preview or e.get("status","Finished"))
            self.panel.present(summary+("\n"+e["draft"] if e.get("draft") else ""),True)
            self.preview=""

    def interrupt(self):
        if self.d.task and self.interrupted is not self.d.task:
            # Active task context expires with this utterance even if session history is disabled.
            self.interrupted_request=getattr(self.d,"last_request","") if getattr(self.d,"task_kind","")=="drive" else ""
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
        for i in range(0,len(block),FRAME_BYTES):
            frame=block[i:i+FRAME_BYTES]
            if self.detector is not None:
                try:
                    voice=self.detector.speech(frame,bool(self.buffer) or self.discarding)
                except (OSError,ValueError):
                    self.detector.close()
                    self.detector=None
                    self.cancel()
                    self.d.note("Silero stopped. Using basic detection. Please repeat the request.","warn")
                    return
                started=voice
            else:
                voice,rms=features(frame,self.noise)
                self.loud=self.loud+1 if voice else 0
                started=self.loud>=SPEECH_START_FRAMES
            if self.discarding:
                self.quiet=0 if voice else self.quiet+1
                if self.quiet>=END_PAUSE_FRAMES:
                    self.reset_audio()
                continue
            if not self.buffer:
                self.lead.append(frame)
                if self.detector is None and not voice:
                    self.noise=.95*self.noise+.05*min(240,rms)
                if not started:
                    continue
                previous=self.finished if self.final and not any(self.context or ()) else None
                self.epoch+=1
                self.interrupted_request=""
                self.audio_start=time.monotonic()
                self.final=False
                self.finished=None
                self.replacement=None
                self.context_generation=self.d.generation
                self.context=(QApplication.activeModalWidget(),self.d.confirmation)
                if previous and len(previous)<MAX_UTTERANCE_FRAMES*FRAME_BYTES:
                    self.buffer.extend(previous)
                self.buffer.extend(b"".join(self.lead))
                if not any(self.context) and not self.paused:
                    self.interrupt()
                    self.context_generation=self.d.generation
                self.preview=""
                if not self.paused:
                    self.panel.clear()
                    self.panel.present("Listening…")
                    self.d.entry.clear()
            else:
                self.buffer.extend(frame)
            if voice:
                self.quiet=0
            elif not voice:
                self.quiet+=1
            if self.quiet>=END_PAUSE_FRAMES:
                # Keep a short tail for recognition, without sending the whole wait.
                trim=(END_PAUSE_FRAMES-TRAILING_FRAMES)*FRAME_BYTES
                finished=bytes(self.buffer[:-trim])
                self.reset_audio()
                self.finished=finished
                self.endpoint=time.monotonic()
                self.final=True
                self.d.controls()
            elif len(self.buffer)>=MAX_UTTERANCE_FRAMES*FRAME_BYTES:
                self.epoch+=1
                self.reset_audio()
                self.discarding=True
                self.d.entry.clear()
                self.panel.present("That request was too long. Pause, then try a shorter command.",True)
                self.d.controls()
            self.schedule()

    def schedule(self):
        if self.running or (not self.final and len(self.buffer)-self.last<(16000 if not self.last else 40000)):
            return
        data=self.finished if self.final else bytes(self.buffer)
        if not data:
            return
        self.running=True
        self.last=len(self.buffer)
        token,final=self.epoch,self.final
        hint=self.hint() if callable(self.hint) else self.hint
        self.stt_start=time.monotonic()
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
        if getattr(self,"context_generation",None)!=self.d.generation:
            self.final=False
            self.finished=None
            self.replacement=None
            return
        if not final:
            if stop_phrase(text) and not self.paused and token==self.epoch:
                # A late final must not turn a partial stop back into a request.
                self.epoch+=1
                self.final=False
                self.reset_audio()
                self.discarding=True
                self.interrupt()
                self.d.pending_q=None
                self.replacement=None
                self.fragment=""
                self.d.entry.clear()
                self.panel.present("Stopped · Listening",True)
                return
            if text and not self.final and not self.paused:
                self.d.entry.setText(text)
                self.panel.present(text)
            self.schedule()
            return
        self.d.log(f"Endpoint {END_PAUSE_FRAMES*100} ms, recognition {round((time.monotonic()-self.stt_start)*1000)} ms")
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
            self.fragment=""
            self.paused=key=="pause listening"
            self.panel.present("Paused · Say resume listening" if self.paused else "Stopped · Listening",True)
            self.d.controls()
            return
        if self.context_generation!=self.d.generation:
            return
        if modal is not None:
            if modal is QApplication.activeModalWidget() and hasattr(modal,"voice_consent") and self.audio_start>=modal._armed_at:
                modal.voice_consent(key)
            return
        if confirm is not None:
            if self.d.confirmation is not confirm or self.audio_start<self.d.armed:
                return
            if key in ("freefall approve this action","freefall deny this action"):
                self.d.decide(key=="freefall approve this action")
                self.panel.clear()
                return
            self.interrupt()
        if key in ("freefall approve this action","freefall deny this action","i authorize freefall drive","i authorise freefall drive"):
            return
        self.interrupt()
        if self.fragment and time.monotonic()-self.fragment_at<15 and not re.match(r"^(?:no|actually|instead|open|launch|cancel|stop)\b",text,re.I):
            text=self.fragment.rstrip(".,!? ")+" "+text
        self.fragment=""
        if unfinished(text) and not self.d.pending_q and not re.match(r"^(?:type|write|enter) ",text,re.I):
            self.fragment=text
            self.fragment_at=time.monotonic()
            self.panel.present(text+" …",True)
            return
        active=getattr(self,"interrupted_request","")
        self.interrupted_request=""
        if active:
            from ffdrive.intent import sensitive
            if not sensitive(active) and re.match(r"^(?:actually|no|instead|i meant|change that to)\b",text,re.I):
                text=correction(text,active)
        self.replacement=text
        self.dispatch()
