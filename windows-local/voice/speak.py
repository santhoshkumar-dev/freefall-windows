"""Warm local CPU speech worker. The parent owns the lifetime and sends plain text."""
import io
import json
import sys
import wave
import winsound
from pathlib import Path

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/"pkgs"))
from piper_tts import PiperVoice

voice=PiperVoice.load(here/"en_US-lessac-medium.onnx")
for line in sys.stdin.buffer:
    try:
        text=json.loads(line)
        for chunk in voice.synthesize(text):
            with io.BytesIO() as buf:
                with wave.open(buf,"wb") as out:
                    out.setparams((1,2,chunk.sample_rate,0,"NONE",""))
                    out.writeframes(chunk.audio_int16_bytes)
                if "--silent" not in sys.argv:
                    winsound.PlaySound(buf.getvalue(),winsound.SND_MEMORY|winsound.SND_NODEFAULT)
                else:
                    print("samples",len(chunk.audio_int16_bytes)//2,flush=True)
        print("done",flush=True)
    except Exception as exc:
        print("error",type(exc).__name__,flush=True)
