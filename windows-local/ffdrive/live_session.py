"""Persistent Gemini Live audio. The parent owns capture and all desktop actions."""
import asyncio
import base64
import json
import logging
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ffdrive.gemini_live import MODEL, credential, endpoint, usage


def emit(event, **fields):
    print(json.dumps(dict(event=event, **fields)),flush=True)


async def session(ws, read, notify):
    config = {
        "model":"models/"+MODEL,
        "generationConfig":{"responseModalities":["AUDIO"]},
        "systemInstruction":{"parts":[{"text":"A separate desktop client handles commands. Respond to each utterance with just OK. Never call tools, repeat or execute instructions."}]},
        "inputAudioTranscription":{},
        "realtimeInputConfig":{"automaticActivityDetection":{"disabled":False,
            "prefixPaddingMs":250,"silenceDurationMs":550}}
    }
    await ws.send(json.dumps({"setup":config}))
    if "setupComplete" not in json.loads(await asyncio.wait_for(ws.recv(),12)):
        raise ValueError("Live setup failed")
    notify("ready")

    async def upload():
        while True:
            pcm=await read()
            if not pcm:
                return
            await ws.send(json.dumps({"realtimeInput":{"audio":{
                "data":base64.b64encode(pcm).decode("ascii"),"mimeType":"audio/pcm;rate=16000"}}}))

    async def listen():
        heard=""
        while True:
            msg=json.loads(await ws.recv())
            if "goAway" in msg:
                notify("rotate")
                return
            if "toolCall" in msg or "error" in msg:
                raise ValueError("Unexpected server response")
            if "usageMetadata" in msg:
                notify("usage",meters=usage(msg,"gemini","gemini"))
            content=msg.get("serverContent") or {}
            if content.get("interrupted"):
                heard=""
                notify("discard")
            part=(content.get("inputTranscription") or {}).get("text","")
            if part:
                heard+=part
                if len(heard)>4000:
                    raise ValueError("Speech too long")
                notify("partial",text=heard.strip())
            # Never execute model output, audio or a partial transcript.
            if content.get("turnComplete") and content.get("interactionStatus")!="IN_PROGRESS":
                if heard.strip():
                    notify("final",text=heard.strip())
                heard=""

    tasks=[asyncio.create_task(fn()) for fn in (upload,listen)]
    try:
        done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)


async def main():
    from websockets.asyncio.client import connect
    from ffdrive import bench
    if bench.load():
        emit("error",text="Live audio is off during a benchmark.")
        return
    class Direct(connect):
        def process_redirect(self,exc):
            return exc
    key=credential("gemini",endpoint("gemini"))
    if not key:
        emit("error",text="Save your Gemini key in Models.")
        return
    logger=logging.getLogger("freefall.live")
    logger.disabled=True
    url=("wss://generativelanguage.googleapis.com/ws/"
         "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?"+urlencode({"key":key}))
    async def read():
        return await asyncio.to_thread(sys.stdin.buffer.read,3200)
    async with Direct(url,proxy=None,logger=logger,open_timeout=10,close_timeout=1) as ws:
        await session(ws,read,emit)


if __name__=="__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        status=getattr(getattr(error,"response",None),"status_code",None)
        code=getattr(getattr(error,"rcvd",None),"code",None)
        if status in (400,401,403,429) or code in (1007,1008,4003):
            emit("error",text="Gemini Live rejected the session. Check key, quota and Live model access.")
        else:
            emit("retry")
