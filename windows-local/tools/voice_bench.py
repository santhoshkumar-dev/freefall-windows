"""Benchmark cumulative speech prefixes through the actual local transcription method."""
import sys,time,wave,tempfile
from types import SimpleNamespace
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ffdesk.runtime import Runtime
def benchmark(source):
    with wave.open(str(source),"rb") as clip,tempfile.TemporaryDirectory() as directory:
        hz=clip.getframerate()
        for i,n in enumerate([hz,2*hz,3*hz,4*hz,clip.getnframes(),clip.getnframes()]):
            clip.rewind()
            path=Path(directory)/f"{i}.wav"
            with wave.open(str(path),"wb") as out:
                out.setparams(clip.getparams())
                out.writeframes(clip.readframes(n))
            values=[]
            bus=SimpleNamespace(transcript=SimpleNamespace(emit=values.append),note=SimpleNamespace(emit=print))
            start=time.perf_counter()
            Runtime.transcribe(SimpleNamespace(bus=bus),path)
            dt=time.perf_counter()-start
            print(round(n/hz,2),"s input",round(dt*1000),"ms",values,flush=True)
            assert values and not path.exists()
if __name__=="__main__":
    benchmark(Path(sys.argv[1]))
