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


def recognize(pcm,hint):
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
    con=HTTPConnection("127.0.0.1",8178,timeout=25)
    try:
        con.request("POST","/v1/audio/transcriptions",data,{"Content-Type":"multipart/form-data; boundary="+boundary})
        response=con.getresponse()
        if response.status!=200:
            raise RuntimeError(f"Whisper HTTP {response.status}")
        return json.load(response).get("text","").strip()
    finally:
        con.close()


class Microphone:
    """Polling on the Qt thread keeps ownership of all native buffers in one place."""
    def __init__(self):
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
        return data

    def close(self):
        if self.handle:
            self.api.waveInReset(self.handle)
            for hdr,_ in self.headers:
                self.api.waveInUnprepareHeader(self.handle,c.byref(hdr),c.sizeof(hdr))
            self.api.waveInClose(self.handle)
            self.handle=P()
