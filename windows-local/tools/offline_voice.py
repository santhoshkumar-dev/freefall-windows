"""Synthetic PCM replay only. No microphone, actual audio playback or UI."""
from array import array
import math
import os
from pathlib import Path
import socket
import subprocess as sp
import sys
import tempfile
import time

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/"voice/pkgs")]
from ffdesk.speech import features,stop_phrase
from ffdesk.live_voice import recognize
from piper_tts import PiperVoice
from piper_tts.config import SynthesisConfig


def clips(*,variable=False):
    voice=PiperVoice.load(root/"voice/en_US-lessac-medium.onnx")
    for phrase in ["Open File Explorer.","Go to Downloads.","Actually, the second one.","Stop."]:
        pcm=array("h")
        config=None if variable else SynthesisConfig(noise_scale=0.0,noise_w_scale=0.0)
        for chunk in voice.synthesize(phrase,syn_config=config):
            src=array("h",chunk.audio_int16_bytes)
            rate=chunk.sample_rate/16000
            pcm.extend(src[int(i*rate)] for i in range(int(len(src)/rate)))
        yield phrase,pcm.tobytes()


def run(captured=None):
    data=captured if captured is not None else list(clips(variable="--variable" in sys.argv))
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    args=["whisper-vulkan/whisper-server.exe","-m","models/ggml-large-v3-turbo-q5_0.bin","-bo","1","--host","127.0.0.1","--port",str(port),
          "--inference-path","/v1/audio/transcriptions","-l","en","-nth","0.45","-sns","-t","4"]
    with tempfile.TemporaryDirectory() as tmp:
        log=Path(tmp)/"log"
        with log.open("wb") as f:
            proc=sp.Popen(args,cwd=root,creationflags=sp.CREATE_NO_WINDOW,stdout=f,stderr=f,stdin=sp.DEVNULL)
        try:
            for i in range(40):
                if proc.poll() is not None:
                    raise RuntimeError("Whisper startup failed")
                time.sleep(.5)
                with socket.socket() as s:
                    if not s.connect_ex(("127.0.0.1",port)):
                        break
            pid=sp.check_output(["powershell.exe","-NoProfile","-Command",f"(Get-NetTCPConnection -State Listen -LocalPort {port}).OwningProcess"],creationflags=sp.CREATE_NO_WINDOW,timeout=12)
            if int(pid)!=proc.pid or "using Vulkan" not in log.read_text(errors="ignore"):
                raise RuntimeError("Owner or GPU unverified")
            recognize(bytes(64000),"",port)
            failed=[]
            for phrase,pcm in data:
                flags="".join("+" if features(pcm[i:i+3200],70)[0] else "-" for i in range(0,len(pcm),3200))
                t=time.perf_counter()
                # Same 300 ms lead and retained quiet tail as hands-free capture.
                text=recognize(pcm if captured is not None else bytes(9600)+pcm+bytes(9600),"",port)
                print(phrase,flags,text,round((time.perf_counter()-t)*1000),"ms",flush=True)
                normalize=lambda s:"".join(c for c in s.casefold() if c.isalpha())
                if (captured is None and "++" not in flags) or normalize(text)!=normalize(phrase):
                    failed.append(phrase)
            print("Transcription",len(data)-len(failed),"/",len(data),flush=True)
            if failed:
                raise AssertionError(f"Synthetic speech missed or misrecognized: {failed}")
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=10)
            print("Stopped",proc.pid,port)


if __name__=="__main__":
    run()

