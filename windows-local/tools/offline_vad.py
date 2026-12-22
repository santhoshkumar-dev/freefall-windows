"""Synthetic microphone replay. No real audio capture, window or desktop input."""
from array import array
import math
from pathlib import Path
import random
import statistics
import sys
import time
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parent))
from offline_voice import clips,run
from ffdesk.silero import Silero
from ffdesk.speech import features

# Replace UI and audio devices before importing the production session.
sys.modules["PySide6"]=NS()
sys.modules["PySide6.QtCore"]=NS(QObject=object,QTimer=NS(singleShot=lambda delay,f:f()),Signal=lambda *args:None)
sys.modules["PySide6.QtWidgets"]=NS(QApplication=NS(activeModalWidget=lambda:None))
sys.modules["ffdesk.caption"]=NS(Caption=None)
from ffdesk.handsfree import Session

def noop(*a,**kw):pass


def replay(detector,pcm,noise=70):
    events=[]
    finals=[]
    s=Session.__new__(Session)
    s.detector=detector
    s.d=NS(ready=True,task=object(),generation=1,recording=False,entry=NS(clear=noop,setText=noop),
           pending_q=None,confirmation=None,controls=noop,log=noop,run=lambda _:events.append("unexpected"),
           stop_task=lambda **kw:events.append(t),note=noop)
    s.panel=NS(clear=noop,present=noop)
    s.epoch=0
    s.interrupted=s.replacement=None
    s.noise=noise
    s.paused=s.final=False
    s.fragment=""
    s.reset_audio()
    def schedule():
        if s.final:
            finals.append((t,s.finished))
            s.final=False
            s.finished=None
    s.schedule=schedule
    for i in range(0,len(pcm),3200):
        t=i//32+100
        s.mic=NS(read=lambda:pcm[i:i+3200])
        s.tick()
    assert "unexpected" not in events
    return events,finals


def scale(pcm,rms):
    a=array("h",pcm)
    factor=rms/(sum(x*x for x in a)/len(a))**.5
    return array("h",(max(-32768,min(32767,round(x*factor))) for x in a))


def noise_cases():
    rng=random.Random(310)
    for name,fn in [
        ("silence",lambda t:0),
        ("fan",lambda t:350*math.sin(2*math.pi*110*t)+rng.gauss(0,65)),
        ("hiss",lambda t:rng.gauss(0,800)),
        ("keyboard bursts",lambda t:rng.gauss(0,3000) if t%.33<.016 else 0),
        ("tone",lambda t:3000*math.sin(2*math.pi*220*t)),
        ("chords",lambda t:sum(700*math.sin(2*math.pi*f*t) for f in (220,330,440))*(1+math.sin(15*t)))]:
        yield name,array("h",(round(fn(i/16000)) for i in range(64000))).tobytes()


def main():
    v=Silero()
    data=list(clips(variable='--variable' in sys.argv))
    selected=[]
    failures=[]
    times=[]
    try:
        # Stream chunks leave fractional 32 ms frames. Check reset and boundary carry.
        assert sum(len(v.scores(bytes(3200))) for _ in range(8))==25
        v.reset()
        assert not v.pending and max(v.scores(bytes(3200)))<.1
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"silero.bin"
            for missing in (True,False):
                if not missing:
                    path.write_bytes(bytes(885098))
                try:
                    Silero(path)
                except OSError:
                    continue
                raise AssertionError("Bad weights accepted")
        for name,pcm in noise_cases():
            events,finals=replay(v,pcm+bytes(64000))
            print(name,"interruptions",len(events),"finals",len(finals))
            if events or finals:
                failures.append(name)
        for scenario,rms,noise in [("normal",2500,70),("quiet",300,220),("fan",1300,220)]:
            old=new=0
            for text,raw in data:
                speech=scale(raw,rms)
                stream=array("h",bytes(16000))+speech+array("h",bytes(70400))
                if scenario=="fan":
                    stream=array("h",(x+int(320*math.sin(i*.0432)) for i,x in enumerate(stream)))
                pcm=stream.tobytes()
                old+=int(bool(replay(None,pcm,noise)[1]))
                events,finals=replay(v,pcm,noise)
                ok=len(events)==len(finals)==1 and 500<events[0]<=1100
                if not ok:
                    failures.append((scenario,text,events,len(finals)))
                else:
                    selected.append((text,finals[0][1]))
                    new+=1
                print(scenario,text,"onset ms",events[0]-500 if events else None,"end ms",finals[0][0] if finals else None)
            print(scenario,"basic",old,"Silero",new,"of",len(data))
        raw=data[0][1]
        _,finals=replay(v,bytes(16000)+raw+bytes(32000)+data[1][1]+bytes(76800))
        assert len(finals)==1 and len(finals[0][1])>len(raw)+len(data[1][1])
        print("mid-command pause retained")
        for i in range(300):
            frame=bytes(3200)
            start=time.perf_counter()
            v.speech(frame,False)
            times.append(1000*(time.perf_counter()-start))
        print("100ms processing median/p95/max ms",*[round(t,3) for t in (statistics.median(times),sorted(times)[284],max(times))])
        assert not failures,failures
    finally:
        v.close()
    if "--whisper" in sys.argv:
        run(captured=selected)


if __name__=="__main__":
    main()
