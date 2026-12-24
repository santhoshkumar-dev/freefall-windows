"""Local push-to-talk capture. No audio files or microphone access at import."""
import ctypes as c
import io
import json
import uuid
import wave
from http.client import HTTPConnection

D=c.c_uint32
P=c.c_void_p
W=c.c_uint16


class Format(c.Structure):
    _pack_=1
    _fields_=[("tag",W),("channels",W),("rate",D),("bps",D),("align",W),("bits",W),("extra",W)]


class Header(c.Structure):
    _fields_=[("data",P),("size",D),("used",D),("user",P),("flags",D),
              ("loops",D),("next",P),("reserved",P)]


def transcript(text):
    """Whisper can repeat one short navigation instruction across segments."""
    import re
    lines=[s.strip() for s in text.strip().splitlines() if s.strip()]
    if (len(lines)>1 and len({s.casefold() for s in lines})==1
            and re.fullmatch(r"(?:actually[, ]+|i meant |go to |open |switch to |select |stop\b|cancel\b)[^\n]{0,100}",lines[0],re.I)):
        return lines[0]
    return text.strip()


def stop_audio(pcm):
    # Independent CPU cancellation check only. Preserve the original dynamic range.
    # Remove one quiet pre-roll block and attenuate low frequency fan rumble.
    from array import array
    samples=array("h",pcm)
    peak=max(map(abs,samples),default=0)
    if len(samples)>4800 and max(map(abs,samples[:1600]))<peak*.10:
        samples=samples[1600:]
    y=prev=0
    filtered=array("h")
    for value in samples:
        y=.946*(y+value-prev)
        prev=value
        filtered.append(max(-32768,min(32767,round(y))))
    return filtered.tobytes()


def recognize(pcm,hint,port=8178):
    original=pcm
    if 0<len(pcm)<64000:
        # Remove quiet outer blocks only. Preserve a short margin around consonants.
        from array import array
        samples=array("h",pcm)
        peak=max(map(abs,samples),default=0)
        if peak>=220:
            energy=[max(map(abs,samples[i:i+1600])) for i in range(0,len(samples),1600)]
            voiced=[i for i,v in enumerate(energy) if v>max(90,peak*.012)]
            if voiced:
                # Drop complete leading low-energy frames. Keep 100 ms of trailing audio.
                samples=samples[voiced[0]*1600:(voiced[-1]+2)*1600]
                scale=min(4,25000/peak)
                pcm=array("h",(round(v*scale) for v in samples)).tobytes()
    text=_transcribe(pcm,hint,port)
    # A dropped leading consonant must never turn a stop into navigation.
    # A second pass can only authorize cancellation, never a replacement action.
    if text.lower().strip(" .!?") in ("top","dob","tab") and len(pcm)<64000:
        second=_check_stop(stop_audio(original))
        if second.lower().strip(" .!?") in ("stop","cancel","pause"):
            return "Stop."
        return ""
    return text


def _check_stop(pcm):
    """Only for ambiguous short audio. No file, network, or service is created."""
    from pathlib import Path
    import subprocess
    root=Path(__file__).resolve().parents[1]
    with io.BytesIO() as out:
        with wave.open(out,"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE",""))
            wav.writeframes(pcm)
        try:
            result=subprocess.run([str(root/"whisper/Release/whisper-cli.exe"),"-m",str(root/"models/ggml-base.bin"),
                                   "-ng","-t","4","-l","en","-nt","-np","-f","-","-otxt","-of","-"],input=out.getvalue(),
                                  stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=5,
                                  cwd=root,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
            return transcript(result.stdout.decode("utf8","replace"))
        except (OSError,subprocess.SubprocessError):
            return ""


def _transcribe(pcm,hint,port):
    # Whisper's encoder uses 20 ms frames. Keep padding for the end of the
    # clip and round up to reuse the same GPU shapes across voice previews.
    frames = (len(pcm) + 639) // 640
    context = max(512, ((frames + 100 + 255) // 256) * 256)
    if context >= 1500:
        context = 0  # Use Whisper's full context for longer recordings.
    with io.BytesIO() as out:
        with wave.open(out,"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE",""))
            wav.writeframes(pcm)
        audio=out.getvalue()
    boundary=uuid.uuid4().hex
    data=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="clip.wav"\r\n'
          'Content-Type: audio/wav\r\n\r\n').encode()+audio
    for name,value in (("response_format","json"),("prompt",hint),("audio_ctx",context)):
        data+=f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}'.encode()
    data+=f'\r\n--{boundary}--\r\n'.encode()
    con=HTTPConnection("127.0.0.1",port,timeout=25)
    try:
        con.request("POST","/v1/audio/transcriptions",data,{"Content-Type":"multipart/form-data; boundary="+boundary})
        response=con.getresponse()
        if response.status!=200:
            raise RuntimeError(f"Whisper HTTP {response.status}")
        return transcript(json.load(response).get("text",""))
    finally:
        con.close()


class Microphone:
    """Polling on the Qt thread keeps ownership of all native buffers in one place."""
    def __init__(self):
        self.silent=0.0     # seconds of nothing but zeros up to now: a muted microphone, no room is that quiet
        self.api=c.windll.winmm
        self.handle=P()
        self.queue=[]
        self.headers=[]
        fmt=Format(1,1,16000,32000,2,16,0)
        if self.api.waveInOpen(c.byref(self.handle),D(-1),c.byref(fmt),0,0,0):
            raise OSError("16 kHz microphone unavailable")
        try:
            for _ in range(24):
                buf=c.create_string_buffer(3200)
                hdr=Header(c.addressof(buf),len(buf))
                self.command("waveInPrepareHeader",hdr)
                self.headers.append((hdr,buf))
                self.enqueue(hdr)
            if self.api.waveInStart(self.handle):
                raise OSError("Could not start microphone")
        except Exception:
            self.close()
            raise

    def command(self,name,hdr):
        if getattr(self.api,name)(self.handle,c.byref(hdr),c.sizeof(hdr)):
            raise OSError(name)

    def enqueue(self,hdr):
        hdr.used=0
        self.command("waveInAddBuffer",hdr)
        self.queue.append(hdr)

    def read(self,last=False):
        if last:
            self.api.waveInReset(self.handle)
        data=bytearray()
        while self.queue and self.queue[0].flags & 1:
            h=self.queue.pop(0)
            data.extend(c.string_at(h.data,min(h.used,h.size)))
            if not last:
                self.enqueue(h)
        if data:
            self.silent=self.silent+len(data)/32000 if data.count(0)==len(data) else 0.0
        return data

    def close(self):
        if self.handle:
            self.api.waveInReset(self.handle)
            for hdr,_ in self.headers:
                self.api.waveInUnprepareHeader(self.handle,c.byref(hdr),c.sizeof(hdr))
            self.api.waveInClose(self.handle)
            self.handle=P()
