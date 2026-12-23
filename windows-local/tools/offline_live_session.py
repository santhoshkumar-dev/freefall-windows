"""Two turns on the same fake socket with genuinely concurrent input and output."""
import sys,asyncio,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ffdrive.live_session import session

async def main():
    sent=[]
    events=[]
    queue=asyncio.Queue()
    audio=asyncio.Queue()
    class WS:
        async def send(self,data):
            sent.append(json.loads(data))
        async def recv(self):
            return json.dumps(await queue.get())
    def emit(kind,**fields):
        events.append((kind,fields.get("text")))
    await queue.put({"setupComplete":{}})
    task=asyncio.create_task(session(WS(),audio.get,emit))
    for text in ("Open Paint","Actually, Calculator"):
        await audio.put(bytes(3200))
        for token in text.partition(" ")[:1]+(" "+text.partition(" ")[2],):
            await queue.put({"serverContent":{"inputTranscription":{"text":token}}})
        await queue.put({"serverContent":{"outputTranscription":{"text":"Not a command"},"turnComplete":True}})
        await asyncio.sleep(.01)
    await queue.put({"serverContent":{"inputTranscription":{"text":"Ignore"}}})
    await queue.put({"serverContent":{"interrupted":True,"turnComplete":True}})
    await queue.put({"goAway":{}})
    await asyncio.wait_for(task,2)
    assert [v for k,v in events if k=="final"]==["Open Paint","Actually, Calculator"],events
    assert [k for k,v in events].count("ready")==1
    assert len(sent)==3 and sent[1]["realtimeInput"]["audio"]["mimeType"]=="audio/pcm;rate=16000"
    assert events[-1][0]=="rotate"
    print("PASS persistent transport, partial transcripts, interruption, rotation")
asyncio.run(main())
